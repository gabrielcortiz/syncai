from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_manual_text_is_displayed_as_plain_text() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    document = "<script>alert(1)</script>\nRevisar matrícula."
    app.radio(key="document_source").set_value("Inserir texto").run()
    app.text_area[0].set_value(document)
    app.button(key="validate-document").click().run()

    assert not app.exception
    assert app.success[0].value == "Documento válido."
    assert app.text[0].value == document


def test_upload_requires_a_file() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.button(key="validate-document").click().run()

    assert not app.exception
    assert app.error[0].value == "Selecione um arquivo TXT."


def test_gemini_analysis_requires_explicit_action(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from models.tasks import Evidence, Review, Suggestion, TaskField, ValidationResult
    from workflows import analysis

    document = "PORTAL-12 ficará Em andamento."
    proposal = Suggestion("PORTAL-12", TaskField.STATUS, "Em andamento", Evidence(document))
    result = ValidationResult(proposal, ("Confirmar o status.",), "A ata menciona a transição.")
    analyze = Mock(return_value=analysis.AnalysisReport((Review(result),), limit_reached=True))
    monkeypatch.setattr(analysis, "analyze_document", analyze)
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.radio(key="document_source").set_value("Inserir texto").run()
    app.text_area[0].set_value(document)
    app.button(key="validate-document").click().run()
    analyze.assert_not_called()

    app.button(key="analyze-document").click().run()

    assert not app.exception
    analyze.assert_called_once()
    assert analyze.call_args.args[0] == document
    assert app.sidebar.radio(key="section").value == "Revisão de sugestões"
    assert "Revisão de sugestões" in [item.value for item in app.title]
    assert any("Confirmar o status." in item.value for item in app.warning)
    expanders = app.get("expander")
    assert len(expanders) == 1
    assert not expanders[0].proto.expanded
    assert document in [item.value for item in app.text]
    assert "O limite de 10 sugestões foi atingido. A análise pode estar incompleta." == app.warning[0].value


def test_review_and_local_execution_persist_across_reruns(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from models.tasks import ApprovalStatus, Evidence, Suggestion, Task, TaskField, ValidationResult
    from workflows import analysis
    from workflows.orchestrator import prepare_reviews

    document = "PORTAL-12 ficará Em andamento. Ana vai revisar. Revisar o título."
    proposals = (
        Suggestion("PORTAL-12", TaskField.STATUS, "Em andamento", Evidence("ficará Em andamento")),
        Suggestion("PORTAL-12", TaskField.TITLE, "Revisão", Evidence("Revisar o título")),
        Suggestion("PORTAL-12", TaskField.ASSIGNEE, "Ana", Evidence("Ana vai revisar")),
    )
    analyst = Mock()
    analyst.analyze.return_value = proposals
    validator = Mock(spec=["validate"])
    validator.validate.side_effect = lambda text, tasks, suggestion: ValidationResult(
        suggestion, ("Confira a transição.",) if suggestion is proposals[0] else ()
    )

    def analyze(text: str, tasks: tuple[Task, ...]) -> analysis.AnalysisReport:
        return analysis.AnalysisReport(prepare_reviews(text, tasks, analyst, validator))

    analyze_mock = Mock(side_effect=analyze)
    monkeypatch.setattr(analysis, "analyze_document", analyze_mock)
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.radio(key="document_source").set_value("Inserir texto").run()
    app.text_area[0].set_value(document)
    app.button(key="analyze-document").click().run()

    def submit(index: int, label: str) -> None:
        app.button(key=f"FormSubmitter:review-1-{index}-{label}").click().run()
        assert not app.exception

    assert not app.text_input
    assert {item.label: item.value for item in app.metric} == {
        "Total": "3", "Pendentes": "3", "Aprovadas": "0", "Rejeitadas": "0", "Executadas": "0"
    }
    submit(0, "Editar")
    app.text_input(key="review-1-0-value").set_value("Em revisão")
    submit(0, "Aprovar")
    assert "Salve a edição" in app.error[0].value

    submit(0, "Salvar edição")
    assert app.session_state["review_batch"].reviews[0].status is ApprovalStatus.PENDING
    assert "Valor proposto · edição manual" in [item.value for item in app.caption]
    assert ":blue[**Em revisão**]" in [item.value for item in app.markdown]
    assert "Valor sugerido originalmente: Em andamento" in [item.value for item in app.text]
    assert not app.text_input
    submit(0, "Aprovar")
    assert "examinou os alertas" in app.error[0].value
    app.checkbox(key="review-1-0-alerts").set_value(True)
    submit(0, "Aprovar")
    submit(1, "Rejeitar")

    app.selectbox(key="filter-1").set_value("Aprovada").run()
    assert "Valor proposto · edição manual" in [item.value for item in app.caption]
    assert len([item for item in app.get("expander") if item.label == "Evidência e justificativa"]) == 1
    assert {item.label: item.value for item in app.metric} == {
        "Total": "3", "Pendentes": "1", "Aprovadas": "1", "Rejeitadas": "1", "Executadas": "0"
    }
    assert "PORTAL-12 · Status · A fazer → Em revisão" in [item.value for item in app.text]
    app.button(key="apply-1").click().run()

    assert not app.exception
    completed = app.session_state["review_batch"]
    assert [review.status for review in completed.reviews] == [
        ApprovalStatus.EXECUTED, ApprovalStatus.REJECTED, ApprovalStatus.PENDING
    ]
    assert len(completed.execution_results) == 1
    assert app.session_state["local_tasks"][0].status == "Em revisão"
    assert app.button(key="apply-1").disabled
    assert "**Aplicadas: 1 · Rejeitadas: 1 · Pendentes: 1 · Falhas: 0**" in [
        item.value for item in app.markdown
    ]
    assert {item.label: item.value for item in app.metric}["Executadas"] == "1"
    assert "Nenhuma sugestão neste estado." in [item.value for item in app.info]

    app.sidebar.radio(key="section").set_value("Catálogo de tarefas").run()
    assert len(app.dataframe) == 1
    updated_task = app.dataframe[0].value.iloc[0]
    assert updated_task["Identificador"] == "PORTAL-12"
    assert updated_task["Status"] == "Em revisão"
    app.sidebar.radio(key="section").set_value("Revisão de sugestões").run()
    assert {item.label: item.value for item in app.metric}["Executadas"] == "1"
    assert app.selectbox(key="filter-1").value == "Aprovada"
    analyze_mock.assert_called_once()

    app.sidebar.radio(key="section").set_value("Análise de documentos").run()
    assert app.text_area(key="document_text").value == document
    assert document in [item.value for item in app.text]
    app.button(key="analyze-document").click().run()

    assert not app.exception
    assert app.session_state["review_version"] == 2
    assert app.session_state["review_batch"].execution_results == ()
    assert all(
        review.status is ApprovalStatus.PENDING for review in app.session_state["review_batch"].reviews
    )
    assert app.button(key="apply-2").disabled
    assert analyze_mock.call_count == 2
    assert analyze_mock.call_args.args[1][0].status == "Em revisão"

    from services.history import HistoryStore

    rows = HistoryStore().records()
    assert len(rows) == 6  # duas análises, três sugestões cada, apesar de dezenas de reruns
    first = {row["position"]: row for row in rows if row["analysis_id"] == 1}
    assert (first[0]["state"], first[0]["proposed_value"], first[0]["manual_value"]) == (
        "executed", "Em andamento", "Em revisão"
    )
    assert (first[0]["previous_value"], first[0]["source"]) == ("A fazer", "simulado")
    assert first[0]["executed_at"] and first[0]["alerts"] == "Confira a transição."
    assert [first[1]["state"], first[2]["state"]] == ["rejected", "pending"]
    assert all(document not in str(row) for row in rows)

    app.sidebar.radio(key="section").set_value("Histórico").run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 6
    app.selectbox(key="history_state").set_value("Executada").run()
    executed = app.dataframe[0].value.iloc[0]
    assert (executed["Estado"], executed["Origem"], executed["Valor manual"]) == (
        "Executada", "Catálogo simulado", "Em revisão"
    )


def test_catalog_comes_from_trello_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    from models.tasks import Task
    from services.trello import TrelloService

    for name, value in (("TRELLO_API_KEY", "k"), ("TRELLO_API_TOKEN", "t"), ("TRELLO_BOARD_ID", "b")):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(TrelloService, "fetch_tasks", lambda self: (Task("abc123", "Cartão real"),))
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.sidebar.radio(key="section").set_value("Catálogo de tarefas").run()

    assert not app.exception
    assert app.button(key="reload-trello")
    assert app.dataframe[0].value["Identificador"].tolist() == ["abc123"]


def test_trello_load_failure_is_not_retried_until_manual_reload(monkeypatch: pytest.MonkeyPatch) -> None:
    from models.tasks import Task
    from services.trello import TrelloError, TrelloService

    for name, value in (("TRELLO_API_KEY", "k"), ("TRELLO_API_TOKEN", "t"), ("TRELLO_BOARD_ID", "b")):
        monkeypatch.setenv(name, value)
    calls = []

    def fetch(self):
        calls.append(1)
        if len(calls) == 1:
            raise TrelloError("Falha de conexão com o Trello.")
        return (Task("abc123", "Cartão real"),)

    monkeypatch.setattr(TrelloService, "fetch_tasks", fetch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.sidebar.radio(key="section").set_value("Catálogo de tarefas").run()

    assert not app.exception
    assert len(calls) == 1
    assert any("Falha de conexão" in error.value for error in app.sidebar.error)

    app.button(key="reload-trello").click().run()
    assert len(calls) == 2
    assert not app.sidebar.error
    assert app.dataframe[0].value["Identificador"].tolist() == ["abc123"]
