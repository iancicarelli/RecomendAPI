"""Plan semanal a partir de la decisión del árbol (opcional).

El árbol decide; este constructor determinista solo arma el plan con un
catálogo en JSON (`CATALOG_FILE`). El código no tiene texto del dominio: los
componentes, los minutos, las condiciones y los ejercicios vienen del catálogo.

Reglas (las mismas R4–R6 de la rama main, ahora genéricas):
- R4 minutos por sesión: el rango del plan, acotado por los minutos disponibles,
  repartidos en partes iguales entre los componentes.
- R5 sesiones por semana: min(días disponibles, máximo del catálogo).
- R6 ejercicios: rotación sobre la lista COMPLETA de cada componente, saltando
  los que no son del nivel del plan o que una condición de la persona desaconseja.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


class CatalogValidationError(ValueError):
    def __init__(self, source: str, errors: list[str]):
        self.errors = list(errors)
        lines = "\n".join(f"  - {e}" for e in errors)
        super().__init__(f"El catálogo {source} tiene {len(errors)} error(es):\n{lines}")


@dataclass(frozen=True)
class PlanInput:
    days_per_week: int
    minutes_per_session: int
    conditions: tuple[str, ...] = ()


class Catalog:
    def __init__(self, data: dict[str, Any], source: str = "catálogo"):
        self.source = source
        self.data = data
        errors = validate_catalog(data)
        if errors:
            raise CatalogValidationError(source, errors)
        self.name: str = data["name"]
        self.notice: str = data.get("notice", "")
        self.assumptions: str = data.get("assumptions", "")
        self.components: dict[str, str] = data["components"]
        self.conditions: dict[str, dict] = data["conditions"]
        self.plans: dict[str, dict] = data["plans"]
        self.exercises: list[dict] = list(data["exercises"])  # orden del archivo
        self.max_sessions: int = data["max_sessions_per_week"]
        self.items_per_component: int = data["items_per_component"]

    @classmethod
    def from_file(cls, path: str | Path) -> "Catalog":
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise CatalogValidationError(str(path), [f"no existe el archivo {path}"]) from None
        except ValueError as exc:
            raise CatalogValidationError(str(path), [f"JSON mal formado: {exc}"]) from None
        return cls(data, source=path.name)

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "notice": self.notice,
            "decisions": sorted(self.plans),
            "conditions": {k: v["label"] for k, v in self.conditions.items()},
            "max_sessions_per_week": self.max_sessions,
        }

    def pool(self, component: str) -> list[dict]:
        """Lista COMPLETA de un componente, en orden estable por id (sin filtrar)."""
        return sorted((e for e in self.exercises if e["component"] == component), key=lambda e: e["id"])


def validate_catalog(data: Any) -> list[str]:
    """Junta todos los errores del catálogo."""
    if not isinstance(data, dict):
        return ["el catálogo debe ser un objeto JSON"]
    errors = []
    for key, kind in (("name", str), ("components", dict), ("conditions", dict), ("plans", dict),
                      ("exercises", list), ("max_sessions_per_week", int), ("items_per_component", int)):
        if not isinstance(data.get(key), kind):
            errors.append(f"falta '{key}' o no es del tipo esperado")
    if errors:
        return errors
    components, conditions = data["components"], data["conditions"]
    for cid, cond in conditions.items():
        if not isinstance(cond, dict) or not cond.get("label"):
            errors.append(f"la condición '{cid}' no tiene 'label'")
    levels = set()
    for name, plan in data["plans"].items():
        if not isinstance(plan, dict):
            errors.append(f"el plan '{name}' no es un objeto")
            continue
        levels.add(plan.get("level"))
        for comp in plan.get("components") or []:
            if comp not in components:
                errors.append(f"el plan '{name}' usa el componente desconocido '{comp}'")
        if not plan.get("components"):
            errors.append(f"el plan '{name}' no tiene componentes")
        minutes = plan.get("minutes")
        if not (isinstance(minutes, list) and len(minutes) == 2
                and all(isinstance(m, int) for m in minutes) and 0 < minutes[0] <= minutes[1]):
            errors.append(f"el plan '{name}' debe tener 'minutes' como [mínimo, máximo]")
    ids = set()
    for ex in data["exercises"]:
        eid = ex.get("id") if isinstance(ex, dict) else None
        if not eid:
            errors.append("hay un ejercicio sin 'id'")
            continue
        if eid in ids:
            errors.append(f"el ejercicio '{eid}' está repetido")
        ids.add(eid)
        if ex.get("component") not in components:
            errors.append(f"el ejercicio '{eid}' tiene un componente desconocido")
        if not ex.get("name"):
            errors.append(f"el ejercicio '{eid}' no tiene 'name'")
        for level in ex.get("levels") or []:
            if level not in levels:
                errors.append(f"el ejercicio '{eid}' usa el nivel desconocido '{level}'")
        for cond in ex.get("avoid_if") or []:
            if cond not in conditions:
                errors.append(f"el ejercicio '{eid}' usa la condición desconocida '{cond}'")
    return errors


def compute_hash(plan: dict[str, Any]) -> str:
    payload = {k: v for k, v in plan.items() if k != "plan_hash"}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _block_reason(exercise: dict, catalog: Catalog, conditions: Iterable[str]) -> str | None:
    hits = [catalog.conditions[c]["label"] for c in exercise.get("avoid_if", []) if c in conditions]
    return "; ".join(hits) if hits else None


def build_plan(catalog: Catalog, decision: str, data: PlanInput) -> dict[str, Any]:
    """Función pura: misma decisión y misma disponibilidad → mismo plan y mismo hash."""
    unknown = [c for c in data.conditions if c not in catalog.conditions]
    if unknown:
        raise ValueError(f"Condiciones desconocidas: {', '.join(unknown)}")
    spec = catalog.plans.get(decision)
    if spec is None:
        return {"status": "sin_plan", "decision": decision,
                "message": "Este resultado no tiene un plan asociado en el catálogo.", "trace": []}

    conditions = set(data.conditions)
    level, components = spec["level"], list(spec["components"])
    trace, warnings = [], []

    # R4 — minutos por sesión
    low, high = spec["minutes"]
    minutes = min(high, data.minutes_per_session)
    if data.minutes_per_session < low:
        warnings.append(
            f"Los minutos disponibles ({data.minutes_per_session}) están bajo el mínimo de este plan ({low})."
        )
    per_component = round(minutes / len(components), 1)
    trace.append({"rule": "R4", "name": "Minutos por sesión", "result":
                  f"Rango {low}–{high} min acotado por {data.minutes_per_session} disponibles → {minutes} min; "
                  f"{len(components)} componentes → {per_component} min cada uno"})

    # R5 — sesiones por semana
    sessions_n = min(data.days_per_week, catalog.max_sessions)
    trace.append({"rule": "R5", "name": "Sesiones por semana", "result":
                  f"min({data.days_per_week} días, {catalog.max_sessions}) → {sessions_n} sesiones"})

    # R6 — rotación sobre la lista completa de cada componente
    k = catalog.items_per_component
    sessions = []
    for s in range(sessions_n):
        items = []
        for comp in components:
            pool = catalog.pool(comp)
            start = (s * k) % len(pool) if pool else 0
            chosen = 0
            for i in range(len(pool)):
                ex = pool[(start + i) % len(pool)]
                if level not in ex.get("levels", []) or _block_reason(ex, catalog, conditions):
                    continue
                items.append({"id": ex["id"], "name": ex["name"], "component": comp,
                              "location": ex.get("location")})
                chosen += 1
                if chosen == k:
                    break
        sessions.append({"number": s + 1, "exercises": items})

    excluded = []
    for ex in catalog.exercises:
        if level in ex.get("levels", []) and ex["component"] in components:
            reason = _block_reason(ex, catalog, conditions)
            if reason:
                excluded.append({"id": ex["id"], "name": ex["name"], "reason": reason})
    for comp in components:
        if not any(i["component"] == comp for sess in sessions for i in sess["exercises"]):
            warnings.append(
                f"No quedan ejercicios de {catalog.components[comp].lower()} disponibles tras las exclusiones."
            )
    trace.append({"rule": "R6", "name": "Selección de ejercicios", "result":
                  f"Rotación sobre la lista completa, {k} por componente y sesión; "
                  f"excluidos: {', '.join(e['id'] for e in excluded) or 'ninguno'}"})
    warnings += [catalog.conditions[c]["warning"] for c in sorted(conditions)
                 if catalog.conditions[c].get("warning")]

    plan = {
        "status": "ok",
        "decision": decision,
        "level": level,
        "components": [{"id": c, "label": catalog.components[c]} for c in components],
        "sessions_per_week": sessions_n,
        "minutes_per_session": minutes,
        "minutes_per_component": per_component,
        "sessions": sessions,
        "excluded": excluded,
        "warnings": warnings,
        "trace": trace,
        "input": {"days_per_week": data.days_per_week, "minutes_per_session": data.minutes_per_session,
                  "conditions": sorted(conditions)},
        "catalog": {"name": catalog.name, "notice": catalog.notice, "assumptions": catalog.assumptions},
    }
    plan["plan_hash"] = compute_hash(plan)
    return plan
