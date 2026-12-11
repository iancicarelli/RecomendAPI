"""Plantillas de prompts genéricas.

Los archivos de `prompts/` no contienen texto del dominio: el dominio, las
preguntas, los valores y sus significados salen del PMML y se insertan aquí.
Los marcadores tienen la forma `{{nombre}}`.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
UNKNOWN = "indeterminate"

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


class PromptError(ValueError):
    """Falta un valor para un marcador de la plantilla."""


def placeholders(template: str) -> set[str]:
    return set(_PLACEHOLDER.findall(template))


def render_prompt(template: str, values: Mapping[str, Any]) -> str:
    """Reemplaza todos los marcadores en una sola pasada.

    Un valor que contiene `{{otro}}` no se vuelve a expandir: así un texto de la
    persona no puede inyectar marcadores. Un marcador sin valor lanza `PromptError`.
    """
    missing = sorted(placeholders(template) - set(values))
    if missing:
        raise PromptError(f"Faltan valores para los marcadores: {', '.join(missing)}")
    return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), template)


def load_prompt(name: str, directory: Path = PROMPTS_DIR) -> str:
    return (directory / f"{name}.prompt").read_text(encoding="utf-8")


def format_domain(domain: str | None) -> str:
    """Texto del dominio, tal como viene del PMML."""
    return (domain or "").strip() or "(el árbol no describe su dominio)"


def format_value_hints(allowed_values: list[str], value_hints: Mapping[str, str]) -> str:
    """Una línea por valor permitido, con su significado si el PMML lo declara."""
    lines = []
    for value in allowed_values:
        hint = (value_hints.get(value) or "").strip()
        if not hint and value == UNKNOWN:
            hint = "la respuesta no permite determinar ninguno de los otros valores"
        lines.append(f"- {value}: {hint}" if hint else f"- {value}")
    return "\n".join(lines)


SYSTEM_JSON = "Respondes exclusivamente con un objeto JSON válido, sin texto antes ni después."
SYSTEM_TEXT = "Respondes en español, solo con el texto pedido."

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(text: str | None) -> dict | None:
    """Objeto JSON de una respuesta del LLM, o `None` si no hay uno válido.

    Tolera bloques ```json y texto alrededor del objeto.
    """
    if not text:
        return None
    cleaned = _FENCE.sub("", text.strip())
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if 0 <= start < end:
        candidates.append(cleaned[start:end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def format_conversation(text: str, clarifications: list[Mapping[str, str]]) -> str:
    """Respuesta inicial y aclaraciones, en el orden en que ocurrieron."""
    lines = [f"Respuesta de la persona: «{text.strip()}»"]
    for turn in clarifications:
        lines.append(f"Pregunta de aclaración: «{(turn.get('question') or '').strip()}»")
        lines.append(f"Respuesta de la persona: «{(turn.get('answer') or '').strip()}»")
    return "\n".join(lines)
