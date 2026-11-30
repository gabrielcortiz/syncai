from unittest.mock import Mock

import pytest

from agents.contracts import Analyst, Validator
from models.tasks import ApprovalStatus, Evidence, Suggestion, Task, TaskField, ValidationResult
from services.documents import DocumentValidationError
from workflows.orchestrator import prepare_reviews


def test_workflow_preserves_validation_issues_and_requires_review() -> None:
    document = "Data sugerida, ainda sem confirmação."
    tasks = (Task(id="PORTAL-23", title="Atualizar perguntas frequentes"),)
    suggestion = Suggestion(tasks[0].id, TaskField.DUE_DATE, None, Evidence(document))
    analyst = Mock(spec=Analyst)
    analyst.analyze.return_value = (suggestion,)
    validator = Mock(spec=Validator)
    validation = ValidationResult(suggestion, ("Prazo sem confirmação.",))
    validator.validate.return_value = validation

    (review,) = prepare_reviews(document, tasks, analyst, validator)

    analyst.analyze.assert_called_once_with(document, tasks)
    validator.validate.assert_called_once_with(document, tasks, suggestion)
    assert review.validation == validation
    assert review.status is ApprovalStatus.PENDING


def test_invalid_document_never_reaches_agents() -> None:
    analyst = Mock(spec=Analyst)
    validator = Mock(spec=Validator)

    with pytest.raises(DocumentValidationError):
        prepare_reviews("", (), analyst, validator)

    analyst.analyze.assert_not_called()
    validator.validate.assert_not_called()
