"""Interpretación de una respuesta libre para un nodo del árbol.

El LLM propone un valor; nada se aplica aquí. La persona confirma y el cliente
agrega la respuesta confirmada a las que envía a `/api/next`.

Una salida inválida del LLM (JSON roto, valor no permitido, estado desconocido)
vale como una aclaración más. Al agotar `max_clarifications`, la respuesta
queda indeterminada.
"""
from __future__ import annotations

from typing import Any, Mapping

from .llm import LLMClient
from .prompting import (
    SYSTEM_JSON,
    format_conversation,
    format_domain,
    format_value_hints,
    load_prompt,
    parse_json_object,
    render_prompt,
)
from .tree.engine import UNKNOWN, TreeEngine

DETERMINED = "determined"
INDETERMINATE = "indeterminate"
NEED_CLARIFICATION = "need_clarification"

NOT_INTERPRETED = "No fue posible interpretar la respuesta"
UNKNOWN_OPTION = "no lo sabe"


def fallback_question(allowed_values: list[str]) -> str:
    """Pregunta de aclaración construida desde el árbol, sin LLM."""
    options = [UNKNOWN_OPTION if v == UNKNOWN else v for v in allowed_values]
    return f"¿Podría responderlo de otra forma? Las opciones son: {', '.join(options)}."


def _prompt_values(engine: TreeEngine, node: dict[str, Any], text: str, clarifications) -> dict[str, str]:
    return {
        "domain": format_domain(engine.domain),
        "label": node["label"] or node["input_field"],
        "question": node["question"] or "",
        "value_hints": format_value_hints(node["allowed_values"], node["value_hints"]),
        "conversation": format_conversation(text, clarifications),
    }


def validate_interpretation(data: dict | None, allowed_values: list[str]) -> dict[str, Any] | None:
    """Normaliza la salida del LLM. `None` si no es válida."""
    if not isinstance(data, dict):
        return None
    status = data.get("status")
    evidence = data.get("evidence")
    evidence = evidence.strip() if isinstance(evidence, str) else ""

    if status == DETERMINED:
        value = data.get("value")
        if not isinstance(value, str) or value not in allowed_values:
            return None
        if value == UNKNOWN:
            status = INDETERMINATE
        return {"status": status, "value": value, "evidence": evidence}
    if status == INDETERMINATE:
        if UNKNOWN not in allowed_values:
            return None
        return {"status": INDETERMINATE, "value": UNKNOWN, "evidence": evidence}
    if status == NEED_CLARIFICATION:
        question = data.get("question")
        if not isinstance(question, str) or not question.strip():
            return None
        return {"status": NEED_CLARIFICATION, "question": question.strip()}
    return None


def _ask_clarification(llm: LLMClient, values: dict[str, str], allowed_values: list[str]) -> str:
    """Pregunta de aclaración del LLM; si sale inválida, la del árbol."""
    raw = llm.ask(render_prompt(load_prompt("clarify"), values), system=SYSTEM_JSON)
    data = parse_json_object(raw)
    question = data.get("question") if data else None
    if isinstance(question, str) and question.strip():
        return question.strip()
    return fallback_question(allowed_values)


def interpret(
    llm: LLMClient,
    engine: TreeEngine,
    node_id: str,
    text: str,
    clarifications: list[Mapping[str, str]] | None = None,
    max_clarifications: int = 2,
) -> dict[str, Any]:
    """Propone un valor para el nodo. Puede lanzar `LLMUnavailableError` y `KeyError`."""
    clarifications = list(clarifications or [])
    node = engine.node_info(node_id)
    allowed = node["allowed_values"]
    values = _prompt_values(engine, node, text, clarifications)

    raw = llm.ask(render_prompt(load_prompt("interpret"), values), system=SYSTEM_JSON)
    result = validate_interpretation(parse_json_object(raw), allowed)

    if result is not None and result["status"] != NEED_CLARIFICATION:
        if not result["evidence"]:
            result["evidence"] = _person_said(text, clarifications)
        return _with_node(result, node)

    if len(clarifications) >= max_clarifications:
        return _with_node(
            {
                "status": INDETERMINATE,
                "value": UNKNOWN if UNKNOWN in allowed else None,
                "evidence": NOT_INTERPRETED,
            },
            node,
        )

    if result is not None:  # el LLM pidió una aclaración válida
        return _with_node(result, node)
    question = _ask_clarification(llm, values, allowed)
    return _with_node({"status": NEED_CLARIFICATION, "question": question}, node)


def _person_said(text: str, clarifications: list[Mapping[str, str]]) -> str:
    parts = [text.strip()] + [(c.get("answer") or "").strip() for c in clarifications]
    return " / ".join(p for p in parts if p)


def _with_node(result: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    result["node"] = node["node"]
    result["input_field"] = node["input_field"]
    if result.get("value") is not None:
        result["value_hint"] = node["value_hints"].get(result["value"])
    return result
