"""Explicabilidad contrafactual: "¿qué pasaría si...?".

Se aplica el cambio sobre una COPIA del perfil y se vuelven a correr las MISMAS reglas.
"""
from __future__ import annotations

from .models import Profile, validate_fields
from .rules import build_plan


def apply_changes(profile: Profile, changes: dict) -> tuple[Profile, dict]:
    """Devuelve (perfil_nuevo, cambios_aplicados). Nunca muta el perfil original."""
    base = profile.model_dump()
    valid = validate_fields(changes or {}, base=base)
    new_profile = Profile.model_validate({**base, **valid})
    return new_profile, valid


def _exercise_ids(plan: dict) -> set[str]:
    return {e["id"] for s in plan.get("sesiones", []) for e in s["ejercicios"]}


def _field(before, after) -> dict:
    return {"antes": before, "despues": after, "cambio": before != after}


def diff_plans(before: dict, after: dict) -> dict:
    b_ids, a_ids = _exercise_ids(before), _exercise_ids(after)
    b_warn, a_warn = before.get("advertencias", []), after.get("advertencias", [])
    return {
        "estado": _field(before["status"], after["status"]),
        "pasaporte": _field(before.get("pasaporte_etiqueta"), after.get("pasaporte_etiqueta")),
        "riesgo_caidas": _field(before.get("riesgo_caidas"), after.get("riesgo_caidas")),
        "sesiones_por_semana": _field(before["sesiones_por_semana"], after["sesiones_por_semana"]),
        "minutos_por_sesion": _field(before["minutos_por_sesion"], after["minutos_por_sesion"]),
        "ejercicios_agregados": sorted(a_ids - b_ids),
        "ejercicios_quitados": sorted(b_ids - a_ids),
        "advertencias": {
            "nuevas": [w for w in a_warn if w not in b_warn],
            "resueltas": [w for w in b_warn if w not in a_warn],
        },
    }


def what_if(profile: Profile, changes: dict) -> dict:
    new_profile, applied = apply_changes(profile, changes)
    before = build_plan(profile)
    after = build_plan(new_profile)
    return {
        "applied_changes": applied,
        "before": before,
        "after": after,
        "diff": diff_plans(before, after),
    }
