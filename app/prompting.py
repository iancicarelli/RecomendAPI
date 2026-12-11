"""Plantillas de prompts genéricas.

Los archivos de `prompts/` no contienen texto del dominio: el dominio, las
preguntas, los valores y sus significados salen del PMML y se insertan aquí.
Los marcadores tienen la forma `{{nombre}}`.
"""
from __future__ import annotations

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
