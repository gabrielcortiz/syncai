from dataclasses import replace
from datetime import date

import pytest

from models.review import FieldValue, start_review
from models.tasks import ApprovalStatus, Evidence, Review, Suggestion, Task, TaskField, ValidationResult
from services.executor import approved_indices, execute_approved
from services.review import ReviewError, approve_review, edit_review, reject_review

DOCUMENT = "Em andamento após 4 de dezembro."
TASK = Task("T-1", "Formulário", status="A fazer")


def proposal(
    field: TaskField = TaskField.STATUS,
    value: FieldValue = "Em andamento",
    evidence: str = DOCUMENT,
    issues: tuple[str, ...] = (),
) -> Review:
    return Review(ValidationResult(Suggestion(TASK.id, field, value, Evidence(evidence)), issues))


def batch_with_approvals(*proposals: Review):
    batch = start_review(DOCUMENT, proposals, (TASK,))
    return replace(
        batch, reviews=tuple(approve_review(DOCUMENT, review, True) for review in batch.reviews)
    )


def test_approval_requires_treatment_of_alerts_and_rejection_removes_selection() -> None:
    batch = start_review(DOCUMENT, (proposal(issues=("Confirme a transição.",)),), (TASK,))
    (pending,) = batch.reviews

    with pytest.raises(ReviewError, match="examinou os alertas"):
        approve_review(DOCUMENT, pending, False)

    approved = approve_review(DOCUMENT, pending, True)
    assert approved.status is ApprovalStatus.APPROVED
    assert approved.alerts_acknowledged
    assert approved_indices(replace(batch, reviews=(approved,))) == (0,)

    rejected = reject_review(approved)
    assert rejected.status is ApprovalStatus.REJECTED
    assert not approved_indices(replace(batch, reviews=(rejected,)))
    with pytest.raises(ReviewError, match="pendentes"):
        approve_review(DOCUMENT, rejected, True)


def test_edit_keeps_original_and_needs_separate_approval() -> None:
    original = proposal(TaskField.DUE_DATE, date(2026, 12, 4), issues=("Verifique o prazo.",))
    batch = start_review(DOCUMENT, (original,), (TASK,))
    updated = edit_review(DOCUMENT, batch.reviews[0], "2026-12-07")

    assert updated.original is original
    assert updated.original.validation.suggestion.proposed_value == date(2026, 12, 4)
    assert updated.manual_value == date(2026, 12, 7)
    assert updated.status is ApprovalStatus.PENDING
    assert not updated.alerts_acknowledged

    approved = approve_review(DOCUMENT, updated, True)
    tasks, completed = execute_approved((TASK,), replace(batch, reviews=(approved,)))
    assert tasks[0].due_date == updated.manual_value
    assert completed.reviews[0].status is ApprovalStatus.EXECUTED
    assert completed.execution_results[0].error is None


@pytest.mark.parametrize(
    ("field", "value", "edited", "message"),
    [
        (TaskField.DUE_DATE, date(2026, 12, 4), "2026-02-30", "AAAA-MM-DD"),
        (TaskField.DUE_DATE, date(2026, 12, 4), "20261204", "AAAA-MM-DD"),
        (TaskField.STATUS, "Em andamento", " ", "300 caracteres"),
        (TaskField.STATUS, "Em andamento", "A fazer", "já consta"),
        (TaskField.TITLE, "Novo título", "Linha\nextra", "uma única linha"),
        (TaskField.ASSIGNEE, "Ana", "x" * 301, "300 caracteres"),
    ],
)
def test_invalid_edits_are_blocked(
    field: TaskField, value: FieldValue, edited: str, message: str
) -> None:
    (review,) = start_review(DOCUMENT, (proposal(field, value),), (TASK,)).reviews
    with pytest.raises(ReviewError, match=message):
        edit_review(DOCUMENT, review, edited)


def test_only_approved_suggestions_are_executed_and_success_is_not_repeated() -> None:
    batch = start_review(
        DOCUMENT,
        (proposal(), proposal(TaskField.TITLE, "Novo título"), proposal(TaskField.ASSIGNEE, "Ana")),
        (TASK,),
    )
    first, second, third = batch.reviews
    batch = replace(batch, reviews=(approve_review(DOCUMENT, first, False), reject_review(second), third))

    tasks, completed = execute_approved((TASK,), batch)

    assert tasks == (replace(TASK, status="Em andamento"),)
    assert [review.status for review in completed.reviews] == [
        ApprovalStatus.EXECUTED, ApprovalStatus.REJECTED, ApprovalStatus.PENDING
    ]
    assert len(completed.execution_results) == 1
    assert execute_approved(tasks, completed) == (tasks, completed)


@pytest.mark.parametrize("other_value", ["Em andamento", "Concluída"])
def test_duplicate_and_conflicting_targets_are_blocked_without_blocking_other_fields(
    other_value: str,
) -> None:
    batch = batch_with_approvals(proposal(), proposal(value=other_value), proposal(TaskField.ASSIGNEE, "Ana"))

    tasks, completed = execute_approved((TASK,), batch)

    assert tasks == (replace(TASK, assignee="Ana"),)
    assert all("duplicadas ou conflitantes" in (result.error or "") for result in completed.execution_results[:2])
    assert completed.execution_results[2].error is None
    assert execute_approved(tasks, completed) == (tasks, completed)


@pytest.mark.parametrize(
    ("tasks", "message"),
    [((replace(TASK, status="Concluída"),), "mudou desde a revisão"), ((), "não existe mais")],
)
def test_executor_checks_live_snapshot_and_logs_failure(tasks: tuple[Task, ...], message: str) -> None:
    batch = batch_with_approvals(proposal())
    unchanged, failed = execute_approved(tasks, batch)
    assert unchanged == tasks
    assert failed.reviews[0].status is ApprovalStatus.APPROVED
    assert message in (failed.execution_results[0].error or "")
    assert not approved_indices(failed)


@pytest.mark.parametrize(
    ("original", "message"),
    [
        (proposal(evidence="Inventada"), "literalmente"),
        (proposal(field="unknown"), "campo proposto é inválido"),
        (proposal(TaskField.DUE_DATE, "2026-12-04"), "AAAA-MM-DD"),
        (proposal(issues=("Confira o status.",)), "alertas"),
    ],
)
def test_executor_rechecks_even_if_approved_state_is_inconsistent(original: Review, message: str) -> None:
    batch = start_review(DOCUMENT, (original,), (TASK,))
    batch = replace(batch, reviews=(replace(batch.reviews[0], status=ApprovalStatus.APPROVED),))

    unchanged, failed = execute_approved((TASK,), batch)

    assert unchanged == (TASK,)
    assert message in (failed.execution_results[0].error or "")


def test_executor_rechecks_manual_value() -> None:
    batch = batch_with_approvals(proposal(TaskField.DUE_DATE, date(2026, 12, 4)))
    batch = replace(batch, reviews=(replace(batch.reviews[0], manual_value="data inválida"),))
    tasks, completed = execute_approved((TASK,), batch)
    assert tasks == (TASK,)
    assert "AAAA-MM-DD" in (completed.execution_results[0].error or "")
