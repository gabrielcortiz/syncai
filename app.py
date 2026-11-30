"""Interface inicial do SyncAI."""

import streamlit as st

from examples.demo_tasks import DEMO_TASKS
from models.tasks import TaskField
from services.documents import MAX_DOCUMENT_BYTES, DocumentValidationError, read_txt, validate_text


_FIELD_LABELS = {
    TaskField.TITLE: "Título",
    TaskField.ASSIGNEE: "Responsável",
    TaskField.DUE_DATE: "Prazo",
    TaskField.STATUS: "Status",
}


def _analyze(document: str) -> None:
    from agents.gemini_agents import MAX_SUGGESTIONS
    from services.gemini import GeminiError
    from workflows.analysis import analyze_document

    try:
        with st.spinner("Consultando o catálogo e analisando o documento…"):
            report = analyze_document(document, DEMO_TASKS)
    except (DocumentValidationError, GeminiError) as error:
        st.error(str(error))
        return

    if report.limit_reached:
        st.warning(
            f"O limite de {MAX_SUGGESTIONS} sugestões foi atingido. "
            "A análise pode estar incompleta."
        )

    if not report.reviews:
        st.info("A análise não encontrou alterações confirmadas para as tarefas consultadas.")
        return

    st.subheader("Sugestões pendentes de revisão")
    for review in report.reviews:
        result = review.validation
        proposal = result.suggestion
        st.text(f"{proposal.task_id} · {_FIELD_LABELS[proposal.field]} → {proposal.proposed_value}")
        with st.expander("Evidência e validação", expanded=True):
            st.text(proposal.evidence.excerpt)
            st.text(result.justification)
            for issue in result.issues:
                st.text(f"Alerta — {issue}")


def main() -> None:
    st.set_page_config(page_title="SyncAI · Revisão de documentos", layout="centered")
    st.title("SyncAI")
    st.write("Organize atualizações de projetos a partir de documentos.")
    st.caption("Marco 3 · Engenharia de Software · UNIPAMPA")

    st.subheader("Documento do projeto")
    st.caption(
        f"Use um arquivo TXT em UTF-8 ou cole o texto. "
        f"Limite de {MAX_DOCUMENT_BYTES // 1_000_000} MB."
    )
    source = st.radio("Origem do documento", ("Enviar arquivo TXT", "Inserir texto"), horizontal=True)

    with st.expander("Catálogo local de demonstração"):
        for task in DEMO_TASKS:
            st.caption(f"{task.id} · {task.title}")

    with st.form("document"):
        if source == "Enviar arquivo TXT":
            uploaded = st.file_uploader("Arquivo TXT", type=["txt"])
        else:
            manual_text = st.text_area("Texto do documento", height=220)
        submitted = st.form_submit_button("Validar documento", type="primary")
        st.caption("A análise envia o documento ao Gemini e consulta tarefas fictícias do catálogo local.")
        analyze = st.form_submit_button("Analisar com Gemini")

    if submitted or analyze:
        try:
            if source == "Enviar arquivo TXT":
                if uploaded is None:
                    raise DocumentValidationError("Selecione um arquivo TXT.")
                document = read_txt(uploaded.name, uploaded.getvalue())
            else:
                document = validate_text(manual_text)
        except DocumentValidationError as error:
            st.error(str(error))
        else:
            st.success("Documento válido.")
            with st.expander("Prévia do documento", expanded=True):
                st.text(document)

            if analyze:
                _analyze(document)


if __name__ == "__main__":
    main()
