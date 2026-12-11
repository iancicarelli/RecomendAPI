"""Interfaz común de los clientes LLM."""
from __future__ import annotations

from abc import ABC, abstractmethod


class LLMUnavailableError(RuntimeError):
    """El servicio de lenguaje no respondió de forma utilizable."""


class LLMClient(ABC):
    """Un cliente LLM recibe un prompt y devuelve texto, con temperatura 0."""

    provider: str = ""

    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    def ask(self, prompt: str, system: str = "") -> str:
        """Devuelve la respuesta en texto o lanza `LLMUnavailableError`."""
