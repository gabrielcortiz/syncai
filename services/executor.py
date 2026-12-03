"""Aplica decisões explícitas a um catálogo (local ou externo) e devolve os resultados da rodada."""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from models.review import ExecutionResult, FieldValue, ReviewBatch
from models.tasks import ApprovalStatus, Task, TaskField
from services.review import ReviewError, check_candidate

Applier = Callable[[Task, TaskField, FieldValue], Task]


class ApplyError(Exception):
    """Falha ao gravar uma alteração no destino (por exemplo, no Trello)."""


def apply_locally(task: Task, field: TaskField, value: FieldValue) -> Task:
    return replace(task, **{field.value: value})


def approved_indices(batch: ReviewBatch) -> tuple[int, ...]:
    attempted = {result.review_index for result in batch.execution_results}
    return tuple(
        index
        for index, review in enumerate(batch.reviews)
        if review.status is ApprovalStatus.APPROVED and index not in attempted
    )


def execute_approved(
    tasks: tuple[Task, ...], batch: ReviewBatch, apply: Applier = apply_locally
) -> tuple[tuple[Task, ...], ReviewBatch]:
    selected = approved_indices(batch)
    if not selected:
        return tasks, batch

    catalog = {task.id: task for task in tasks}
    reviews = list(batch.reviews)
    results = list(batch.execution_results)
    proposals = {index: reviews[index].original.validation.suggestion for index in selected}
    targets = Counter(
        (proposal.task_id, proposal.field)
        for proposal in proposals.values()
        if isinstance(proposal.task_id, str) and isinstance(proposal.field, TaskField)
    )
    for index, suggestion in proposals.items():
        review = reviews[index]
        try:
            check_candidate(batch.document, review)
            if review.original.validation.issues and not review.alerts_acknowledged:
                raise ReviewError("Os alertas da proposta não foram tratados antes da aprovação.")
            task = catalog.get(suggestion.task_id)
            if task is None:
                raise ReviewError("A tarefa não existe mais no catálogo.")
            if targets[(suggestion.task_id, suggestion.field)] > 1:
                raise ReviewError("Há propostas aprovadas duplicadas ou conflitantes para o mesmo campo.")
            field = suggestion.field.value
            if getattr(task, field) != getattr(review.task_at_review, field):
                raise ReviewError("O valor atual mudou desde a revisão. Inicie uma nova análise.")
            catalog[task.id] = apply(task, suggestion.field, review.value)
        except (ReviewError, ApplyError) as error:
            results.append(ExecutionResult(index, str(error)))
        else:
            reviews[index] = replace(review, status=ApprovalStatus.EXECUTED)
            results.append(ExecutionResult(index))
    return tuple(catalog[task.id] for task in tasks), replace(
        batch, reviews=tuple(reviews), execution_results=tuple(results)
    )
