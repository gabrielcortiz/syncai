"""Interface inicial do SyncAI."""

import streamlit as st

from services.documents import MAX_DOCUMENT_BYTES, DocumentValidationError, read_txt, validate_text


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

    with st.form("document"):
        if source == "Enviar arquivo TXT":
            uploaded = st.file_uploader("Arquivo TXT", type=["txt"])
        else:
            manual_text = st.text_area("Texto do documento", height=220)
        submitted = st.form_submit_button("Validar documento", type="primary")

    if submitted:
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

    st.divider()
    st.info(
        "Esta etapa valida e exibe documentos. Sugestões de IA, revisão humana "
        "e integração com o Trello estão previstas para as próximas etapas."
    )


if __name__ == "__main__":
    main()
