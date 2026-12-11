"""Recomendación a partir de la decisión del árbol.

El árbol ya decidió. El LLM solo redacta. Su texto pasa por la comprobación
de fidelidad: si no hay LLM, si falla o si el texto no es fiel, la
recomendación se arma directamente con el texto del árbol.
"""
from __future__ import annotations

from typing import Any

from .fidelity import check_fidelity
from .llm import LLMClient, LLMUnavailableError
from .prompting import SYSTEM_TEXT, format_domain, load_prompt, render_prompt
from .tree.engine import COMPLETED, UNKNOWN, TreeEngine

SOURCE_LLM = "llm"
SOURCE_TREE = "arbol"

TREE_NOTICE = (
    "(recomendación generada sin el asistente de lenguaje: "
    "proviene directamente del árbol de decisión)"
)

_STATUS_REASONS = {
    "undetermined": "la respuesta quedó indeterminada y el árbol no tiene una rama para ese caso",
    "invalid_value": "una respuesta no es un valor permitido",
    "no_matching_branch": "ninguna rama del árbol acepta una de las respuestas",
    "needs_answer": "faltan respuestas",
}


def _answer_text(engine: TreeEngine, step: dict[str, Any]) -> str:
    node = engine.nodes.get(step["node"])
    hint = node.value_hints.get(step["answer"]) if node else None
    if not hint and step["answer"] == UNKNOWN:
        hint = "no se pudo determinar"
    return f"{step['answer']} ({hint})" if hint else step["answer"]


def _label(engine: TreeEngine, step: dict[str, Any]) -> str:
    node = engine.nodes.get(step["node"])
    return (node.label if node else None) or step["input_field"]


def describe_path(engine: TreeEngine, result: dict[str, Any]) -> str:
    """Texto del camino recorrido: cada respuesta con su significado y su evidencia."""
    lines = []
    for step in result.get("path", []):
        line = f"- {_label(engine, step)}: {_answer_text(engine, step)}"
        if step.get("evidence"):
            line += f". La persona dijo: «{step['evidence']}»"
        lines.append(line)
    if result["status"] == COMPLETED:
        lines.append(f"Resultado: {result['decision']}")
    else:
        lines.append(f"Sin decisión: {_STATUS_REASONS.get(result['status'], result['status'])}")
    return "\n".join(lines) if lines else "(sin respuestas)"


def tree_recommendation(engine: TreeEngine, result: dict[str, Any]) -> str:
    """Recomendación determinista, sin LLM."""
    if result["status"] == COMPLETED:
        body = f"Resultado: {result['decision']}.\n{result.get('description') or ''}".rstrip()
    else:
        reason = _STATUS_REASONS.get(result["status"], result["status"])
        body = f"No fue posible llegar a una recomendación: {reason}."
    answers = [f"- {_label(engine, s)}: {_answer_text(engine, s)}" for s in result.get("path", [])]
    text = f"{TREE_NOTICE}\n\n{body}"
    if answers:
        text += "\n\nSe llegó a este resultado por sus respuestas:\n" + "\n".join(answers)
    return text


def recommend(
    llm: LLMClient | None, engine: TreeEngine, result: dict[str, Any]
) -> tuple[str, str, dict | None]:
    """Devuelve `(texto, fuente, fidelidad)`. La fuente es "llm" o "arbol".

    `fidelidad` es el resultado de `check_fidelity`, o `None` si no se llamó al LLM
    o no respondió.
    """
    if llm is None or result["status"] != COMPLETED:
        return tree_recommendation(engine, result), SOURCE_TREE, None
    values = {
        "domain": format_domain(engine.domain),
        "path": describe_path(engine, result),
        "decision": result["decision"],
        "description": result.get("description") or "",
    }
    prompt = render_prompt(load_prompt("recommend"), values)
    try:
        text = llm.ask(prompt, system=SYSTEM_TEXT).strip()
    except LLMUnavailableError:
        return tree_recommendation(engine, result), SOURCE_TREE, None
    if not text:
        return tree_recommendation(engine, result), SOURCE_TREE, None
    # Los hechos son todos los datos que el prompt le entregó al LLM, incluido el
    # dominio. La redacción debe nombrar la decisión del árbol y ninguna otra.
    fidelity = check_fidelity(
        text,
        facts="\n".join(str(v) for v in values.values()),
        allowed_decisions={result["decision"]},
        all_decisions=engine.get_target_values(),
        required_decisions={result["decision"]},
    )
    if not fidelity["ok"]:
        return tree_recommendation(engine, result), SOURCE_TREE, fidelity
    return text, SOURCE_LLM, fidelity
