import pytest


@pytest.fixture(autouse=True)
def _no_trello_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Impede que um .env local com credenciais reais faça os testes acessarem o Trello."""
    for name in ("TRELLO_API_KEY", "TRELLO_API_TOKEN", "TRELLO_BOARD_ID", "TRELLO_TIMEZONE"):
        monkeypatch.setenv(name, "")


@pytest.fixture(autouse=True)
def _temporary_history(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Cada teste usa um banco SQLite temporário, nunca o histórico local."""
    monkeypatch.setenv("SYNCAI_DB_PATH", str(tmp_path / "historico.db"))
