"""Explicabilidad contrafactual sobre el mismo árbol.

- `sensitivity`: sin LLM. Recorre el árbol cambiando una respuesta a la vez.
- `extract_whatif`: el LLM **propone** cambios a partir de una pregunta
  hipotética; la persona los confirma.
- `what_if`: el **árbol** decide con los cambios; el LLM narra y la
  narración pasa por la comprobación de fidelidad (o se usa la plantilla).
"""
from __future__ import annotations

from typing import Any, Mapping

from .fidelity import check_fidelity
from .llm import LLMClient, LLMUnavailableError
from .prompting import (
    SYSTEM_JSON,
    SYSTEM_TEXT,
    format_domain,
    format_value_hints,
    load_prompt,
    parse_json_object,
    render_prompt,
)
from .recommender import describe_path
from .tree.engine import COMPLETED, NEEDS_ANSWER, UNKNOWN, TreeEngine

PROPOSED = "proposed"
UNCLEAR = "unclear"
OUT_OF_SCOPE = "out_of_scope"
SAME_AS_CURRENT = "same_as_current"

SOURCE_LLM = "llm"
SOURCE_TEMPLATE = "plantilla"


def display_value(value: str | None) -> str:
    return "no lo sabe" if value == UNKNOWN else (value or "sin respuesta")


def _label(engine: TreeEngine, field: str) -> str:
    info = engine.get_fields_info().get(field)
    return (info or {}).get("label") or field


# -------------------------------------------------------------- sensibilidad
def sensitivity(
    engine: TreeEngine, answers: Mapping[str, str], evidence: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """Para cada respuesta del camino, qué daría el árbol con cada otro valor permitido."""
    result = engine.traverse(answers, evidence)
    rows = []
    for step in result["path"]:
        node = engine.nodes[step["node"]]
        alternatives = []
        for value in node.allowed_values:
            if value == step["answer"]:
                continue
            alt = engine.traverse({**answers, step["input_field"]: value})
            entry: dict[str, Any] = {"value": value, "status": alt["status"], "decision": alt.get("decision")}
            if alt["status"] == NEEDS_ANSWER:
                pending = alt["pending_node"]
                entry["pending_field"] = pending["input_field"]
                entry["pending_label"] = pending["label"]
            alternatives.append(entry)
        rows.append({
            "input_field": step["input_field"],
            "label": node.label or step["input_field"],
            "current": step["answer"],
            "current_decision": result.get("decision"),
            "alternatives": alternatives,
        })
    return rows


# ---------------------------------------------------------------- extracción
def unclear_example(engine: TreeEngine, result: dict[str, Any]) -> str:
    """Ejemplo neutro de pregunta poco clara, construido desde el árbol."""
    fields = [s["input_field"] for s in result.get("path", [])] or list(engine.get_fields_info())
    label = _label(engine, fields[0]) if fields else "una de mis respuestas"
    return f"¿y si cambiara mi respuesta sobre {label.lower()}?"


def format_current_answers(engine: TreeEngine, result: dict[str, Any]) -> str:
    lines = []
    for step in result.get("path", []):
        node = engine.nodes[step["node"]]
        hint = node.value_hints.get(step["answer"])
        value = f"{step['answer']} ({hint})" if hint else step["answer"]
        said = f"«{step['evidence']}»" if step.get("evidence") else "(no hay registro de lo que dijo)"
        lines.append(f"- {step['input_field']} ({node.label}): {value}. Lo que dijo: {said}")
    return "\n".join(lines) or "(sin respuestas)"


def format_fields(engine: TreeEngine) -> str:
    blocks = []
    for field, info in engine.get_fields_info().items():
        hints = format_value_hints(info["allowed_values"], info["value_hints"])
        hints = "\n".join(f"  {line}" for line in hints.splitlines())
        blocks.append(f"- {field} ({info['label']}):\n{hints}")
    return "\n".join(blocks)


def describe_changes(engine: TreeEngine, answers: Mapping[str, str], changes: Mapping[str, str]) -> list[dict]:
    fields = engine.get_fields_info()
    return [
        {
            "input_field": field,
            "label": fields[field]["label"],
            "from": answers.get(field),
            "to": value,
            "to_hint": fields[field]["value_hints"].get(value),
        }
        for field, value in changes.items()
    ]


def validate_extraction(
    data: dict | None, engine: TreeEngine, answers: Mapping[str, str]
) -> tuple[str, dict[str, str], list[str]]:
    """Separa los cambios reales de los que son iguales a la respuesta actual.

    Devuelve `(estado, cambios_reales, campos_iguales)`. Una salida inválida es `unclear`.
    """
    if not isinstance(data, dict):
        return UNCLEAR, {}, []
    status = data.get("status")
    if status == OUT_OF_SCOPE:
        return OUT_OF_SCOPE, {}, []
    changes = data.get("changes")
    if status not in ("changes", SAME_AS_CURRENT) or not isinstance(changes, dict):
        return UNCLEAR, {}, []

    fields = engine.get_fields_info()
    real: dict[str, str] = {}
    same: list[str] = []
    for field, value in changes.items():
        if field not in fields or not isinstance(value, str) or value not in fields[field]["allowed_values"]:
            continue
        if answers.get(field) == value:
            same.append(field)
        else:
            real[field] = value
    if real:
        return PROPOSED, real, same
    if same:
        return SAME_AS_CURRENT, {}, same
    return UNCLEAR, {}, []


def extract_whatif(
    llm: LLMClient,
    engine: TreeEngine,
    answers: Mapping[str, str],
    evidence: Mapping[str, str],
    text: str,
) -> dict[str, Any]:
    """Propone cambios para una pregunta hipotética. Nada se aplica aquí."""
    result = engine.traverse(answers, evidence)
    example = unclear_example(engine, result)
    prompt = render_prompt(
        load_prompt("whatif_extract"),
        {
            "domain": format_domain(engine.domain),
            "current_answers": format_current_answers(engine, result),
            "fields": format_fields(engine),
            "question": text.strip(),
            "unclear_example": example,
        },
    )
    raw = llm.ask(prompt, system=SYSTEM_JSON)
    status, changes, same = validate_extraction(parse_json_object(raw), engine, answers)

    response: dict[str, Any] = {"status": status, "changes": changes, "same_as_current": same}
    if status == PROPOSED:
        response["proposed"] = describe_changes(engine, answers, changes)
        response["message"] = "Entendí que quiere probar este cambio. ¿Lo confirma?"
    elif status == SAME_AS_CURRENT:
        parts = [f"{_label(engine, f).lower()} ({display_value(answers.get(f))})" for f in same]
        response["message"] = (
            "Eso ya coincide con lo que usted respondió sobre "
            f"{', '.join(parts)}. El resultado no cambiaría."
        )
    elif status == OUT_OF_SCOPE:
        response["message"] = "Esa pregunta no trata sobre los datos que usa esta recomendación."
    else:
        response["message"] = f"No entendí qué cambio quiere probar. Puede preguntar, por ejemplo: «{example}»"
    return response


# ---------------------------------------------------------- comparación y narración
def compare(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    old = {s["input_field"]: s["answer"] for s in before.get("path", [])}
    new = {s["input_field"]: s["answer"] for s in after.get("path", [])}
    differences = [
        {"input_field": f, "from": old.get(f), "to": new.get(f)}
        for f in list(dict.fromkeys([*old, *new]))
        if old.get(f) != new.get(f)
    ]
    return {
        "decision_before": before.get("decision"),
        "decision_after": after.get("decision"),
        "changed": before.get("decision") != after.get("decision") or before["status"] != after["status"],
        "differences": differences,
    }


def template_narration(
    engine: TreeEngine, before: dict, after: dict, answers: Mapping[str, str], changes: Mapping[str, str]
) -> str:
    parts = [
        f"su respuesta sobre {_label(engine, f).lower()} fuera «{display_value(v)}» "
        f"en lugar de «{display_value(answers.get(f))}»"
        for f, v in changes.items()
    ]
    condition = " y ".join(parts)
    text = "Esto es una hipótesis: sus respuestas reales no cambian. "
    text += f"Con sus respuestas actuales, el resultado del árbol es {before.get('decision')}. "
    if after["status"] != COMPLETED:
        return text + f"Si {condition}, el árbol no podría llegar a un resultado."
    if after.get("decision") == before.get("decision"):
        return text + f"Si {condition}, el resultado seguiría siendo {after['decision']}."
    text += f"Si {condition}, el resultado sería {after['decision']}."
    if after.get("description"):
        text += f"\n\n{after['description']}"
    return text


def what_if(
    llm: LLMClient | None,
    engine: TreeEngine,
    answers: Mapping[str, str],
    evidence: Mapping[str, str],
    changes: Mapping[str, str],
    text: str,
) -> dict[str, Any]:
    """El árbol decide con los cambios; el LLM narra si pasa la comprobación de fidelidad."""
    before = engine.traverse(answers, evidence)
    new_answers = {**answers, **changes}
    new_evidence = {k: v for k, v in evidence.items() if k not in changes}
    after = engine.traverse(new_answers, new_evidence)

    response: dict[str, Any] = {"before": before, "after": after, "changes": dict(changes)}
    if after["status"] == NEEDS_ANSWER:
        # La rama nueva necesita un dato que no se preguntó: la UI lo pregunta y vuelve.
        response.update(needs_answer=after["pending_node"], narration=None, source=None)
        return response

    response["comparison"] = compare(before, after)
    template = template_narration(engine, before, after, answers, changes)
    response.update(narration=template, source=SOURCE_TEMPLATE, fidelity=None)
    if llm is None or before["status"] != COMPLETED or after["status"] != COMPLETED:
        return response

    change_lines = "\n".join(
        f"- {c['label']}: de {display_value(c['from'])} a {display_value(c['to'])}"
        + (f" ({c['to_hint']})" if c["to_hint"] else "")
        for c in describe_changes(engine, answers, changes)
    )
    values = {
        "domain": format_domain(engine.domain),
        "question": text.strip(),
        "changes": change_lines,
        "path_before": describe_path(engine, before),
        "decision_before": before["decision"],
        "path_after": describe_path(engine, after),
        "decision_after": after["decision"],
        "description_after": after.get("description") or "",
    }
    prompt = render_prompt(load_prompt("whatif_explain"), values)
    try:
        narration = llm.ask(prompt, system=SYSTEM_TEXT).strip()
    except LLMUnavailableError:
        return response

    # Los hechos son todos los datos que el prompt le entregó al LLM, incluido el
    # dominio. Las instrucciones de la plantilla no cuentan (sus reglas van numeradas).
    fidelity = check_fidelity(
        narration,
        facts="\n".join(str(v) for v in values.values()),
        allowed_decisions={before["decision"], after["decision"]},
        all_decisions=engine.get_target_values(),
        required_decisions={after["decision"]},
    )
    response["fidelity"] = fidelity
    if fidelity["ok"]:
        response.update(narration=narration, source=SOURCE_LLM)
    return response
