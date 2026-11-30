import pytest

from services.documents import (
    MAX_DOCUMENT_BYTES,
    DocumentValidationError,
    read_txt,
    validate_text,
)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_read_txt_preserves_accentuation_and_line_breaks(encoding: str) -> None:
    text = "  Matrícula\r\nPrazo acordado.\n"
    assert read_txt("ata.TXT", text.encode(encoding)) == text


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("ata.pdf", b"texto", "extensão"),
        ("ata.txt", b"\xff", "UTF-8"),
        ("ata.txt", b"\xef\xbb\xbf", "algum texto"),
        ("ata.txt", b"texto\x00", "caracteres de controle"),
        ("ata.txt", b"a" * (MAX_DOCUMENT_BYTES + 1), "1 MB"),
    ],
)
def test_read_txt_rejects_invalid_files(filename: str, content: bytes, message: str) -> None:
    with pytest.raises(DocumentValidationError, match=message):
        read_txt(filename, content)


def test_manual_text_requires_content() -> None:
    with pytest.raises(DocumentValidationError, match="algum texto"):
        validate_text("  \t\n")


def test_limit_is_measured_in_utf8_bytes() -> None:
    text = "á" * (MAX_DOCUMENT_BYTES // 2)
    assert validate_text(text) == text
    with pytest.raises(DocumentValidationError, match="1 MB"):
        validate_text(text + "a")
