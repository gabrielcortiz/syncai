"""Leitura e validação das fontes de texto aceitas pelo SyncAI."""

from pathlib import Path

MAX_DOCUMENT_BYTES = 1_000_000


class DocumentValidationError(ValueError):
    """Documento que não atende aos requisitos de entrada."""


def _validate_size(size: int) -> None:
    if size > MAX_DOCUMENT_BYTES:
        raise DocumentValidationError("O documento excede o limite de 1 MB.")


def validate_text(text: str) -> str:
    """Valida texto manual ou decodificado, preservando a formatação."""
    _validate_size(len(text.encode("utf-8")))
    if any(ord(char) < 32 and char not in "\t\n\r" for char in text):
        raise DocumentValidationError("O documento contém caracteres de controle inválidos.")
    if not text.strip():
        raise DocumentValidationError("O documento precisa conter algum texto.")
    return text


def read_txt(filename: str, content: bytes) -> str:
    """Valida a extensão e lê texto UTF-8 com ou sem BOM."""
    if Path(filename).suffix.lower() != ".txt":
        raise DocumentValidationError("Envie um arquivo com extensão .txt.")
    _validate_size(len(content))
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentValidationError("Salve o arquivo em UTF-8 e tente novamente.") from error
    return validate_text(text)
