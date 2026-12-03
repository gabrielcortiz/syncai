"""Integração com a API REST do Trello: leitura do quadro e aplicação de alterações aprovadas."""

import os
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx2
from dotenv import load_dotenv

from models.review import FieldValue
from models.tasks import Task, TaskField
from services.executor import ApplyError

API_URL = "https://api.trello.com/1"
DEFAULT_TIMEZONE = "America/Sao_Paulo"
_CARD_FIELDS = "name,due,idList,idMembers,shortLink,closed"
# Prazos sem horário são gravados ao meio-dia local para não mudarem de dia ao converter para UTC.
_DUE_TIME = time(12, 0)


class TrelloError(ApplyError):
    """Falha de configuração, comunicação ou resposta do Trello."""


def _api_message(code: int) -> str:
    if code in (401, 403):
        return "O Trello recusou o acesso. Verifique TRELLO_API_KEY, TRELLO_API_TOKEN e as permissões do quadro."
    if code == 404:
        return "Quadro ou cartão não encontrado no Trello. Verifique TRELLO_BOARD_ID."
    if code == 429:
        return "Limite de requisições do Trello atingido. Tente novamente em alguns segundos."
    if code >= 500:
        return "O Trello está temporariamente indisponível. Tente novamente mais tarde."
    return "O Trello recusou a solicitação."


@dataclass(frozen=True)
class TrelloConfig:
    api_key: str
    api_token: str
    board_id: str
    timezone: ZoneInfo

    @classmethod
    def from_env(cls) -> "TrelloConfig | None":
        """Retorna None quando o Trello não está configurado; falha se a configuração estiver incompleta."""
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        values = {
            name: os.getenv(name, "").strip()
            for name in ("TRELLO_API_KEY", "TRELLO_API_TOKEN", "TRELLO_BOARD_ID")
        }
        if not any(values.values()):
            return None
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise TrelloError(f"Configure {', '.join(missing)} no arquivo .env para usar o Trello.")
        zone_name = os.getenv("TRELLO_TIMEZONE", "").strip() or DEFAULT_TIMEZONE
        try:
            zone = ZoneInfo(zone_name)
        except (ZoneInfoNotFoundError, ValueError):
            raise TrelloError("TRELLO_TIMEZONE inválido. Use um nome como America/Sao_Paulo.") from None
        return cls(
            values["TRELLO_API_KEY"], values["TRELLO_API_TOKEN"], values["TRELLO_BOARD_ID"], zone
        )


@dataclass(frozen=True)
class _Board:
    lists: dict[str, str]  # id -> nome
    members: dict[str, str]  # id -> nome completo


class TrelloService:
    """Cliente síncrono e limitado ao quadro configurado."""

    def __init__(self, config: TrelloConfig, transport: httpx2.BaseTransport | None = None) -> None:
        self._config = config
        self._client = httpx2.Client(
            base_url=API_URL,
            timeout=15,
            transport=transport,
            # O cabeçalho evita que a chave e o token apareçam em URLs e logs.
            headers={
                "Authorization": (
                    f'OAuth oauth_consumer_key="{config.api_key}", oauth_token="{config.api_token}"'
                ),
                "Accept": "application/json",
            },
        )
        self._board: _Board | None = None

    def __enter__(self) -> "TrelloService":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **params: object) -> object:
        try:
            response = self._client.request(method, path, params=params or None)
        except (httpx2.RequestError, TimeoutError):
            raise TrelloError("Falha de conexão com o Trello. Tente novamente mais tarde.") from None
        if response.status_code >= 400:
            raise TrelloError(_api_message(response.status_code))
        try:
            return response.json()
        except ValueError:
            raise TrelloError("O Trello retornou uma resposta inválida.") from None

    def _load_board(self) -> _Board:
        if self._board is None:
            board = self._config.board_id
            lists = self._request("GET", f"/boards/{board}/lists", fields="name")
            members = self._request("GET", f"/boards/{board}/members", fields="fullName,username")
            self._board = _Board(
                {item["id"]: item["name"] for item in lists},
                {item["id"]: item.get("fullName") or item["username"] for item in members},
            )
        return self._board

    def _due_date(self, raw: str | None) -> date | None:
        if not raw:
            return None
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return moment.astimezone(self._config.timezone).date()

    def _task(self, card: dict) -> Task:
        board = self._load_board()
        members = sorted(board.members[mid] for mid in card.get("idMembers", ()) if mid in board.members)
        return Task(
            id=card["shortLink"],
            title=card["name"],
            assignee=", ".join(members) or None,
            due_date=self._due_date(card.get("due")),
            status=board.lists.get(card.get("idList", "")),
        )

    def fetch_tasks(self) -> tuple[Task, ...]:
        cards = self._request(
            "GET", f"/boards/{self._config.board_id}/cards", filter="open", fields=_CARD_FIELDS
        )
        return tuple(self._task(card) for card in cards)

    def fetch_task(self, task_id: str) -> Task:
        card = self._request("GET", f"/cards/{task_id}", fields=_CARD_FIELDS)
        if card.get("closed"):
            raise TrelloError("O cartão foi arquivado no Trello.")
        return self._task(card)

    def _param(self, field: TaskField, value: FieldValue) -> tuple[str, str]:
        board = self._load_board()
        if field is TaskField.TITLE:
            return "name", str(value)
        if field is TaskField.DUE_DATE:
            if not isinstance(value, date):
                raise TrelloError("O prazo precisa ser uma data válida.")
            local = datetime.combine(value, _DUE_TIME, self._config.timezone)
            return "due", local.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        target = str(value).strip().casefold()
        if field is TaskField.STATUS:
            matches = [lid for lid, name in board.lists.items() if name.strip().casefold() == target]
            if len(matches) != 1:
                raise TrelloError(f"Não há uma lista única chamada “{value}” no quadro do Trello.")
            return "idList", matches[0]
        if field is TaskField.ASSIGNEE:
            matches = [mid for mid, name in board.members.items() if name.strip().casefold() == target]
            if len(matches) != 1:
                raise TrelloError(f"Não há um membro único chamado “{value}” no quadro do Trello.")
            return "idMembers", matches[0]
        raise TrelloError("Campo não suportado pelo Trello.")

    def apply(self, expected: Task, field: TaskField, value: FieldValue) -> Task:
        """Grava um campo depois de confirmar que o cartão ainda tem o valor exibido na revisão."""
        current = self.fetch_task(expected.id)
        if getattr(current, field.value) != getattr(expected, field.value):
            raise TrelloError("O cartão foi alterado no Trello desde a revisão. Recarregue o quadro.")
        name, param = self._param(field, value)
        card = self._request("PUT", f"/cards/{expected.id}", **{name: param})
        return self._task(card)
