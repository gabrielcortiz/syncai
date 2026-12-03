import json
from dataclasses import replace
from datetime import date
from zoneinfo import ZoneInfo

import httpx2
import pytest

from models.review import start_review
from models.tasks import ApprovalStatus, Evidence, Review, Suggestion, TaskField, ValidationResult
from services.executor import execute_approved
from services.review import approve_review
from services.trello import TrelloConfig, TrelloError, TrelloService

CONFIG = TrelloConfig("chave", "segredo", "QUADRO", ZoneInfo("America/Sao_Paulo"))
LISTS = [{"id": "L1", "name": "A fazer"}, {"id": "L2", "name": "Em andamento"}]
MEMBERS = [{"id": "M1", "fullName": "Bruno Costa", "username": "bruno"}]


class FakeTrello:
    def __init__(self) -> None:
        self.card = {
            "id": "C1", "shortLink": "abc123", "name": "Revisar formulário", "closed": False,
            "idList": "L1", "idMembers": [], "due": "2026-12-08T15:00:00.000Z",
        }
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/1/boards/QUADRO/lists":
            return httpx2.Response(200, json=LISTS)
        if path == "/1/boards/QUADRO/members":
            return httpx2.Response(200, json=MEMBERS)
        if path == "/1/boards/QUADRO/cards":
            return httpx2.Response(200, json=[self.card])
        if path == "/1/cards/abc123":
            if request.method == "PUT":
                for key, value in request.url.params.items():
                    self.card[key] = [value] if key == "idMembers" else value
            return httpx2.Response(200, json=self.card)
        return httpx2.Response(404)

    def service(self) -> TrelloService:
        return TrelloService(CONFIG, httpx2.MockTransport(self))


def test_fetch_tasks_maps_cards_and_keeps_credentials_out_of_urls() -> None:
    fake = FakeTrello()
    fake.card["idMembers"] = ["M1"]
    with fake.service() as service:
        (task,) = service.fetch_tasks()

    assert (task.id, task.title, task.assignee, task.status) == (
        "abc123", "Revisar formulário", "Bruno Costa", "A fazer"
    )
    assert task.due_date == date(2026, 12, 8)
    for request in fake.requests:
        assert "segredo" not in str(request.url)
        assert 'oauth_token="segredo"' in request.headers["Authorization"]


@pytest.mark.parametrize(
    ("field", "value", "param", "expected"),
    [
        (TaskField.STATUS, "em andamento", "idList", "L2"),
        (TaskField.ASSIGNEE, "Bruno Costa", "idMembers", ["M1"]),
        (TaskField.TITLE, "Novo título", "name", "Novo título"),
        (TaskField.DUE_DATE, date(2026, 12, 10), "due", "2026-12-10T15:00:00Z"),
    ],
)
def test_apply_writes_each_field(field, value, param, expected) -> None:
    fake = FakeTrello()
    with fake.service() as service:
        (task,) = service.fetch_tasks()
        updated = service.apply(task, field, value)

    assert fake.card[param] == expected
    assert updated.id == "abc123"


def test_apply_refuses_when_card_changed_since_review() -> None:
    fake = FakeTrello()
    with fake.service() as service:
        (task,) = service.fetch_tasks()
        fake.card["idList"] = "L2"
        with pytest.raises(TrelloError, match="alterado no Trello"):
            service.apply(task, TaskField.STATUS, "Em andamento")
    assert not any(request.method == "PUT" for request in fake.requests)


def test_apply_rejects_unknown_list() -> None:
    fake = FakeTrello()
    with fake.service() as service:
        (task,) = service.fetch_tasks()
        with pytest.raises(TrelloError, match="lista única"):
            service.apply(task, TaskField.STATUS, "Bloqueado")


def test_executor_records_trello_failures_and_successes() -> None:
    fake = FakeTrello()
    document = "Formulário vai para Em andamento; também para Bloqueado."
    with fake.service() as service:
        tasks = service.fetch_tasks()
        reviews = tuple(
            Review(ValidationResult(Suggestion("abc123", field, value, Evidence(document))))
            for field, value in ((TaskField.STATUS, "Em andamento"), (TaskField.TITLE, "Formulário v2"))
        )
        batch = start_review(document, reviews, tasks)
        batch = replace(batch, reviews=tuple(approve_review(document, r, False) for r in batch.reviews))
        updated, done = execute_approved(tasks, batch, service.apply)

    assert [r.error for r in done.execution_results] == [None, None]
    assert all(r.status is ApprovalStatus.EXECUTED for r in done.reviews)
    assert (updated[0].status, updated[0].title) == ("Em andamento", "Formulário v2")


@pytest.mark.parametrize(("status", "message"), [(401, "recusou o acesso"), (404, "não encontrado"), (429, "Limite")])
def test_api_errors_become_safe_messages(status: int, message: str) -> None:
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status, text="segredo"))
    with TrelloService(CONFIG, transport) as service, pytest.raises(TrelloError, match=message) as error:
        service.fetch_tasks()
    assert "segredo" not in str(error.value)


def test_connection_errors_become_safe_messages() -> None:
    def fail(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("segredo")

    with TrelloService(CONFIG, httpx2.MockTransport(fail)) as service, pytest.raises(TrelloError, match="conexão"):
        service.fetch_tasks()


def test_config_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    assert TrelloConfig.from_env() is None
    monkeypatch.setenv("TRELLO_API_KEY", "k")
    with pytest.raises(TrelloError, match="TRELLO_API_TOKEN, TRELLO_BOARD_ID"):
        TrelloConfig.from_env()
    monkeypatch.setenv("TRELLO_API_TOKEN", "t")
    monkeypatch.setenv("TRELLO_BOARD_ID", "b")
    assert TrelloConfig.from_env().board_id == "b"


def test_apply_blocks_assignee_change_on_card_with_multiple_members() -> None:
    fake = FakeTrello()
    fake.card["idMembers"] = ["M1", "M2"]
    with fake.service() as service:
        (task,) = service.fetch_tasks()
        with pytest.raises(TrelloError, match="mais de um responsável"):
            service.apply(task, TaskField.ASSIGNEE, "Bruno Costa")
        assert not any(request.method == "PUT" for request in fake.requests)
        service.apply(task, TaskField.TITLE, "Outro título")  # outros campos seguem permitidos
    assert fake.card["idMembers"] == ["M1", "M2"]


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda fake: fake.card.pop("shortLink"),
        lambda fake: fake.card.update(idMembers="M1"),
        lambda fake: fake.card.update(due="não é data"),
        lambda fake: fake.card.update(name=None),
    ],
)
def test_incomplete_cards_become_safe_errors(corrupt) -> None:
    fake = FakeTrello()
    corrupt(fake)
    with fake.service() as service, pytest.raises(TrelloError, match="incompletos ou inesperados"):
        service.fetch_tasks()


@pytest.mark.parametrize(
    "path, body",
    [
        ("/1/boards/QUADRO/cards", {"erro": "x"}),
        ("/1/boards/QUADRO/lists", [{"nome": "sem id"}]),
        ("/1/boards/QUADRO/members", "texto"),
    ],
)
def test_unexpected_board_payloads_become_safe_errors(path: str, body: object) -> None:
    fake = FakeTrello()

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=body) if request.url.path == path else fake(request)

    with TrelloService(CONFIG, httpx2.MockTransport(handler)) as service:
        with pytest.raises(TrelloError, match="incompletos ou inesperados"):
            service.fetch_tasks()


def test_executor_records_incomplete_write_response_without_crashing() -> None:
    fake = FakeTrello()
    document = "Formulário vai para Em andamento."

    def handler(request: httpx2.Request) -> httpx2.Response:
        response = fake(request)
        return httpx2.Response(200, json={"id": "C1"}) if request.method == "PUT" else response

    with TrelloService(CONFIG, httpx2.MockTransport(handler)) as service:
        tasks = service.fetch_tasks()
        review = Review(ValidationResult(Suggestion("abc123", TaskField.STATUS, "Em andamento", Evidence(document))))
        batch = start_review(document, (review,), tasks)
        batch = replace(batch, reviews=tuple(approve_review(document, r, False) for r in batch.reviews))
        _, completed = execute_approved(tasks, batch, service.apply)

    assert "incompletos ou inesperados" in completed.execution_results[0].error
    assert completed.reviews[0].status is not ApprovalStatus.EXECUTED
