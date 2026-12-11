"""LLM falso para las pruebas: respuestas fijas en orden, sin red."""
from __future__ import annotations

import json

from app.llm import LLMClient


class FakeLLM(LLMClient):
    provider = "falso"

    def __init__(self, *responses, model="modelo-falso"):
        super().__init__(model)
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.systems: list[str] = []

    def ask(self, prompt: str, system: str = "") -> str:
        self.prompts.append(prompt)
        self.systems.append(system)
        if not self.responses:
            raise AssertionError("El LLM falso no tiene más respuestas")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, (dict, list)):
            return json.dumps(response, ensure_ascii=False)
        return response
