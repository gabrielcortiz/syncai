"""Cliente Gemini com chamadas limitadas e mensagens de erro seguras."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

DEFAULT_MODEL = "gemini-3.5-flash-lite"
MAX_ANALYSIS_BYTES = 24_000


class GeminiError(Exception):
    """Falha de configuração, comunicação ou resposta do Gemini."""


def _api_message(code: int | None) -> str:
    if code in (401, 403):
        return "O Gemini recusou o acesso. Verifique a chave e as permissões."
    if code == 429:
        return "Limite de uso do Gemini atingido. Tente novamente mais tarde."
    if code == 404:
        return "Modelo Gemini indisponível para esta configuração. Verifique GEMINI_MODEL."
    if code in (408, 500, 502, 503, 504):
        return "O Gemini está temporariamente indisponível. Tente novamente mais tarde."
    return "O Gemini recusou a solicitação. Verifique a configuração do modelo."


class GeminiService:
    def __init__(self, client: genai.Client, model: str) -> None:
        self._client = client
        self._model = model

    @classmethod
    def from_env(cls) -> "GeminiService":
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise GeminiError("Configure GEMINI_API_KEY no arquivo .env para usar a análise.")
        model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
        return cls(
            genai.Client(
                api_key=api_key,
                vertexai=False,
                http_options=types.HttpOptions(
                    timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            ),
            model,
        )

    def close(self) -> None:
        self._client.close()

    def _generate(
        self, data: dict[str, object], config: types.GenerateContentConfig
    ) -> types.GenerateContentResponse:
        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=json.dumps(data, ensure_ascii=False),
                config=config,
            )
        except errors.APIError as error:
            invalid_key = error.code == 400 and "api key" in str(error.message).casefold()
            if invalid_key or error.status in {"API_KEY_INVALID", "UNAUTHENTICATED"}:
                raise GeminiError(_api_message(401)) from None
            raise GeminiError(_api_message(error.code)) from None
        except (httpx2.RequestError, TimeoutError):
            raise GeminiError("Falha de conexão com o Gemini. Tente novamente mais tarde.") from None

        if not response.candidates or response.candidates[0].finish_reason != types.FinishReason.STOP:
            raise GeminiError("O Gemini não retornou uma resposta completa.")
        return response

    def with_lookup(
        self,
        instructions: str,
        data: dict[str, object],
        lookup: Callable[[str], list[dict[str, object]]],
        schema: type[T],
        *,
        max_output_tokens: int = 3072,
    ) -> T:
        """Executa uma consulta escolhida pelo modelo e solicita a resposta estruturada."""
        tool = types.FunctionDeclaration(
            name="consultar_tarefas",
            description="Consulta tarefas locais, somente leitura.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={"consulta": types.Schema(type=types.Type.STRING)},
                required=["consulta"],
            ),
        )
        request = self._generate(
            data,
            types.GenerateContentConfig(
                system_instruction=instructions + " Use a ferramenta uma única vez.",
                tools=[types.Tool(function_declarations=[tool])],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                tool_config=types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode="ANY")
                ),
                max_output_tokens=1024,
            ),
        )
        calls = request.function_calls or []
        if len(calls) != 1 or calls[0].name != tool.name:
            raise GeminiError("O Gemini retornou uma solicitação de consulta inválida.")
        args = calls[0].args or {}
        query = args.get("consulta")
        if set(args) != {"consulta"} or not isinstance(query, str) or len(query) > 200:
            raise GeminiError("O Gemini retornou parâmetros de consulta inválidos.")

        return self.structured(
            instructions, {**data, "tarefas_consultadas": lookup(query)}, schema,
            max_output_tokens=max_output_tokens,
        )

    def structured(
        self,
        instructions: str,
        data: dict[str, object],
        schema: type[T],
        *,
        max_output_tokens: int,
    ) -> T:
        response = self._generate(
            data,
            types.GenerateContentConfig(
                system_instruction=instructions,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
                max_output_tokens=max_output_tokens,
            ),
        )
        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError:
            raise GeminiError("O Gemini retornou dados fora do formato esperado.") from None
