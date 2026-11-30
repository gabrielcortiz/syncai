from pathlib import Path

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
