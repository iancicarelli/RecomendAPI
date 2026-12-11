"""Cliente Gemini (paquete google-genai)."""
from __future__ import annotations

import time
from typing import Any, Callable, Sequence

from .base import LLMClient, LLMUnavailableError
from .retry import DEFAULT_DELAYS, TransientLLMError, call_with_retry, is_transient_status


class GeminiClient(LLMClient):
    provider = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        delays: Sequence[float] = DEFAULT_DELAYS,
        sleep: Callable[[float], None] = time.sleep,
        client: Any = None,
    ):
        super().__init__(model)
        self.delays = delays
        self.sleep = sleep
        from google.genai import types  # import perezoso: solo si se usa Gemini

        self._types = types
        if client is None:
            from google import genai

            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=int(timeout * 1000)),
            )
        self._client = client

    def ask(self, prompt: str, system: str = "") -> str:
        config = self._types.GenerateContentConfig(
            temperature=0,
            system_instruction=system or None,
        )
        return call_with_retry(lambda: self._generate(prompt, config), self.delays, self.sleep)

    def _generate(self, prompt: str, config: Any) -> str:
        from google.genai import errors

        try:
            response = self._client.models.generate_content(
                model=self.model, contents=prompt, config=config
            )
        except errors.APIError as exc:
            code = getattr(exc, "code", None) or 0
            if is_transient_status(code):
                raise TransientLLMError(f"HTTP {code}") from exc
            raise LLMUnavailableError(f"Gemini respondió HTTP {code}") from None
        except Exception as exc:
            if _is_network_error(exc):
                raise TransientLLMError(type(exc).__name__) from exc
            raise LLMUnavailableError(f"Gemini falló: {type(exc).__name__}") from exc
        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("Gemini devolvió una respuesta vacía o mal formada")
        return text.strip()


def _is_network_error(exc: Exception) -> bool:
    """Timeout o error de conexión, venga de httpx, de requests o de la biblioteca estándar."""
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    for module in ("httpx", "httpx2", "requests"):
        try:
            lib = __import__(module)
        except ImportError:
            continue
        kinds = tuple(
            getattr(lib, name)
            for name in ("TimeoutException", "TransportError", "Timeout", "ConnectionError")
            if isinstance(getattr(lib, name, None), type)
        )
        if kinds and isinstance(exc, kinds):
            return True
    return False
