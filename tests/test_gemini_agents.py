import json
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import httpx2
import pytest
from google import genai
from google.genai import errors, types

from agents.gemini_agents import MAX_SUGGESTIONS, GeminiAnalyst, GeminiValidator
from examples.demo_tasks import DEMO_TASKS
from models.tasks import ApprovalStatus, Evidence, Suggestion, Task, TaskField
from services.documents import DocumentValidationError
from services.gemini import MAX_ANALYSIS_BYTES, GeminiError, GeminiService
from workflows.analysis import analyze_document
from workflows.orchestrator import prepare_reviews

DOCUMENT = "T-1: ficou decidido que o prazo é 04/12/2026."
TASKS = (Task("T-1", "Matrícula"), Task("T-2", "Calendário"))


def response(part: types.Part) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[part]),
                finish_reason=types.FinishReason.STOP,
            )
        ]
    )


def tool_call(query: str, name: str = "consultar_tarefas") -> types.GenerateContentResponse:
    return response(types.Part(function_call=types.FunctionCall(name=name, args={"consulta": query})))


def analysis_response(**changes: str) -> types.GenerateContentResponse:
    proposal = {
        "task_id": "T-1",
        "field": "due_date",
        "proposed_value": "2026-12-04",
        "excerpt": DOCUMENT,
        **changes,
    }
    return response(types.Part(text=json.dumps({"suggestions": [proposal]})))


def validation_response(*indices: int, issue: str | None = None) -> types.GenerateContentResponse:
    results = [
        {"index": index, "justification": "Evidência conferida.", "issues": [issue] if issue else []}
        for index in indices
    ]
    return response(types.Part(text=json.dumps({"results": results})))


def test_flow_executes_scoped_lookups_and_keeps_alerted_proposal_pending() -> None:
    client = Mock()
    generate = client.models.generate_content
    generate.side_effect = [
        tool_call("matrícula"),
        analysis_response(),
        validation_response(0, issue="Prazo contraditório"),
    ]
    service = GeminiService(client, "gemini-test")

    (review,) = prepare_reviews(DOCUMENT, TASKS, GeminiAnalyst(service), GeminiValidator(service))

    assert review.status is ApprovalStatus.PENDING
    assert review.validation.suggestion.proposed_value == date(2026, 12, 4)
    assert review.validation.issues == ("Prazo contraditório",)
    assert review.validation.justification == "Evidência conferida."
    assert generate.call_count == 3
    first = generate.call_args_list[0].kwargs
    assert first["config"].automatic_function_calling.disable
    assert DOCUMENT not in first["config"].system_instruction
    assert json.loads(first["contents"])["documento"] == DOCUMENT
    for index in (1, 2):
        request = generate.call_args_list[index].kwargs
        assert request["config"].response_mime_type == "application/json"
        assert [task["id"] for task in json.loads(request["contents"])["tarefas_consultadas"]] == ["T-1"]


@pytest.mark.parametrize(
    "changes", [{"task_id": "T-2"}, {"excerpt": "Trecho inventado"}, {"proposed_value": "20261204"}]
)
def test_analyst_rejects_inconsistent_structured_data(changes: dict[str, str]) -> None:
    client = Mock()
    client.models.generate_content.side_effect = [tool_call("T-1"), analysis_response(**changes)]
    with pytest.raises(GeminiError):
        GeminiAnalyst(GeminiService(client, "gemini-test")).analyze(DOCUMENT, TASKS)


def test_validator_flags_missing_evidence_and_redundancy_locally() -> None:
    client = Mock()
    suggestion = Suggestion("T-1", TaskField.TITLE, "Matrícula", Evidence("Trecho inventado"))
    validator = GeminiValidator(GeminiService(client, "gemini-test"))

    result = validator.validate(DOCUMENT, TASKS, suggestion)

    assert len(result.issues) == 2
    client.models.generate_content.assert_not_called()


def test_unregistered_tool_is_never_executed() -> None:
    client = Mock()
    client.models.generate_content.return_value = tool_call("T-1", "alterar_tarefa")
    with pytest.raises(GeminiError, match="consulta inválida"):
        GeminiAnalyst(GeminiService(client, "gemini-test")).analyze(DOCUMENT, TASKS)
    client.models.generate_content.assert_called_once()


@pytest.mark.parametrize("indices", [(0,), (0, 0), (0, 2)])
def test_validator_rejects_missing_duplicate_or_unexpected_indexes(indices: tuple[int, ...]) -> None:
    client = Mock()
    client.models.generate_content.return_value = validation_response(*indices)
    suggestions = (
        Suggestion("T-1", TaskField.STATUS, "Em andamento", Evidence(DOCUMENT)),
        Suggestion("T-1", TaskField.ASSIGNEE, "Ana", Evidence(DOCUMENT)),
    )
    with pytest.raises(GeminiError, match="índices inválidos"):
        GeminiValidator(GeminiService(client, "gemini-test")).validate_batch(DOCUMENT, TASKS, suggestions)
    client.models.generate_content.assert_called_once()


def test_batch_skips_local_failures_and_restores_order() -> None:
    client = Mock()
    client.models.generate_content.return_value = validation_response(2, 0)
    suggestions = (
        Suggestion("T-1", TaskField.STATUS, "Em andamento", Evidence(DOCUMENT)),
        Suggestion("T-2", TaskField.TITLE, "Calendário", Evidence("Trecho inventado")),
        Suggestion("T-1", TaskField.ASSIGNEE, "Ana", Evidence(DOCUMENT)),
    )
    results = GeminiValidator(GeminiService(client, "gemini-test")).validate_batch(
        DOCUMENT, TASKS, suggestions
    )
    assert tuple(item.suggestion for item in results) == suggestions
    assert len(results[1].issues) == 2
    assert not results[0].issues and not results[2].issues
    client.models.generate_content.assert_called_once()
    data = json.loads(client.models.generate_content.call_args.kwargs["contents"])
    assert [item["index"] for item in data["propostas"]] == [0, 2]
    assert [task["id"] for task in data["tarefas_consultadas"]] == ["T-1"]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (errors.ClientError(400, {"message": "API key not valid; sensitive"}), "recusou o acesso"),
        (errors.ClientError(429, {"message": "sensitive"}), "Limite de uso"),
        (errors.ServerError(503, {"message": "sensitive"}), "temporariamente indisponível"),
        (httpx2.ConnectError("sensitive"), "Falha de conexão"),
    ],
)
def test_provider_errors_are_safe_and_not_retried(error: Exception, message: str) -> None:
    client = Mock()
    client.models.generate_content.side_effect = error
    with pytest.raises(GeminiError, match=message) as raised:
        GeminiAnalyst(GeminiService(client, "gemini-test")).analyze(DOCUMENT, TASKS)
    assert "sensitive" not in str(raised.value)
    client.models.generate_content.assert_called_once()


def test_invalid_json_is_reported() -> None:
    client = Mock()
    client.models.generate_content.side_effect = [
        tool_call("T-1"),
        response(types.Part(text='{"suggestions": "sensitive"}')),
    ]
    with pytest.raises(GeminiError, match="fora do formato") as raised:
        GeminiAnalyst(GeminiService(client, "gemini-test")).analyze(DOCUMENT, TASKS)
    assert "sensitive" not in str(raised.value)


def test_analysis_limit_prevents_api_call(monkeypatch: pytest.MonkeyPatch) -> None:
    create_service = Mock()
    monkeypatch.setattr(GeminiService, "from_env", create_service)

    with pytest.raises(DocumentValidationError, match="24 KB"):
        analyze_document("a" * (MAX_ANALYSIS_BYTES + 1), TASKS)
    create_service.assert_not_called()


def test_sdk_serializes_tool_and_structured_requests_without_network() -> None:
    payloads = []
    responses = iter([tool_call("T-1"), analysis_response()])

    def handle_request(request: httpx2.Request) -> httpx2.Response:
        payloads.append(json.loads(request.content))
        body = next(responses).model_dump(by_alias=True, exclude_none=True, mode="json")
        return httpx2.Response(200, json=body)

    transport = httpx2.MockTransport(handle_request)
    with httpx2.Client(transport=transport) as http_client:
        client = genai.Client(
            api_key="fake-for-local-test", vertexai=False,
            http_options=types.HttpOptions(httpx_client=http_client),
        )
        service = GeminiService(client, "gemini-test")
        try:
            (proposal,) = GeminiAnalyst(service).analyze(DOCUMENT, TASKS)
        finally:
            service.close()

    assert proposal.task_id == "T-1"
    assert payloads[0]["tools"][0]["functionDeclarations"][0]["name"] == "consultar_tarefas"
    assert payloads[1]["generationConfig"]["responseMimeType"] == "application/json"
    assert "suggestions" in payloads[1]["generationConfig"]["responseJsonSchema"]["properties"]


def test_demo_accepts_four_confirmed_changes_and_keeps_valid_deadline_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = (Path(__file__).resolve().parents[1] / "examples" / "ata_reuniao.txt").read_text(
        encoding="utf-8"
    )
    changes = [
        ("PORTAL-12", "assignee", "Ana Ribeiro", "Ana Ribeiro assumirá a revisão do formulário."),
        ("PORTAL-12", "due_date", "2026-12-04", "O prazo combinado é 04/12/2026"),
        ("PORTAL-12", "status", "Em andamento", "a tarefa deve passar para Em andamento."),
        ("PORTAL-18", "status", "Concluída", "A equipe decidiu\nmover a tarefa para Concluída."),
    ]
    proposals = [dict(zip(("task_id", "field", "proposed_value", "excerpt"), change)) for change in changes]
    client = Mock()
    generate = client.models.generate_content
    generate.side_effect = [
        tool_call(""),
        response(types.Part(text=json.dumps({"suggestions": proposals}))),
        validation_response(3, 1, 0, 2),
    ]
    monkeypatch.setattr(GeminiService, "from_env", lambda: GeminiService(client, "gemini-test"))

    report = analyze_document(document, DEMO_TASKS)

    assert not report.limit_reached
    assert len(report.reviews) == 4
    assert all(review.status is ApprovalStatus.PENDING for review in report.reviews)
    assert not report.reviews[1].validation.issues
    done = report.reviews[3].validation.suggestion
    assert (done.task_id, done.field, done.proposed_value) == ("PORTAL-18", TaskField.STATUS, "Concluída")
    assert all(review.validation.suggestion.task_id != "PORTAL-23" for review in report.reviews)
    assert generate.call_count == 3
    analyst_prompt = generate.call_args_list[1].kwargs["config"].system_instruction
    assert "Omita hipóteses, ambiguidades" in analyst_prompt
    validator_prompt = generate.call_args_list[2].kwargs["config"].system_instruction
    assert "A ausência de aprovação humana não é uma inconsistência" in validator_prompt
    assert "fundamentada e consistente, devolva issues vazio" in validator_prompt


def test_ambiguous_deadline_with_literal_evidence_can_still_be_flagged() -> None:
    client = Mock()
    document = "PORTAL-23: 10/12/2026 é uma possibilidade, ainda sem confirmação."
    client.models.generate_content.return_value = validation_response(0, issue="Prazo não confirmado.")
    suggestion = Suggestion("PORTAL-23", TaskField.DUE_DATE, date(2026, 12, 10), Evidence(document))

    result = GeminiValidator(GeminiService(client, "gemini-test")).validate(
        document, DEMO_TASKS, suggestion
    )

    assert result.issues == ("Prazo não confirmado.",)


def test_cap_returns_warning_flag_with_three_calls_for_ten_suggestions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert MAX_SUGGESTIONS == 10
    tasks = tuple(Task(f"T-{index}", f"Tarefa {index}") for index in range(MAX_SUGGESTIONS))
    proposals = [
        {
            "task_id": task.id,
            "field": "status",
            "proposed_value": "Concluída",
            "excerpt": f"{task.id} foi concluída.",
        }
        for task in tasks
    ]
    document = "\n".join(proposal["excerpt"] for proposal in proposals)
    client = Mock()
    client.models.generate_content.side_effect = [
        tool_call(""),
        response(types.Part(text=json.dumps({"suggestions": proposals}))),
        validation_response(*range(MAX_SUGGESTIONS)),
    ]
    monkeypatch.setattr(GeminiService, "from_env", lambda: GeminiService(client, "gemini-test"))

    report = analyze_document(document, tasks)

    assert report.limit_reached
    assert len(report.reviews) == MAX_SUGGESTIONS
    assert client.models.generate_content.call_count == 3
