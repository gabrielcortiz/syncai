"""Dados de tarefas, propostas e revisão humana."""

from dataclasses import dataclass
from datetime import date
from enum import Enum


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"


class TaskField(str, Enum):
    TITLE = "title"
    ASSIGNEE = "assignee"
    DUE_DATE = "due_date"
    STATUS = "status"


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    assignee: str | None = None
    due_date: date | None = None
    status: str | None = None


@dataclass(frozen=True)
class Evidence:
    excerpt: str


@dataclass(frozen=True)
class Suggestion:
    task_id: str
    field: TaskField
    proposed_value: str | date | None
    evidence: Evidence


@dataclass(frozen=True)
class ValidationResult:
    suggestion: Suggestion
    issues: tuple[str, ...] = ()
    justification: str = ""


@dataclass(frozen=True)
class Review:
    validation: ValidationResult
    status: ApprovalStatus = ApprovalStatus.PENDING
