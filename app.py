"""Interface Streamlit do SyncAI."""

import streamlit as st

from examples.demo_tasks import DEMO_TASKS
from models.review import start_review
from models.tasks import Task
from review_ui import render_catalog, render_reviews
from services.documents import MAX_DOCUMENT_BYTES, DocumentValidationError, read_txt, validate_text
from services.trello import TrelloConfig, TrelloError, TrelloService

_ANALYSIS = "Análise de documentos"
_REVIEW = "Revisão de sugestões"
_CATALOG = "Catálogo de tarefas"


def _analyze(document: str, tasks: tuple[Task, ...]) -> bool:
    from services.gemini import GeminiError
    from workflows.analysis import analyze_document

    try:
        with st.spinner("Consultando o catálogo e analisando o documento…"):
            report = analyze_document(document, tasks)
    except (DocumentValidationError, GeminiError) as error:
        st.error(str(error))
        return False

    st.session_state["review_batch"] = start_review(
        document, report.reviews, tasks, report.limit_reached
    )
    return True


def _save_draft(widget: str, draft: str) -> None:
    st.session_state[draft] = st.session_state[widget]
    st.session_state.pop("document_preview", None)


def _save_upload() -> None:
    uploaded = st.session_state["document_upload"]
    if uploaded is None:
        st.session_state.pop("uploaded_document", None)
    else:
        st.session_state["uploaded_document"] = (uploaded.name, uploaded.getvalue())
    st.session_state.pop("document_preview", None)


def _clear_upload() -> None:
    for key in ("document_upload", "uploaded_document", "document_preview"):
        st.session_state.pop(key, None)


def _render_analysis(tasks: tuple[Task, ...], version: int) -> None:
    st.title(_ANALYSIS)
    st.caption("Valide uma ata ou outro documento do projeto e gere sugestões para revisão.")

    with st.container(border=True):
        st.subheader("Documento do projeto")
        source = st.radio(
            "Origem do documento",
            ("Enviar arquivo TXT", "Inserir texto"),
            index=1 if st.session_state.get("source_draft") == "Inserir texto" else 0,
            horizontal=True,
            key="document_source",
            on_change=_save_draft,
            args=("document_source", "source_draft"),
        )
        if source == "Enviar arquivo TXT":
            uploaded = st.file_uploader(
                "Arquivo TXT em UTF-8",
                type=["txt"],
                key="document_upload",
                on_change=_save_upload,
                help=f"Limite de {MAX_DOCUMENT_BYTES // 1_000_000} MB por documento.",
            )
            if uploaded is None and "uploaded_document" in st.session_state:
                filename, _ = st.session_state["uploaded_document"]
                st.text(f"Arquivo selecionado nesta sessão: {filename}")
                st.button("Remover arquivo", on_click=_clear_upload)
        else:
            manual_text = st.text_area(
                "Texto do documento",
                value=st.session_state.get("manual_draft", ""),
                height=200,
                key="document_text",
                on_change=_save_draft,
                args=("document_text", "manual_draft"),
            )

        catalog = "o quadro do Trello" if st.session_state.get("trello_config") else "o catálogo fictício desta sessão"
        st.caption(f"A análise envia o texto ao Gemini e usa {catalog}.")
        primary, secondary, _ = st.columns([2, 2, 5])
        analyze = primary.button("Analisar com Gemini", key="analyze-document", type="primary")
        validate = secondary.button("Validar documento", key="validate-document")

    if analyze:
        st.session_state.pop("review_batch", None)
        st.session_state.pop("active_editor", None)
        st.session_state.pop("review_filter", None)
        st.session_state["review_version"] = version + 1

    if validate or analyze:
        st.session_state.pop("document_preview", None)
        try:
            if source == "Enviar arquivo TXT":
                stored = (
                    (uploaded.name, uploaded.getvalue()) if uploaded is not None
                    else st.session_state.get("uploaded_document")
                )
                if stored is None:
                    raise DocumentValidationError("Selecione um arquivo TXT.")
                document = read_txt(*stored)
            else:
                document = validate_text(manual_text)
        except DocumentValidationError as error:
            st.error(str(error))
        else:
            st.session_state["document_preview"] = document
            st.success("Documento válido.")
            if analyze and _analyze(document, tasks):
                st.session_state["next_section"] = _REVIEW
                st.rerun()

    preview = st.session_state.get("document_preview")
    if preview is not None:
        with st.expander("Prévia do documento", expanded=True):
            st.text(preview)


def _reload_trello() -> None:
    for key in ("local_tasks", "trello_error", "review_batch", "active_editor", "review_filter"):
        st.session_state.pop(key, None)
    st.session_state["review_version"] = st.session_state.get("review_version", 0) + 1


def _load_catalog() -> tuple[Task, ...]:
    """Usa o quadro do Trello quando configurado no .env; caso contrário, o catálogo fictício."""
    try:
        config = TrelloConfig.from_env()
    except TrelloError as error:
        st.sidebar.error(str(error))
        config = None
    st.session_state["trello_config"] = config
    if config is None:
        with st.sidebar:
            st.caption("Catálogo: demonstração local")
        return st.session_state.setdefault("local_tasks", DEMO_TASKS)

    with st.sidebar:
        st.caption("Catálogo: quadro do Trello")
        st.button("Recarregar do Trello", key="reload-trello", on_click=_reload_trello)
    # Após uma falha, não tenta de novo a cada rerun: só o botão "Recarregar do Trello" limpa o erro.
    if "local_tasks" not in st.session_state and "trello_error" not in st.session_state:
        try:
            with st.spinner("Carregando cartões do Trello…"), TrelloService(config) as service:
                st.session_state["local_tasks"] = service.fetch_tasks()
        except TrelloError as error:
            st.session_state["trello_error"] = str(error)
    if "trello_error" in st.session_state:
        st.sidebar.error(st.session_state["trello_error"])
        st.sidebar.caption("Use **Recarregar do Trello** para tentar novamente.")
        return ()
    return st.session_state["local_tasks"]


def main() -> None:
    st.set_page_config(
        page_title="SyncAI", page_icon=":material/sync:", layout="wide",
        initial_sidebar_state="expanded",
    )
    next_section = st.session_state.pop("next_section", None)
    if next_section is not None:
        st.session_state["section"] = next_section

    with st.sidebar:
        st.title("SyncAI")
        st.caption("Assistente de gestão de projetos")
        st.divider()
        section = st.radio(
            "Navegação", (_ANALYSIS, _REVIEW, _CATALOG), key="section", label_visibility="collapsed"
        )
        st.divider()
        st.caption("Marco 3 · Engenharia de Software · UNIPAMPA")

    tasks = _load_catalog()
    version = st.session_state.setdefault("review_version", 0)
    trello = st.session_state.get("trello_config")
    if section == _ANALYSIS:
        _render_analysis(tasks, version)
    elif section == _REVIEW:
        render_reviews(st.session_state.get("review_batch"), tasks, version, trello)
    else:
        render_catalog(tasks, trello is not None)


if __name__ == "__main__":
    main()
