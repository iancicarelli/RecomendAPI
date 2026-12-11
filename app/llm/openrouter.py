"""Cliente OpenRouter (API compatible con chat completions)."""
from __future__ import annotations

import time
from typing import Callable, Sequence

import requests

from .base import LLMClient, LLMUnavailableError
from .retry import DEFAULT_DELAYS, TransientLLMError, call_with_retry, is_transient_status

API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterClient(LLMClient):
    provider = "openrouter"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        delays: Sequence[float] = DEFAULT_DELAYS,
        sleep: Callable[[float], None] = time.sleep,
        session: requests.Session | None = None,
    ):
        super().__init__(model)
        self._api_key = api_key
        self.timeout = timeout
        self.delays = delays
        self.sleep = sleep
        self.session = session or requests.Session()

    def ask(self, prompt: str, system: str = "") -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": self.model, "messages": messages, "temperature": 0}
        return call_with_retry(lambda: self._post(payload), self.delays, self.sleep)

    def _post(self, payload: dict) -> str:
        try:
            response = self.session.post(
                API_URL,
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}", "X-Title": "RecomendAPI"},
                timeout=self.timeout,
            )
        except (requests.Timeout, requests.ConnectionError) as exc:
            raise TransientLLMError(type(exc).__name__) from exc

        if is_transient_status(response.status_code):
            raise TransientLLMError(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            raise LLMUnavailableError(f"OpenRouter respondió HTTP {response.status_code}")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMUnavailableError("OpenRouter devolvió una respuesta mal formada") from None
        if not isinstance(content, str) or not content.strip():
            raise LLMUnavailableError("OpenRouter devolvió una respuesta vacía")
        return content.strip()
