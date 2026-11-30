"""Validações determinísticas e transições da revisão humana."""

from dataclasses import replace
from datetime import date

from models.review import FieldValue, HumanReview
from models.tasks import ApprovalStatus, TaskField


class ReviewError(ValueError):
    """A proposta ou a transição de estado é inválida."""


def validate_value(field: TaskField, value: FieldValue) -> None:
    if field is TaskField.DUE_DATE:
        if type(value) is not date:
            raise ReviewError("Informe um prazo válido no formato AAAA-MM-DD.")
    elif (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 300
        or any(not char.isprintable() for char in value)
    ):
        raise ReviewError("Informe um texto de até 300 caracteres em uma única linha.")


def check_original(document: str, review: HumanReview) -> None:
    suggestion = review.original.validation.suggestion
    if review.task_at_review is None or review.task_at_review.id != suggestion.task_id:
        raise ReviewError("A tarefa não existia no catálogo apresentado na revisão.")
    if not isinstance(suggestion.field, TaskField):
        raise ReviewError("O campo proposto é inválido.")
    excerpt = suggestion.evidence.excerpt
    if not isinstance(excerpt, str) or not excerpt.strip() or excerpt not in document:
        raise ReviewError("A evidência precisa aparecer literalmente no documento original.")
    validate_value(suggestion.field, suggestion.proposed_value)


def check_candidate(document: str, review: HumanReview) -> None:
    check_original(document, review)
    field = review.original.validation.suggestion.field
    validate_value(field, review.value)
    if review.value == getattr(review.task_at_review, field.value):
        raise ReviewError("O valor proposto já consta no catálogo apresentado na revisão.")


def edit_review(document: str, review: HumanReview, raw_value: str) -> HumanReview:
    if review.status is not ApprovalStatus.PENDING:
        raise ReviewError("Somente sugestões pendentes podem ser editadas.")
    check_original(document, review)
    suggested = review.original.validation.suggestion
    value: str | date = raw_value.strip()
    if suggested.field is TaskField.DUE_DATE:
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise ReviewError("Informe um prazo válido no formato AAAA-MM-DD.") from None
        if parsed.isoformat() != value:
            raise ReviewError("Informe um prazo válido no formato AAAA-MM-DD.")
        value = parsed
    edited = replace(
        review,
        manual_value=value if value != suggested.proposed_value else None,
        alerts_acknowledged=False,
    )
    check_candidate(document, edited)
    return edited


def approve_review(document: str, review: HumanReview, acknowledge_alerts: bool) -> HumanReview:
    if review.status is not ApprovalStatus.PENDING:
        raise ReviewError("Somente sugestões pendentes podem ser aprovadas.")
    check_candidate(document, review)
    if review.original.validation.issues and not acknowledge_alerts:
        raise ReviewError("Confirme que examinou os alertas antes de aprovar.")
    return replace(review, status=ApprovalStatus.APPROVED, alerts_acknowledged=acknowledge_alerts)


def reject_review(review: HumanReview) -> HumanReview:
    if review.status not in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED):
        raise ReviewError("Somente sugestões pendentes ou aprovadas podem ser rejeitadas.")
    return replace(review, status=ApprovalStatus.REJECTED)
