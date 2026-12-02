"""Capa LLM (Gemini). El LLM NO decide el plan.

Solo hace dos cosas:
1. Elicitación: convertir texto libre en campos PROPUESTOS del perfil (validados con pydantic,
   nunca se aplican sin confirmación del usuario).
2. Redacción: explicar un resultado YA calculado por las reglas. La explicación se descarta si
   no es fiel al resultado y se usa una plantilla determinista.

Sin GEMINI_API_KEY (o ante cualquier fallo) todo sigue funcionando: la extracción devuelve
vacío y la explicación usa la plantilla.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from . import catalog
from .models import CONTRAINDICATIONS, FIELD_LABELS, validate_fields

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.1-flash-lite"


def load_dotenv(path: Path | None = None) -> None:
    """Cargador mínimo de .env (no sobrescribe variables ya definidas)."""
    path = path or Path(__file__).resolve().parent.parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def model_name() -> str:
    return os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL


def is_enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def generate(prompt: str, json_mode: bool = False) -> str | None:
    """Llama a Gemini con temperatura 0. Devuelve None sin clave o ante cualquier fallo."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key)
        config = types.GenerateContentConfig(
            temperature=0,
            response_mime_type="application/json" if json_mode else "text/plain",
        )
        resp = client.models.generate_content(model=model_name(), contents=prompt, config=config)
        text = getattr(resp, "text", None)
        return text.strip() if text else None
    except Exception as exc:  # cualquier fallo -> modo sin LLM
        log.warning("Gemini no disponible: %s", exc)
        return None


# ---------------------------------------------------------------- elicitación

EXTRACTION_PROMPT = """Eres un asistente que SOLO extrae datos. No recomiendes ni decidas nada.
Lee el texto de una persona mayor (o su cuidador) y devuelve un objeto JSON con ÚNICAMENTE
los campos que el texto menciona explícitamente. No inventes valores. Si no hay ninguno, devuelve {{}}.

Campos permitidos:
- age: entero 60–110 (edad)
- sppb: entero 0–12 (puntaje SPPB)
- gait_6m_s: número (segundos en caminar 6 metros)
- tug_s: número (segundos en Timed Up and Go)
- falls_last_year: entero (caídas en el último año)
- fall_needed_medical_attention: booleano
- cognitive_deterioration: booleano
- days_available: entero 1–7
- minutes_available: entero 10–120
- pains: lista con valores de {pains}
- contraindications: lista con valores de {contras}
- air_quality_episode: booleano (hay episodio de mala calidad del aire / humo / smog)

Texto:
\"\"\"{text}\"\"\"
"""


def _parse_json(raw: str | None):
    if not raw:
        return None
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None


def extract_changes(text: str) -> dict:
    """Texto libre -> cambios PROPUESTOS (validados campo a campo). Vacío si no hay LLM."""
    if not text or not text.strip():
        return {}
    prompt = EXTRACTION_PROMPT.format(
        pains=list(("rodilla", "espalda", "hombro", "cadera")),
        contras=list(CONTRAINDICATIONS),
        text=text.strip()[:2000],
    )
    data = _parse_json(generate(prompt, json_mode=True))
    if not isinstance(data, dict):
        return {}
    return validate_fields(data)


# ---------------------------------------------------------------- fidelidad

_ID_RE = re.compile(r"\b[FEMAX]\d{2}\b")
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def _strip_hash(obj):
    if isinstance(obj, dict):
        return {k: _strip_hash(v) for k, v in obj.items() if k != "plan_hash"}
    if isinstance(obj, list):
        return [_strip_hash(v) for v in obj]
    return obj


def _numbers(text: str) -> set[float]:
    text = _ID_RE.sub(" ", text)
    return {float(n.replace(",", ".")) for n in _NUM_RE.findall(text)}


def _result_ids(result: dict) -> set[str]:
    """Ejercicios que efectivamente forman parte del resultado (sesiones de los planes)."""
    plans = [result]
    if "before" in result or "after" in result:
        plans = [result.get("before") or {}, result.get("after") or {}]
    ids = set()
    for plan in plans:
        for s in plan.get("sesiones", []):
            ids.update(e["id"] for e in s["ejercicios"])
        ids.update(e["id"] for e in plan.get("ejercicios_excluidos", []))
    return ids


def is_faithful(text: str, result: dict) -> bool:
    """Rechaza si menciona ejercicios del catálogo ausentes del resultado o números que no aparecen en él."""
    if not text or not text.strip():
        return False
    allowed_ids = _result_ids(result)
    lower = text.lower()
    for ex in catalog.CATALOG:
        mentioned = re.search(rf"\b{ex.id}\b", text) or ex.nombre.lower() in lower
        if mentioned and ex.id not in allowed_ids:
            return False
    source = json.dumps(_strip_hash(result), ensure_ascii=False)
    return _numbers(text) <= _numbers(source)


# ---------------------------------------------------------------- explicación

def _plan_template(plan: dict) -> str:
    if plan["status"] == "blocked":
        return (
            "No se generó un plan porque se registró al menos una contraindicación: "
            + "; ".join(plan["motivo_bloqueo"])
            + ". Corresponde una evaluación médica antes de iniciar ejercicio."
        )
    parts = [
        f"Según las reglas, corresponde el pasaporte {plan['pasaporte_etiqueta']}.",
        f"El plan tiene {plan['sesiones_por_semana']} sesiones por semana de {plan['minutos_por_sesion']} minutos, "
        f"repartidos en partes iguales entre: "
        + ", ".join(catalog.COMPONENT_LABELS[c].lower() for c in plan["componentes"]) + ".",
    ]
    if plan["riesgo_caidas"]:
        parts.append("Se detectó riesgo de caídas: " + "; ".join(plan["motivos_riesgo"]) + ".")
    if plan["ejercicios_excluidos"]:
        parts.append(
            "Se excluyeron: "
            + "; ".join(f"{e['nombre']} ({e['motivo']})" for e in plan["ejercicios_excluidos"])
            + "."
        )
    return " ".join(parts)


def _whatif_template(result: dict) -> str:
    d = result["diff"]
    changes = ", ".join(FIELD_LABELS.get(k, k).lower() for k in result["applied_changes"]) or "ningún dato"
    parts = [f"Al cambiar {changes}, se volvieron a aplicar las mismas reglas."]
    labels = {
        "estado": "el estado",
        "pasaporte": "el pasaporte",
        "riesgo_caidas": "el riesgo de caídas",
        "sesiones_por_semana": "las sesiones por semana",
        "minutos_por_sesion": "los minutos por sesión",
    }
    changed = False
    for key, label in labels.items():
        f = d[key]
        if f["cambio"]:
            changed = True
            parts.append(f"Cambia {label}: de {_fmt(f['antes'])} a {_fmt(f['despues'])}.")
    names = {e.id: e.nombre for e in catalog.CATALOG}
    if d["ejercicios_agregados"]:
        changed = True
        parts.append("Se agregan: " + ", ".join(names[i] for i in d["ejercicios_agregados"]) + ".")
    if d["ejercicios_quitados"]:
        changed = True
        parts.append("Se quitan: " + ", ".join(names[i] for i in d["ejercicios_quitados"]) + ".")
    if not changed:
        parts.append("El plan no cambia.")
    return " ".join(parts)


def _fmt(v) -> str:
    if v is True:
        return "sí"
    if v is False:
        return "no"
    if v is None:
        return "sin plan"
    if v == "blocked":
        return "bloqueado"
    if v == "ok":
        return "plan generado"
    return str(v)


def template_explanation(result: dict) -> str:
    if "diff" in result:
        return _whatif_template(result)
    return _plan_template(result)


EXPLAIN_PROMPT = """Redacta en español, en 3 a 5 frases simples y cálidas para una persona mayor,
la explicación del siguiente resultado YA CALCULADO por un sistema de reglas.
Reglas estrictas:
- No cambies, agregues ni recomiendes nada distinto a lo que aparece en el resultado.
- No menciones ejercicios que no estén en el resultado.
- No uses números que no aparezcan en el resultado.
- No des diagnósticos.

Resultado (JSON):
{result}

Borrador de referencia:
{template}
"""


def explain(result: dict) -> dict:
    """Usa el texto del LLM solo si es fiel; si no, la plantilla determinista."""
    template = template_explanation(result)
    prompt = EXPLAIN_PROMPT.format(
        result=json.dumps(_strip_hash(result), ensure_ascii=False), template=template
    )
    text = generate(prompt)
    if text and is_faithful(text, result):
        return {"texto": text, "fuente": "llm"}
    return {"texto": template, "fuente": "plantilla"}
