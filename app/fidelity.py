"""Comprobación de fidelidad de una narración del LLM.

Una narración es fiel si solo menciona decisiones que el árbol entregó y
números que aparecen en los hechos. Los hechos son **todo** el texto que el
prompt le entregó al LLM, incluido el dominio: si el dominio dice un número,
la narración puede citarlo.
"""
from __future__ import annotations

import re
from typing import Iterable

_NUMBER = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?")
# Inicio de oración: la palabra que sigue no cuenta como código de decisión
# (por ejemplo, la preposición "A" al empezar una frase).
_SENTENCE_START = re.compile(r"(?:^|[.!?¿¡:\n]\s*)$")


def _normalize_number(raw: str) -> str:
    value = raw.replace(",", ".")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {_normalize_number(n) for n in _NUMBER.findall(text)}


def _decision_pattern(decision: str) -> re.Pattern:
    # El código no puede ir pegado a letras, dígitos, "+" ni "_" (B no coincide con B+).
    return re.compile(rf"(?<![\w+]){re.escape(decision)}(?![\w+])")


def decisions_in(text: str, decisions: Iterable[str]) -> set[str]:
    """Códigos de decisión mencionados en el texto (sensible a mayúsculas)."""
    found = set()
    for decision in decisions:
        if not decision:
            continue
        variants = {decision, decision.replace("_", " ")}
        for variant in variants:
            for match in _decision_pattern(variant).finditer(text):
                short_word = len(variant) == 1 and variant.isalpha()
                if short_word and _SENTENCE_START.search(text[: match.start()]):
                    after = text[match.end(): match.end() + 2]
                    if after[:1] == " " and after[1:2].islower():
                        continue
                found.add(decision)
    return found


def check_fidelity(
    narration: str,
    facts: str,
    allowed_decisions: Iterable[str],
    all_decisions: Iterable[str],
    required_decisions: Iterable[str] = (),
) -> dict:
    """Devuelve `{"ok": bool, "problems": [...]}`.

    - `facts`: todo el texto que recibió el LLM.
    - `allowed_decisions`: las decisiones que el árbol entregó en este caso.
    - `all_decisions`: todos los valores del campo objetivo.
    - `required_decisions`: decisiones que la narración debe mencionar.
    """
    problems = []
    allowed = set(allowed_decisions)
    foreign = decisions_in(narration, set(all_decisions) - allowed)
    if foreign:
        problems.append(f"menciona decisiones que el árbol no entregó: {', '.join(sorted(foreign))}")
    missing = set(required_decisions) - decisions_in(narration, set(required_decisions))
    if missing:
        problems.append(f"no menciona la decisión: {', '.join(sorted(missing))}")
    extra = numbers_in(narration) - numbers_in(facts)
    if extra:
        problems.append(f"menciona números que no vienen del árbol: {', '.join(sorted(extra))}")
    if not narration.strip():
        problems.append("la narración está vacía")
    return {"ok": not problems, "problems": problems}
