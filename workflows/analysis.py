"""Ponto de entrada para a análise com Gemini."""

from dataclasses import dataclass

from agents.gemini_agents import GeminiAnalyst, GeminiValidator
from models.tasks import Review, Task
from services.documents import DocumentValidationError, validate_text
from services.gemini import MAX_ANALYSIS_BYTES, GeminiService
from workflows.orchestrator import review_suggestions


@dataclass(frozen=True)
class AnalysisReport:
    reviews: tuple[Review, ...]
    limit_reached: bool = False


def analyze_document(document: str, tasks: tuple[Task, ...]) -> AnalysisReport:
    document = validate_text(document)
    if len(document.encode("utf-8")) > MAX_ANALYSIS_BYTES:
        raise DocumentValidationError("Para análise com Gemini, use até 24 KB de texto.")
    if not tasks:
        return AnalysisReport(())
    service = GeminiService.from_env()
    try:
        suggestions, limit_reached = GeminiAnalyst(service).analyze_with_limit(document, tasks)
        reviews = review_suggestions(document, tasks, suggestions, GeminiValidator(service))
        return AnalysisReport(reviews, limit_reached)
    finally:
        service.close()
