"""Coordenação local entre análise, validação e revisão."""

from agents.contracts import Analyst, Validator
from models.tasks import Review, Task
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
    return tuple(
        Review(validation=validator.validate(document, tasks, suggestion))
        for suggestion in suggestions
    )
