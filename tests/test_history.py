from dataclasses import replace
from datetime import date

import pytest

from models.review import ExecutionResult, start_review
from models.tasks import ApprovalStatus, Evidence, Review, Suggestion, Task, TaskField, ValidationResult
from services.history import HistoryError, HistoryStore

DOCUMENT = "Ata secreta: PORTAL-1 muda o prazo para 10/12 e Ana assume."
TASKS = (Task("PORTAL-1", "Formulário", "Bruno", date(2026, 12, 8), "A fazer"),)


def _batch():
    reviews = tuple(
        Review(ValidationResult(Suggestion("PORTAL-1", field, value, Evidence(excerpt)), issues, "Consta na ata."))
        for field, value, excerpt, issues in (
            (TaskField.DUE_DATE, date(2026, 12, 10), "prazo para 10/12", ()),
            (TaskField.ASSIGNEE, "Ana", "Ana assume", ("Membro não confirmado.",)),
        )
    )
    return start_review(DOCUMENT, reviews, TASKS)


def _decide(batch, index, **changes):
    reviews = list(batch.reviews)
    reviews[index] = replace(reviews[index], **changes)
    return replace(batch, reviews=tuple(reviews))


def test_records_analysis_without_document_and_keeps_original_proposal(tmp_path) -> None:
    store = HistoryStore(tmp_path / "h.db")
    batch = _batch()
    analysis_id = store.record_analysis(batch, "trello")
    batch = _decide(batch, 0, manual_value=date(2026, 12, 11), status=ApprovalStatus.APPROVED)
    store.sync(analysis_id, batch)

    due, assignee = store.records()
    assert (due["source"], due["task_title"], due["field"]) == ("trello", "Formulário", "due_date")
    assert (due["previous_value"], due["proposed_value"], due["manual_value"]) == (
        "2026-12-08", "2026-12-10", "2026-12-11"
    )
    assert (due["state"], due["evidence"], due["justification"]) == ("approved", "prazo para 10/12", "Consta na ata.")
    assert due["decided_at"] and not due["executed_at"]
    assert (assignee["state"], assignee["alerts"], assignee["decided_at"]) == (
        "pending", "Membro não confirmado.", None
    )
    raw = (tmp_path / "h.db").read_bytes()
    assert b"Ata secreta" not in raw


def test_repeated_sync_does_not_duplicate_or_touch_timestamps(tmp_path) -> None:
    store = HistoryStore(tmp_path / "h.db")
    batch = _decide(_batch(), 1, status=ApprovalStatus.REJECTED)
    analysis_id = store.record_analysis(batch, "simulado")
    before = store.records()
    for _ in range(5):
        store.sync(analysis_id, batch)
    assert store.records() == before
    assert len(before) == 2


def test_execution_failure_is_not_recorded_as_success(tmp_path) -> None:
    store = HistoryStore(tmp_path / "h.db")
    batch = _batch()
    analysis_id = store.record_analysis(batch, "trello")
    batch = _decide(batch, 0, status=ApprovalStatus.APPROVED)
    batch = _decide(batch, 1, status=ApprovalStatus.APPROVED)
    batch = _decide(batch, 0, status=ApprovalStatus.EXECUTED)
    batch = replace(batch, execution_results=(ExecutionResult(0), ExecutionResult(1, "O cartão foi alterado.")))
    store.sync(analysis_id, batch)

    executed, failed = store.records()
    assert (executed["state"], executed["execution_error"]) == ("executed", None)
    assert (failed["state"], failed["execution_error"]) == ("failed", "O cartão foi alterado.")
    assert failed["executed_at"]
    assert [row["task_id"] for row in store.records(state="executed")] == ["PORTAL-1"]
    assert len(store.records(state="failed")) == 1


def test_history_survives_restart_and_filters_by_source(tmp_path) -> None:
    path = tmp_path / "h.db"
    HistoryStore(path).record_analysis(_batch(), "simulado")
    HistoryStore(path).record_analysis(_batch(), "trello")

    reopened = HistoryStore(path)
    assert len(reopened.records()) == 4
    assert {row["source"] for row in reopened.records(source="trello")} == {"trello"}
    assert reopened.records()[0]["source"] == "trello"  # mais recente primeiro


def test_invalid_source_and_unreachable_database(tmp_path) -> None:
    with pytest.raises(ValueError):
        HistoryStore(tmp_path / "h.db").record_analysis(_batch(), "jira")
    with pytest.raises(HistoryError, match="histórico local"):
        HistoryStore(tmp_path / "sem-pasta" / "h.db")
