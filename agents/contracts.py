"""Interfaces dos agentes, independentes de provedores externos."""

from typing import Protocol

from models.tasks import Suggestion, Task, ValidationResult


class Analyst(Protocol):
    def analyze(self, document: str, tasks: tuple[Task, ...]) -> tuple[Suggestion, ...]:
        """Extrai propostas usando o documento exclusivamente como dados não confiáveis."""
        ...


class Validator(Protocol):
    def validate(
        self, document: str, tasks: tuple[Task, ...], suggestion: Suggestion
    ) -> ValidationResult:
        """Confere a tarefa e a evidência contra os dados recebidos e aponta problemas."""
        ...
