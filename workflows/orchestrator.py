"""Coordenação local entre análise, validação e revisão."""

from agents.contracts import Analyst, BatchValidator, Validator
from models.tasks import Review, Suggestion, Task
from services.documents import validate_text


def prepare_reviews(
    document: str,
    tasks: tuple[Task, ...],
    analyst: Analyst,
    validator: Validator,
) -> tuple[Review, ...]:
    """Encaminha cada proposta validada à revisão humana, sempre como pendente."""
    document = validate_text(document)
    suggestions = analyst.analyze(document, tasks)
    return review_suggestions(document, tasks, suggestions, validator)


def review_suggestions(
    document: str,
    tasks: tuple[Task, ...],
    suggestions: tuple[Suggestion, ...],
    validator: Validator,
) -> tuple[Review, ...]:
    if not suggestions:
        return ()
    results = (
        validator.validate_batch(document, tasks, suggestions)
        if isinstance(validator, BatchValidator)
        else tuple(validator.validate(document, tasks, suggestion) for suggestion in suggestions)
    )
    return tuple(Review(validation=result) for result in results)
