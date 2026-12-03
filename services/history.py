"""Histórico persistente de análises, decisões humanas e execuções em SQLite (sem o documento integral)."""

import os
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from models.review import FieldValue, ReviewBatch
from models.tasks import ApprovalStatus

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "syncai.db"
SOURCES = ("simulado", "trello")
# Estado de cada sugestão no histórico: decisão humana e, depois dela, o resultado da execução.
STATES = ("pending", "approved", "rejected", "executed", "failed")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('simulado', 'trello')),
    document_chars INTEGER NOT NULL,
    suggestion_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id),
    position INTEGER NOT NULL,
    task_id TEXT NOT NULL,
    task_title TEXT,
    field TEXT NOT NULL,
    previous_value TEXT,
    proposed_value TEXT,
    manual_value TEXT,
    evidence TEXT NOT NULL,
    justification TEXT NOT NULL,
    alerts TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending', 'approved', 'rejected', 'executed', 'failed')),
    execution_error TEXT,
    decided_at TEXT,
    executed_at TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE (analysis_id, position)
);
"""


class HistoryError(Exception):
    """Falha ao ler ou gravar o histórico local."""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _text(value: FieldValue) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, date) else str(value)


def _state(batch: ReviewBatch, index: int) -> tuple[str, str | None]:
    status = batch.reviews[index].status
    if status is ApprovalStatus.EXECUTED:
        return "executed", None
    errors = [result.error for result in batch.execution_results if result.review_index == index and result.error]
    if errors:
        return "failed", errors[-1]
    return status.value, None


class HistoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or os.getenv("SYNCAI_DB_PATH") or DEFAULT_PATH)
        self._execute(lambda conn: conn.executescript(_SCHEMA))

    def _execute(self, action):
        try:
            with closing(sqlite3.connect(self.path)) as conn:
                conn.row_factory = sqlite3.Row
                with conn:
                    return action(conn)
        except sqlite3.Error as error:
            raise HistoryError(f"Não foi possível acessar o histórico local ({error}).") from None

    def record_analysis(self, batch: ReviewBatch, source: str) -> int:
        """Registra uma nova análise e suas sugestões. Deve ser chamado uma única vez por análise."""
        if source not in SOURCES:
            raise ValueError(f"Origem inválida: {source}")

        def insert(conn: sqlite3.Connection) -> int:
            cursor = conn.execute(
                "INSERT INTO analyses (created_at, source, document_chars, suggestion_count) VALUES (?, ?, ?, ?)",
                (_now(), source, len(batch.document), len(batch.reviews)),
            )
            self._upsert(conn, cursor.lastrowid, batch)
            return cursor.lastrowid

        return self._execute(insert)

    def sync(self, analysis_id: int, batch: ReviewBatch) -> None:
        """Atualiza decisões e execuções da análise. É idempotente: repetir não cria registros."""
        self._execute(lambda conn: self._upsert(conn, analysis_id, batch))

    def _upsert(self, conn: sqlite3.Connection, analysis_id: int, batch: ReviewBatch) -> None:
        now = _now()
        for index, review in enumerate(batch.reviews):
            validation = review.original.validation
            suggestion = validation.suggestion
            field = getattr(suggestion.field, "value", str(suggestion.field))
            task = review.task_at_review
            state, error = _state(batch, index)
            conn.execute(
                """
                INSERT INTO suggestions (
                    analysis_id, position, task_id, task_title, field, previous_value, proposed_value,
                    manual_value, evidence, justification, alerts, state, execution_error,
                    decided_at, executed_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (analysis_id, position) DO UPDATE SET
                    manual_value = excluded.manual_value,
                    decided_at = CASE WHEN suggestions.state = excluded.state THEN suggestions.decided_at
                        WHEN excluded.state IN ('approved', 'rejected') THEN excluded.updated_at
                        WHEN excluded.state = 'pending' THEN NULL
                        ELSE suggestions.decided_at END,
                    executed_at = CASE WHEN suggestions.state = excluded.state THEN suggestions.executed_at
                        WHEN excluded.state IN ('executed', 'failed') THEN excluded.updated_at
                        ELSE suggestions.executed_at END,
                    updated_at = CASE WHEN suggestions.state = excluded.state
                        AND suggestions.manual_value IS excluded.manual_value
                        THEN suggestions.updated_at ELSE excluded.updated_at END,
                    state = excluded.state,
                    execution_error = excluded.execution_error
                """,
                (
                    analysis_id, index, suggestion.task_id, task.title if task else None, field,
                    _text(getattr(task, field, None)) if task else None, _text(suggestion.proposed_value),
                    _text(review.manual_value), suggestion.evidence.excerpt, validation.justification,
                    "\n".join(validation.issues), state, error,
                    now if state in ("approved", "rejected") else None,
                    now if state in ("executed", "failed") else None, now,
                ),
            )

    def records(self, state: str | None = None, source: str | None = None) -> list[dict]:
        """Sugestões registradas, da mais recente para a mais antiga."""
        query = """
            SELECT s.*, a.created_at AS analyzed_at, a.source
            FROM suggestions s JOIN analyses a ON a.id = s.analysis_id
            WHERE (? IS NULL OR s.state = ?) AND (? IS NULL OR a.source = ?)
            ORDER BY a.id DESC, s.position
        """
        return self._execute(
            lambda conn: [dict(row) for row in conn.execute(query, (state, state, source, source))]
        )
