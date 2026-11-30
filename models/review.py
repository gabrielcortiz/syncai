"""Decisões humanas e resultados de execução de uma rodada de análise."""

from dataclasses import dataclass
from datetime import date

from models.tasks import ApprovalStatus, Review, Task

FieldValue = str | date | None


@dataclass(frozen=True)
class HumanReview:
    original: Review
    task_at_review: Task | None
    status: ApprovalStatus = ApprovalStatus.PENDING
    manual_value: str | date | None = None
    alerts_acknowledged: bool = False

    @property
    def value(self) -> FieldValue:
        if self.manual_value is not None:
            return self.manual_value
        return self.original.validation.suggestion.proposed_value


@dataclass(frozen=True)
class ExecutionResult:
    review_index: int
    error: str | None = None


@dataclass(frozen=True)
class ReviewBatch:
    document: str
    reviews: tuple[HumanReview, ...]
    limit_reached: bool = False
    execution_results: tuple[ExecutionResult, ...] = ()


def start_review(
    document: str, reviews: tuple[Review, ...], tasks: tuple[Task, ...], limit_reached: bool = False
) -> ReviewBatch:
    catalog = {task.id: task for task in tasks}
    return ReviewBatch(
        document,
        tuple(
            HumanReview(review, catalog.get(review.validation.suggestion.task_id)) for review in reviews
        ),
        limit_reached,
    )
