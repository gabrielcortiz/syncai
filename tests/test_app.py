from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_manual_text_is_displayed_as_plain_text() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    document = "<script>alert(1)</script>\nRevisar matrícula."
    app.radio[0].set_value("Inserir texto").run()
    app.text_area[0].set_value(document)
    app.button[0].click().run()

    assert not app.exception
    assert app.success[0].value == "Documento válido."
    assert app.text[0].value == document


def test_upload_requires_a_file() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=30).run()
    app.button[0].click().run()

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
    app.radio[0].set_value("Inserir texto").run()
    app.text_area[0].set_value(document)
    app.button[0].click().run()
    analyze.assert_not_called()

    app.button[1].click().run()

    assert not app.exception
    analyze.assert_called_once()
    assert analyze.call_args.args[0] == document
    assert "Sugestões pendentes de revisão" in [item.value for item in app.subheader]
    assert "Alerta — Confirmar o status." in [item.value for item in app.text]
    assert "O limite de 10 sugestões foi atingido. A análise pode estar incompleta." == app.warning[0].value
