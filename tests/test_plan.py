import json

import pytest

from app import main
from app.config import load_settings
from app.plan import Catalog, CatalogValidationError, PlanInput, build_plan, validate_catalog
from app.tree.validator import load_tree

from conftest import ROOT

CATALOG_FILE = ROOT / "catalog" / "vivifrail_catalogo_ilustrativo.json"
CATALOG = Catalog.from_file(CATALOG_FILE)


def plan(decision="B+", days=3, minutes=60, conditions=()):
    return build_plan(CATALOG, decision, PlanInput(days, minutes, tuple(conditions)))


# --------------------------------------------------------------- catálogo
def test_catalog_plans_match_tree_decisions():
    for name in ("vivifrail_sppb_v1.pmml", "vivifrail_cribado_v2.pmml"):
        targets = set(load_tree(ROOT / "tree" / name).get_target_values())
        assert set(CATALOG.plans) <= targets
        # Los resultados sin plan son los que no generan uno (derivar, verificar, pendiente).
        assert targets - set(CATALOG.plans) == {
            "derivar_evaluacion_medica", "verificar_contraindicaciones", "evaluacion_pendiente"}


def test_broken_catalog_reports_all_errors(tmp_path):
    data = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    data["plans"]["A"]["components"].append("natacion")
    data["plans"]["B"]["minutes"] = [60, 45]
    data["exercises"][0]["avoid_if"].append("dolor_muela")
    data["exercises"][1]["id"] = data["exercises"][0]["id"]
    errors = validate_catalog(data)
    assert len(errors) == 4, errors
    broken = tmp_path / "roto.json"
    broken.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CatalogValidationError, match="4 error"):
        Catalog.from_file(broken)


# ------------------------------------------------------------ R4, R5 y R6
def test_plan_follows_r4_r5_r6():
    p = plan("B+", days=7, minutes=90)
    assert p["status"] == "ok" and p["level"] == "B"
    assert [c["id"] for c in p["components"]] == ["fuerza", "equilibrio", "marcha", "flexibilidad"]
    assert p["minutes_per_session"] == 60                # R4: tope del rango 45–60
    assert p["minutes_per_component"] == 15.0
    assert p["sessions_per_week"] == 5                   # R5: min(7, 5)
    first = [e["id"] for e in p["sessions"][0]["exercises"]]
    second = [e["id"] for e in p["sessions"][1]["exercises"]]
    assert first[:2] == ["F01", "F02"] and second[:2] == ["F03", "F04"]   # R6: rotación
    assert [t["rule"] for t in p["trace"]] == ["R4", "R5", "R6"]


def test_only_exercises_of_the_plan_level():
    levels = {e["id"]: e["levels"] for e in CATALOG.exercises}
    for session in plan("A", days=5)["sessions"]:
        assert all("A" in levels[e["id"]] for e in session["exercises"])


def test_conditions_exclude_and_warn():
    p = plan("C", conditions=["dolor_rodilla", "mala_calidad_aire", "deterioro_cognitivo"])
    chosen = {e["id"] for s in p["sessions"] for e in s["exercises"]}
    excluded = {e["id"] for e in p["excluded"]}
    assert {"F01", "A01", "M03", "M04"} <= excluded
    assert not chosen & excluded
    assert all(e["location"] == "interior" for s in p["sessions"] for e in s["exercises"])
    assert any("acompañado" in w for w in p["warnings"])


def test_low_minutes_warns_and_is_deterministic():
    p = plan("A", minutes=20)
    assert p["minutes_per_session"] == 20
    assert any("bajo el mínimo" in w for w in p["warnings"])
    assert plan("A", minutes=20)["plan_hash"] == p["plan_hash"]
    assert plan("A", minutes=21)["plan_hash"] != p["plan_hash"]


def test_no_plan_for_non_passport_decisions_and_unknown_conditions():
    assert plan("derivar_evaluacion_medica")["status"] == "sin_plan"
    with pytest.raises(ValueError, match="dolor_muela"):
        plan("B", conditions=["dolor_muela"])


# ---------------------------------------------------------------------- API
ANSWERS = {"contraindicacion": "no", "banda_sppb": "4-6", "riesgo_caidas": "si"}


def test_recommend_builds_and_records_the_plan(api):
    api.use_llm(None)
    meta = api.get("/api/meta").json()["plan"]
    assert meta["available"] and "dolor_rodilla" in meta["conditions"] and "B+" in meta["decisions"]
    body = {"answers": ANSWERS,
            "plan_input": {"days_per_week": 3, "minutes_per_session": 50, "conditions": ["dolor_rodilla"]}}
    data = api.post("/api/recommend", json=body).json()
    assert data["plan"]["decision"] == "B+" and data["plan"]["minutes_per_session"] == 50
    assert api.store.load(data["session_id"])["plan"]["plan_hash"] == data["plan"]["plan_hash"]
    assert "plan" not in api.post("/api/recommend", json={"answers": ANSWERS}).json()


def test_recommend_rejects_bad_plan_input(api):
    api.use_llm(None)
    bad = {"answers": ANSWERS, "plan_input": {"days_per_week": 3, "minutes_per_session": 50, "conditions": ["x"]}}
    assert api.post("/api/recommend", json=bad).status_code == 422
    bad["plan_input"] = {"days_per_week": 9, "minutes_per_session": 50}
    assert api.post("/api/recommend", json=bad).status_code == 422


def test_catalog_can_be_turned_off(api):
    settings = load_settings(environ={"CATALOG_FILE": "off"}, env_file=None)
    assert settings.catalog_file is None
    main.app.dependency_overrides[main.get_catalog] = lambda: None
    assert api.get("/api/meta").json()["plan"] == {"available": False}
