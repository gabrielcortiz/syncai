"""Consulta local de tarefas em memória, somente leitura."""

from collections.abc import Callable
from dataclasses import asdict

from models.tasks import Task

MAX_LOOKUP_RESULTS = 20


def task_data(task: Task) -> dict[str, object]:
    values: dict[str, object] = asdict(task)
    values["due_date"] = task.due_date.isoformat() if task.due_date else None
    return values


def task_lookup(tasks: tuple[Task, ...]) -> Callable[[str], list[dict[str, object]]]:
    def search(query: str) -> list[dict[str, object]]:
        term = query.strip().casefold()
        matches = [task for task in tasks if task.id.casefold() == term]
        if not matches:
            matches = [task for task in tasks if term in f"{task.id} {task.title}".casefold()]
        return [task_data(task) for task in matches[:MAX_LOOKUP_RESULTS]]

    return search
