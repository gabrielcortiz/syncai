"""Painel Streamlit para revisão humana, execução local e catálogo."""

import re
from collections import Counter
from dataclasses import replace
from datetime import date
from html import escape

import streamlit as st

from models.review import FieldValue, HumanReview, ReviewBatch
from models.tasks import ApprovalStatus, Task, TaskField
from services.history import HistoryError, HistoryStore
from services.executor import approved_indices, execute_approved
from services.review import ReviewError, approve_review, check_candidate, edit_review, reject_review
from services.trello import TrelloConfig, TrelloService

_FIELD_LABELS = {
    TaskField.TITLE: "Título",
    TaskField.ASSIGNEE: "Responsável",
    TaskField.DUE_DATE: "Prazo",
    TaskField.STATUS: "Status",
}
_STATUS_LABELS = {
    ApprovalStatus.PENDING: "Pendente",
    ApprovalStatus.APPROVED: "Aprovada",
    ApprovalStatus.REJECTED: "Rejeitada",
    ApprovalStatus.EXECUTED: "Executada",
}
_STATUS_COLORS = {
    ApprovalStatus.PENDING: "yellow",
    ApprovalStatus.APPROVED: "blue",
    ApprovalStatus.REJECTED: "red",
    ApprovalStatus.EXECUTED: "green",
}
_ALL = "Todos"


def _safe_markdown(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]|~:$#])", r"\\\1", escape(text, quote=False))


def _value_label(value: FieldValue) -> str:
    if isinstance(value, date):
        return value.isoformat()
    return value if value is not None else "Sem valor"


def _field_label(review: HumanReview) -> str:
    field = review.original.validation.suggestion.field
    return _FIELD_LABELS[field] if isinstance(field, TaskField) else "Campo inválido"


def _current_value(review: HumanReview) -> FieldValue:
    field = review.original.validation.suggestion.field
    if review.task_at_review is not None and isinstance(field, TaskField):
        return getattr(review.task_at_review, field.value)
    return None


def _description(review: HumanReview) -> str:
    proposal = review.original.validation.suggestion
    return (
        f"{proposal.task_id} · {_field_label(review)} · "
        f"{_value_label(_current_value(review))} → {_value_label(review.value)}"
    )


def _decision_controls(document: str, review: HumanReview, prefix: str) -> HumanReview | None:
    pending = review.status is ApprovalStatus.PENDING
    editing = pending and st.session_state.get("active_editor") == prefix
    current_text = "" if review.value is None else _value_label(review.value)
    draft = current_text
    acknowledged = False
    opened = saved = cancelled = approved = False

    with st.form(prefix, border=False, enter_to_submit=False):
        if pending and review.original.validation.issues:
            acknowledged = st.checkbox(
                "Examinei os alertas da proposta original e decidi prosseguir com o valor em revisão.",
                key=f"{prefix}-alerts",
            )

        if pending:
            approve_col, edit_col, reject_col, _ = st.columns([1, 1, 1, 3], gap="small")
            approved = approve_col.form_submit_button("Aprovar", type="primary")
            opened = edit_col.form_submit_button("Editar", disabled=editing)
            rejected = reject_col.form_submit_button("Rejeitar")
        else:
            rejected = st.form_submit_button("Rejeitar")

        if editing:
            draft = st.text_input(
                "Novo valor", value=current_text, help="Para prazos, use AAAA-MM-DD.",
                key=f"{prefix}-value",
            )
            save_col, cancel_col, _ = st.columns([2, 2, 6], gap="small")
            saved = save_col.form_submit_button("Salvar edição")
            cancelled = cancel_col.form_submit_button("Cancelar")

    try:
        if rejected:
            return reject_review(review)
        if saved:
            return edit_review(document, review, draft)
        if approved:
            if draft != current_text:
                raise ReviewError("Salve a edição antes de aprovar o valor proposto.")
            return approve_review(document, review, acknowledged)
    except ReviewError as error:
        st.error(_safe_markdown(str(error)))
    if opened or cancelled:
        st.session_state["active_editor"] = prefix if opened else None
        st.session_state.pop(f"{prefix}-value", None)
        st.rerun()
    return None


def _render_card(batch: ReviewBatch, review: HumanReview, index: int, version: int) -> None:
    validation = review.original.validation
    proposal = validation.suggestion
    task_title = review.task_at_review.title if review.task_at_review else "Tarefa ausente"
    prefix = f"review-{version}-{index}"
    with st.container(border=True):
        title, state = st.columns([4, 1], gap="small")
        title.caption(f"{_safe_markdown(proposal.task_id)} · {_field_label(review)}")
        title.markdown(f"**{_safe_markdown(task_title)}**")
        state.badge(_STATUS_LABELS[review.status], color=_STATUS_COLORS[review.status])

        current, proposed = st.columns(2, gap="small")
        current.caption("Valor atual na revisão")
        current.markdown(_safe_markdown(_value_label(_current_value(review))))
        proposed.caption("Valor proposto" if review.manual_value is None else "Valor proposto · edição manual")
        proposed.markdown(f":blue[**{_safe_markdown(_value_label(review.value))}**]")

        if validation.issues:
            st.warning("**Alertas do Validador**\n\n" + "\n".join(
                f"- {_safe_markdown(issue)}" for issue in validation.issues
            ))
        if review.alerts_acknowledged:
            st.caption("Alertas examinados durante a aprovação.")
        if review.status is ApprovalStatus.PENDING:
            try:
                check_candidate(batch.document, review)
            except ReviewError as error:
                st.error(_safe_markdown(str(error)))

        with st.expander("Evidência e justificativa", expanded=False):
            if review.manual_value is not None:
                st.text(f"Valor sugerido originalmente: {_value_label(proposal.proposed_value)}")
                st.caption("A avaliação semântica se refere ao valor original.")
            st.caption("Evidência original")
            st.text(proposal.evidence.excerpt)
            st.caption("Justificativa do Validador")
            st.text(validation.justification)

        attempted = any(result.review_index == index for result in batch.execution_results)
        if not attempted and review.status in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED):
            updated = _decision_controls(batch.document, review, prefix)
            if updated is not None:
                reviews = list(batch.reviews)
                reviews[index] = updated
                st.session_state["review_batch"] = replace(batch, reviews=tuple(reviews))
                if st.session_state.get("active_editor") == prefix:
                    st.session_state.pop("active_editor", None)
                for suffix in ("value", "alerts"):
                    st.session_state.pop(f"{prefix}-{suffix}", None)
                st.rerun()


def _render_execution(
    batch: ReviewBatch, tasks: tuple[Task, ...], version: int, trello: TrelloConfig | None
) -> None:
    selected = approved_indices(batch)
    with st.container(border=True):
        heading, action = st.columns([3, 2], gap="small")
        heading.subheader("Execução no Trello" if trello else "Execução local")
        heading.markdown(f"**{len(selected)}** aprovadas para aplicar")
        if action.button(
            "Aplicar alterações aprovadas", type="primary", disabled=not selected, key=f"apply-{version}"
        ):
            if trello is None:
                updated_tasks, completed = execute_approved(tasks, batch)
            else:
                with st.spinner("Aplicando alterações no Trello…"), TrelloService(trello) as service:
                    updated_tasks, completed = execute_approved(tasks, batch, service.apply)
            st.session_state["local_tasks"] = updated_tasks
            st.session_state["review_batch"] = completed
            st.rerun()
        st.caption(
            "Cada alteração é gravada no quadro do Trello somente após conferir o valor atual do cartão."
            if trello else "As alterações são aplicadas somente ao catálogo fictício desta sessão."
        )
        if selected:
            with st.expander("Alterações selecionadas", expanded=True):
                for index in selected:
                    st.text(_description(batch.reviews[index]))
        if batch.execution_results:
            applied = sum(result.error is None for result in batch.execution_results)
            failed = len(batch.execution_results) - applied
            rejected = sum(review.status is ApprovalStatus.REJECTED for review in batch.reviews)
            pending = sum(review.status is ApprovalStatus.PENDING for review in batch.reviews)
            st.markdown(f"**Aplicadas: {applied} · Rejeitadas: {rejected} · Pendentes: {pending} · Falhas: {failed}**")
            for result in batch.execution_results:
                if result.error is not None:
                    description = _description(batch.reviews[result.review_index])
                    st.error(_safe_markdown(f"{description}. {result.error}"))
            with st.expander("Detalhes dos resultados"):
                for result in batch.execution_results:
                    if result.error is None:
                        st.text(f"Aplicada — {_description(batch.reviews[result.review_index])}")
                for review in batch.reviews:
                    if review.status in (ApprovalStatus.REJECTED, ApprovalStatus.PENDING):
                        st.text(f"{_STATUS_LABELS[review.status]} — {_description(review)}")


def render_reviews(
    batch: ReviewBatch | None, tasks: tuple[Task, ...], version: int, trello: TrelloConfig | None = None
) -> None:
    st.title("Revisão de sugestões")
    if batch is None:
        st.info("Analise um documento para iniciar a revisão.")
        return

    counts = Counter(review.status for review in batch.reviews)
    metrics = (
        ("Total", len(batch.reviews)),
        ("Pendentes", counts[ApprovalStatus.PENDING]),
        ("Aprovadas", counts[ApprovalStatus.APPROVED]),
        ("Rejeitadas", counts[ApprovalStatus.REJECTED]),
        ("Executadas", counts[ApprovalStatus.EXECUTED]),
    )
    for column, (label, value) in zip(st.columns(5, gap="small"), metrics):
        with column.container(border=True):
            st.metric(label, value)

    if batch.limit_reached:
        from agents.gemini_agents import MAX_SUGGESTIONS

        st.warning(
            f"O limite de {MAX_SUGGESTIONS} sugestões foi atingido. A análise pode estar incompleta."
        )
    if not batch.reviews:
        st.info("A análise não encontrou alterações confirmadas para as tarefas consultadas.")
        return

    _render_execution(batch, tasks, version, trello)
    heading, controls = st.columns([3, 2], gap="small")
    heading.subheader("Sugestões")
    options = (_ALL, *_STATUS_LABELS.values())
    selection = controls.selectbox(
        "Filtrar por estado",
        options,
        index=options.index(st.session_state.get("review_filter", _ALL)),
        key=f"filter-{version}",
    )
    st.session_state["review_filter"] = selection
    visible = [
        (index, review) for index, review in enumerate(batch.reviews)
        if selection == _ALL or selection == _STATUS_LABELS[review.status]
    ]
    if not visible:
        st.info("Nenhuma sugestão neste estado.")
    for index, review in visible:
        _render_card(batch, review, index, version)


def render_catalog(tasks: tuple[Task, ...], from_trello: bool = False) -> None:
    st.title("Catálogo de tarefas")
    st.caption(
        "Cartões abertos do quadro do Trello. O identificador é o código curto do cartão."
        if from_trello else "Catálogo fictício atualizado pelas alterações aplicadas nesta sessão."
    )
    rows = [
        {
            "Identificador": task.id,
            "Tarefa": task.title,
            "Responsável": _value_label(task.assignee),
            "Prazo": _value_label(task.due_date),
            "Status": _value_label(task.status),
        }
        for task in tasks
    ]
    st.dataframe(rows, hide_index=True)


_HISTORY_STATES = {
    "pending": "Pendente",
    "approved": "Aprovada (não executada)",
    "rejected": "Rejeitada",
    "executed": "Executada",
    "failed": "Falha na execução",
}
_SOURCES = {"simulado": "Catálogo simulado", "trello": "Trello"}


def render_history() -> None:
    st.title("Histórico")
    st.caption(
        "Sugestões registradas em todas as análises, com a decisão humana e o resultado da execução. "
        "O documento analisado não é armazenado, apenas o trecho usado como evidência."
    )
    state_filter, source_filter = st.columns(2)
    state = state_filter.selectbox("Estado", (_ALL, *_HISTORY_STATES.values()), key="history_state")
    source = source_filter.selectbox("Origem", (_ALL, *_SOURCES.values()), key="history_source")
    try:
        records = HistoryStore().records(
            next((k for k, v in _HISTORY_STATES.items() if v == state), None),
            next((k for k, v in _SOURCES.items() if v == source), None),
        )
    except HistoryError as error:
        st.error(str(error))
        return
    if not records:
        st.info("Nenhum registro encontrado.")
        return
    st.markdown(f"**{len(records)}** registros")
    labels = {field.value: label for field, label in _FIELD_LABELS.items()}
    st.dataframe(
        [
            {
                "Análise": row["analyzed_at"].replace("T", " ")[:16],
                "Origem": _SOURCES[row["source"]],
                "Tarefa": f"{row['task_id']} — {row['task_title']}" if row["task_title"] else row["task_id"],
                "Campo": labels.get(row["field"], row["field"]),
                "Valor anterior": row["previous_value"] or "—",
                "Proposta original": row["proposed_value"] or "—",
                "Valor manual": row["manual_value"] or "—",
                "Estado": _HISTORY_STATES[row["state"]],
                "Erro de execução": row["execution_error"] or "—",
                "Decisão em": (row["decided_at"] or "—").replace("T", " ")[:16],
                "Execução em": (row["executed_at"] or "—").replace("T", " ")[:16],
                "Evidência": row["evidence"],
                "Justificativa": row["justification"],
                "Alertas": row["alerts"] or "—",
            }
            for row in records
        ],
        hide_index=True,
    )
