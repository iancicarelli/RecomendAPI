"""Creación del cliente LLM según `LLM_PROVIDER`."""
from __future__ import annotations

from ..config import Settings, load_settings
from .base import LLMClient


def create_llm(settings: Settings | None = None, provider: str | None = None) -> LLMClient | None:
    """Cliente del proveedor configurado, o `None` si no hay clave."""
    settings = settings or load_settings()
    provider = (provider or settings.llm_provider).lower()
    if provider == "openrouter":
        if not settings.openrouter_api_key:
            return None
        from .openrouter import OpenRouterClient

        return OpenRouterClient(settings.openrouter_api_key, settings.openrouter_model)
    if provider == "gemini":
        if not settings.gemini_api_key:
            return None
        from .gemini import GeminiClient

        return GeminiClient(settings.gemini_api_key, settings.gemini_model)
    raise ValueError(f"Proveedor LLM desconocido: {provider!r}")
