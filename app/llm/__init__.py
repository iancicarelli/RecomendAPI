"""Capa LLM intercambiable (OpenRouter o Gemini)."""
from .base import LLMClient, LLMUnavailableError
from .factory import create_llm

__all__ = ["LLMClient", "LLMUnavailableError", "create_llm"]
