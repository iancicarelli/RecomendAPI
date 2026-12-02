"""Motor de reglas determinista y auditable. ESTAS reglas deciden el plan; el LLM no.

Cada regla (R1–R6) agrega una entrada a la traza. Mismo perfil -> mismo plan -> mismo hash.

Origen de cada regla:
- R1 Contraindicaciones: lista de contraindicaciones absolutas de Vivifrail.
- R2 Pasaporte por SPPB: bandas Vivifrail 0–3 / 4–6 / 7–9 / 10–12 -> A / B / C / D.
       Pasaporte por marcha de 6 m sin SPPB: SUPUESTO del prototipo (>7,5 s -> B; >6,0 s -> C; si no, D).
- R3 Riesgo de caídas: criterios del cribado Vivifrail (≥2 caídas en el último año, caída con
       atención médica, marcha 6 m > 7,5 s (<0,8 m/s), TUG > 20 s). Aquí se combinan con "o"
       (SIMPLIFICACIÓN del diagrama oficial). "+" solo aplica a B y C.
- R4 Minutos por sesión: rangos de ejemplo (A 30–45; B/C/D 45–60) acotados por la disponibilidad;
       reparto en partes iguales entre componentes (SUPUESTO).
- R5 Sesiones por semana = min(días disponibles, 5) (SUPUESTO).
- R6 Selección de ejercicios: rotación sobre el pool COMPLETO de cada componente, saltando los
       no aplicables al pasaporte o bloqueados (dolor / exterior con episodio de aire).
"""
from __future__ import annotations

import hashlib
import json

from . import catalog
from .models import CONTRAINDICATIONS, Profile

DISCLAIMER = (
    "Prototipo exploratorio con reglas de ejemplo. No diagnostica ni reemplaza a un profesional "
    "de la salud. Consulte a su equipo de salud antes de iniciar cualquier programa de ejercicio."
)

MAX_SESSIONS_PER_WEEK = 5  # supuesto R5
EXERCISES_PER_COMPONENT = 2  # por sesión
GAIT_SLOW_S = 7.5  # 6 m en > 7,5 s equivale a < 0,8 m/s
GAIT_C_S = 6.0  # supuesto para pasaporte sin SPPB
TUG_HIGH_S = 20.0
MINUTES_RANGE = {"A": (30, 45), "B": (45, 60), "C": (45, 60), "D": (45, 60)}


def passport_from_sppb(sppb: int) -> str:
    if sppb <= 3:
        return "A"
    if sppb <= 6:
        return "B"
    if sppb <= 9:
        return "C"
    return "D"


def passport_from_gait(gait_6m_s: float) -> str:
    """SUPUESTO del prototipo, no tabla oficial."""
    if gait_6m_s > GAIT_SLOW_S:
        return "B"
    if gait_6m_s > GAIT_C_S:
        return "C"
    return "D"


def fall_risk_reasons(p: Profile) -> list[str]:
    reasons: list[str] = []
    if p.falls_last_year >= 2:
        reasons.append(f"{p.falls_last_year} caídas en el último año (≥2)")
    if p.fall_needed_medical_attention:
        reasons.append("una caída requirió atención médica")
    if p.gait_6m_s is not None and p.gait_6m_s > GAIT_SLOW_S:
        reasons.append(f"marcha lenta: {p.gait_6m_s} s en 6 m (>{GAIT_SLOW_S} s)")
    if p.tug_s is not None and p.tug_s > TUG_HIGH_S:
        reasons.append(f"TUG alto: {p.tug_s} s (>{TUG_HIGH_S:g} s)")
    return reasons


def block_reason(ex: catalog.Exercise, p: Profile) -> str | None:
    """Motivo por el que un ejercicio queda bloqueado para este perfil (o None)."""
    pains = [d for d in ex.dolores_desaconsejan if d in p.pains]
    if pains:
        return "dolor de " + ", ".join(pains)
    if p.air_quality_episode and ex.ubicacion == "exterior":
        return "ejercicio al aire libre durante episodio de mala calidad del aire"
    return None


def compute_hash(plan: dict) -> str:
    payload = {k: v for k, v in plan.items() if k != "plan_hash"}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _select(component: str, passport: str, session_idx: int, p: Profile) -> list[catalog.Exercise]:
    """Rota sobre el pool COMPLETO (no filtrado) del componente.

    El punto de partida depende solo de la sesión y del tamaño del pool completo, así que
    bloquear un ejercicio afecta únicamente a los huecos donde caía ese ejercicio.
    """
    full = catalog.pool(component)
    n = len(full)
    start = (session_idx * EXERCISES_PER_COMPONENT) % n
    chosen: list[catalog.Exercise] = []
    for i in range(n):
        ex = full[(start + i) % n]
        if passport not in ex.pasaportes or block_reason(ex, p):
            continue
        chosen.append(ex)
        if len(chosen) == EXERCISES_PER_COMPONENT:
            break
    return chosen


def build_plan(profile: Profile) -> dict:
    """Función pura: construye el plan semanal a partir del perfil."""
    p = profile
    trace: list[dict] = []
    warnings: list[str] = []

    # R1 — contraindicaciones
    if p.contraindications:
        labels = [CONTRAINDICATIONS[c] for c in p.contraindications]
        trace.append({
            "regla": "R1",
            "nombre": "Contraindicaciones",
            "resultado": "Bloqueado: " + "; ".join(labels),
        })
        plan = {
            "status": "blocked",
            "motivo_bloqueo": labels,
            "pasaporte": None,
            "pasaporte_etiqueta": None,
            "riesgo_caidas": None,
            "motivos_riesgo": [],
            "sesiones_por_semana": 0,
            "minutos_por_sesion": 0,
            "minutos_por_componente": 0,
            "componentes": [],
            "sesiones": [],
            "ejercicios_excluidos": [],
            "advertencias": [
                "Existe al menos una contraindicación: no se genera plan. Derivar a evaluación médica."
            ],
            "traza": trace,
            "disclaimer": DISCLAIMER,
        }
        plan["plan_hash"] = compute_hash(plan)
        return plan
    trace.append({"regla": "R1", "nombre": "Contraindicaciones", "resultado": "Sin contraindicaciones"})

    # R2 — pasaporte
    if p.sppb is not None:
        passport = passport_from_sppb(p.sppb)
        r2 = f"SPPB {p.sppb} -> pasaporte {passport} (bandas Vivifrail 0–3/4–6/7–9/10–12)"
    elif p.gait_6m_s is not None:
        passport = passport_from_gait(p.gait_6m_s)
        r2 = (
            f"Sin SPPB; marcha 6 m {p.gait_6m_s} s -> pasaporte {passport} "
            "(SUPUESTO: >7,5 s B; >6,0 s C; resto D)"
        )
        warnings.append("Pasaporte estimado por velocidad de marcha (supuesto del prototipo); se sugiere medir SPPB.")
    else:
        raise ValueError(
            "Falta información funcional: indique el puntaje SPPB (0–12) o el tiempo de marcha en 6 metros."
        )
    trace.append({"regla": "R2", "nombre": "Pasaporte", "resultado": r2})

    # R3 — riesgo de caídas
    reasons = fall_risk_reasons(p)
    risk = bool(reasons)
    label = passport
    if risk and passport in ("B", "C"):
        label = passport + "+"
        r3 = f"Riesgo de caídas ({'; '.join(reasons)}) -> pasaporte {label}"
    elif risk:
        r3 = f"Riesgo de caídas ({'; '.join(reasons)}); en pasaporte {passport} solo se advierte"
        warnings.append("Riesgo de caídas detectado: realizar los ejercicios con supervisión y apoyo seguro.")
    else:
        r3 = "Sin criterios de riesgo de caídas"
    trace.append({"regla": "R3", "nombre": "Riesgo de caídas", "resultado": r3})

    # R4 — minutos por sesión
    components = list(catalog.COMPONENTS_BY_PASSPORT[passport])
    lo, hi = MINUTES_RANGE[passport]
    minutes = min(hi, p.minutes_available)
    if p.minutes_available < lo:
        warnings.append(
            f"Los minutos disponibles ({p.minutes_available}) están bajo el mínimo de ejemplo ({lo}) para el pasaporte {passport}."
        )
    per_component = round(minutes / len(components), 1)
    trace.append({
        "regla": "R4",
        "nombre": "Minutos por sesión",
        "resultado": (
            f"Rango {lo}–{hi} min acotado por {p.minutes_available} disponibles -> {minutes} min; "
            f"{len(components)} componentes -> {per_component} min cada uno"
        ),
    })

    # R5 — sesiones por semana
    sessions_n = min(p.days_available, MAX_SESSIONS_PER_WEEK)
    trace.append({
        "regla": "R5",
        "nombre": "Sesiones por semana",
        "resultado": f"min({p.days_available} días, {MAX_SESSIONS_PER_WEEK}) -> {sessions_n} sesiones (SUPUESTO)",
    })

    # R6 — selección de ejercicios
    sessions = []
    for s in range(sessions_n):
        items = []
        for comp in components:
            for ex in _select(comp, passport, s, p):
                items.append({
                    "id": ex.id,
                    "nombre": ex.nombre,
                    "componente": comp,
                    "ubicacion": ex.ubicacion,
                })
        sessions.append({"numero": s + 1, "ejercicios": items})

    excluded = []
    for ex in catalog.CATALOG:
        if passport in ex.pasaportes and ex.componente in components:
            reason = block_reason(ex, p)
            if reason:
                excluded.append({"id": ex.id, "nombre": ex.nombre, "motivo": reason})
    for comp in components:
        if not any(i["componente"] == comp for sess in sessions for i in sess["ejercicios"]):
            warnings.append(
                f"No quedan ejercicios de {catalog.COMPONENT_LABELS[comp].lower()} disponibles tras las exclusiones."
            )
    trace.append({
        "regla": "R6",
        "nombre": "Selección de ejercicios",
        "resultado": (
            f"Rotación sobre el pool completo, {EXERCISES_PER_COMPONENT} por componente y sesión; "
            f"excluidos: {', '.join(e['id'] for e in excluded) or 'ninguno'}"
        ),
    })

    if p.cognitive_deterioration:
        warnings.append("Deterioro cognitivo: se recomienda realizar las sesiones acompañado.")
    if p.air_quality_episode:
        warnings.append("Episodio de mala calidad del aire: solo ejercicios en interior.")

    plan = {
        "status": "ok",
        "motivo_bloqueo": [],
        "pasaporte": passport,
        "pasaporte_etiqueta": label,
        "riesgo_caidas": risk,
        "motivos_riesgo": reasons,
        "sesiones_por_semana": sessions_n,
        "minutos_por_sesion": minutes,
        "minutos_por_componente": per_component,
        "componentes": components,
        "sesiones": sessions,
        "ejercicios_excluidos": excluded,
        "advertencias": warnings,
        "traza": trace,
        "disclaimer": DISCLAIMER,
    }
    plan["plan_hash"] = compute_hash(plan)
    return plan
