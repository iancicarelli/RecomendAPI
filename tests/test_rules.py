import pytest
from pydantic import ValidationError

from app import catalog
from app.counterfactual import apply_changes, diff_plans, what_if
from app.models import DEFAULT_PROFILE, Profile, validate_fields
from app.rules import DISCLAIMER, build_plan, compute_hash, passport_from_gait, passport_from_sppb


def make(**kw) -> Profile:
    base = {**DEFAULT_PROFILE, "pains": [], "falls_last_year": 0, "tug_s": 10.0, "gait_6m_s": 5.0}
    base.update(kw)
    return Profile(**base)


def ids(plan):
    return {e["id"] for s in plan["sesiones"] for e in s["ejercicios"]}


# ---------------------------------------------------------------- R2 pasaporte

@pytest.mark.parametrize("sppb,expected", [
    (0, "A"), (3, "A"), (4, "B"), (6, "B"), (7, "C"), (9, "C"), (10, "D"), (12, "D"),
])
def test_passport_sppb_thresholds(sppb, expected):
    assert passport_from_sppb(sppb) == expected
    assert build_plan(make(sppb=sppb))["pasaporte"] == expected


@pytest.mark.parametrize("gait,expected", [(9.0, "B"), (7.6, "B"), (7.5, "C"), (6.1, "C"), (6.0, "D"), (4.0, "D")])
def test_passport_from_gait_assumption(gait, expected):
    assert passport_from_gait(gait) == expected
    plan = build_plan(make(sppb=None, gait_6m_s=gait))
    assert plan["pasaporte"] == expected
    assert "SUPUESTO" in plan["traza"][1]["resultado"]


def test_sppb_has_priority_over_gait():
    assert build_plan(make(sppb=11, gait_6m_s=9.0))["pasaporte"] == "D"


def test_missing_functional_data_raises():
    with pytest.raises(ValueError, match="SPPB"):
        build_plan(make(sppb=None, gait_6m_s=None))


@pytest.mark.parametrize("passport,components", [
    (2, ["fuerza", "equilibrio", "flexibilidad"]),
    (5, ["fuerza", "equilibrio", "marcha", "flexibilidad"]),
    (8, ["fuerza", "equilibrio", "marcha", "aerobico", "flexibilidad"]),
])
def test_components_by_passport(passport, components):
    assert build_plan(make(sppb=passport))["componentes"] == components


# ---------------------------------------------------------------- R3 riesgo de caídas

def test_no_fall_risk():
    plan = build_plan(make(sppb=8))
    assert plan["riesgo_caidas"] is False and plan["pasaporte_etiqueta"] == "C"


@pytest.mark.parametrize("kw", [
    {"falls_last_year": 2},
    {"falls_last_year": 1, "fall_needed_medical_attention": True},
    {"gait_6m_s": 8.0},
    {"tug_s": 25.0},
])
def test_fall_risk_criteria_mark_plus_on_c(kw):
    plan = build_plan(make(sppb=8, **kw))
    assert plan["riesgo_caidas"] is True
    assert plan["pasaporte_etiqueta"] == "C+"


def test_single_fall_without_attention_is_not_risk():
    assert build_plan(make(sppb=8, falls_last_year=1))["riesgo_caidas"] is False


def test_fall_risk_plus_on_b():
    assert build_plan(make(sppb=5, falls_last_year=3))["pasaporte_etiqueta"] == "B+"


@pytest.mark.parametrize("sppb,passport", [(2, "A"), (11, "D")])
def test_fall_risk_only_warns_on_a_and_d(sppb, passport):
    plan = build_plan(make(sppb=sppb, falls_last_year=3))
    assert plan["riesgo_caidas"] is True
    assert plan["pasaporte_etiqueta"] == passport
    assert any("Riesgo de caídas" in w for w in plan["advertencias"])


# ---------------------------------------------------------------- R1 contraindicaciones

def test_contraindication_blocks_plan():
    plan = build_plan(make(contraindications=["fractura_ultimo_mes"]))
    assert plan["status"] == "blocked"
    assert plan["sesiones"] == [] and plan["pasaporte"] is None
    assert [t["regla"] for t in plan["traza"]] == ["R1"]


def test_contraindication_blocks_even_without_functional_data():
    plan = build_plan(make(sppb=None, gait_6m_s=None, contraindications=["presion_no_controlada"]))
    assert plan["status"] == "blocked"


def test_unknown_contraindication_rejected():
    with pytest.raises(ValidationError):
        make(contraindications=["inventada"])


# ---------------------------------------------------------------- R4 / R5

def test_minutes_bounded_by_range_and_availability():
    assert build_plan(make(sppb=8, minutes_available=120))["minutos_por_sesion"] == 60
    assert build_plan(make(sppb=2, minutes_available=120))["minutos_por_sesion"] == 45
    assert build_plan(make(sppb=8, minutes_available=50))["minutos_por_sesion"] == 50


def test_minutes_below_minimum_warns():
    plan = build_plan(make(sppb=8, minutes_available=20))
    assert plan["minutos_por_sesion"] == 20
    assert any("bajo el mínimo" in w for w in plan["advertencias"])


def test_minutes_split_equally():
    plan = build_plan(make(sppb=8, minutes_available=50))
    assert plan["minutos_por_componente"] == 10.0


@pytest.mark.parametrize("days,expected", [(1, 1), (3, 3), (5, 5), (7, 5)])
def test_sessions_per_week(days, expected):
    plan = build_plan(make(sppb=8, days_available=days))
    assert plan["sesiones_por_semana"] == expected == len(plan["sesiones"])


# ---------------------------------------------------------------- R6 selección

def test_trace_has_all_rules_and_disclaimer():
    plan = build_plan(make(sppb=8))
    assert [t["regla"] for t in plan["traza"]] == ["R1", "R2", "R3", "R4", "R5", "R6"]
    assert plan["disclaimer"] == DISCLAIMER
    assert "No diagnostica" in DISCLAIMER


def test_exercises_match_passport_components():
    plan = build_plan(make(sppb=2))
    for ex_id in ids(plan):
        ex = catalog.BY_ID[ex_id]
        assert "A" in ex.pasaportes and ex.componente in plan["componentes"]


def test_pain_excludes_exercises():
    plan = build_plan(make(sppb=8, pains=["rodilla"]))
    for ex_id in ids(plan):
        assert "rodilla" not in catalog.BY_ID[ex_id].dolores_desaconsejan
    excluded = {e["id"] for e in plan["ejercicios_excluidos"]}
    assert {"F01", "F03"} <= excluded


def test_air_episode_excludes_outdoor():
    plan = build_plan(make(sppb=11, air_quality_episode=True))
    assert all(catalog.BY_ID[i].ubicacion == "interior" for i in ids(plan))
    assert any("aire" in w for w in plan["advertencias"])


def test_air_episode_without_outdoor_in_a_changes_nothing():
    a = build_plan(make(sppb=2))
    b = build_plan(make(sppb=2, air_quality_episode=True))
    assert ids(a) == ids(b)


# ---------------------------------------------------------------- determinismo

def test_same_profile_same_hash():
    p = make(sppb=8, pains=["espalda"])
    assert build_plan(p) == build_plan(Profile(**p.model_dump()))
    assert build_plan(p)["plan_hash"] == build_plan(p)["plan_hash"]


def test_hash_changes_with_profile_and_matches_content():
    a, b = build_plan(make(sppb=8)), build_plan(make(sppb=8, days_available=4))
    assert a["plan_hash"] != b["plan_hash"]
    assert compute_hash(a) == a["plan_hash"] and len(a["plan_hash"]) == 12


# ---------------------------------------------------------------- contrafactual

def test_apply_changes_does_not_mutate():
    p = make(sppb=8, pains=["rodilla"])
    snapshot = p.model_dump()
    new, applied = apply_changes(p, {"pains": [], "days_available": 2})
    assert p.model_dump() == snapshot
    assert new.pains == [] and new.days_available == 2
    assert applied == {"pains": [], "days_available": 2}


def test_apply_changes_ignores_invalid_and_unknown():
    p = make(sppb=8)
    new, applied = apply_changes(p, {"sppb": 99, "foo": 1, "days_available": "4"})
    assert applied == {"days_available": 4}
    assert new.sppb == 8


def test_what_if_does_not_mutate_and_reruns_rules():
    p = make(sppb=5, pains=["rodilla"])
    snapshot = p.model_dump()
    res = what_if(p, {"sppb": 8})
    assert p.model_dump() == snapshot
    assert res["before"] == build_plan(p)
    assert res["diff"]["pasaporte"] == {"antes": "B", "despues": "C", "cambio": True}


def test_what_if_days_diff():
    res = what_if(make(sppb=8, days_available=4), {"days_available": 2})
    assert res["diff"]["sesiones_por_semana"] == {"antes": 4, "despues": 2, "cambio": True}


def test_what_if_contraindication_changes_state():
    res = what_if(make(sppb=8), {"contraindications": ["cardiopatia_inestable"]})
    assert res["diff"]["estado"] == {"antes": "ok", "despues": "blocked", "cambio": True}
    assert res["diff"]["ejercicios_agregados"] == []


@pytest.mark.parametrize("pain", ["rodilla", "espalda", "hombro", "cadera"])
def test_removing_pain_only_changes_what_pain_caused(pain):
    """Quitar un dolor solo puede agregar ejercicios bloqueados por ese dolor."""
    with_pain = make(sppb=8, pains=[pain], days_available=5)
    res = what_if(with_pain, {"pains": []})
    d = res["diff"]
    blocked_by_pain = {e.id for e in catalog.CATALOG if pain in e.dolores_desaconsejan}
    assert set(d["ejercicios_agregados"]) <= blocked_by_pain
    for key in ("estado", "pasaporte", "riesgo_caidas", "sesiones_por_semana", "minutos_por_sesion"):
        assert d[key]["cambio"] is False
    # Las sesiones donde ningún ejercicio quedaba bloqueado son idénticas.
    for sb, sa in zip(res["before"]["sesiones"], res["after"]["sesiones"]):
        if not set(e["id"] for e in sa["ejercicios"]) & blocked_by_pain:
            assert sb == sa


def test_removing_one_of_two_pains_keeps_other_exclusions():
    res = what_if(make(sppb=8, pains=["rodilla", "hombro"]), {"pains": ["hombro"]})
    after_ids = ids(res["after"])
    assert not any("hombro" in catalog.BY_ID[i].dolores_desaconsejan for i in after_ids)
    assert set(res["diff"]["ejercicios_agregados"]) <= {
        e.id for e in catalog.CATALOG if "rodilla" in e.dolores_desaconsejan
    }


def test_full_pool_rotation_keeps_unaffected_sessions_stable():
    """Rotar sobre el pool completo: un bloqueo no desplaza la rotación de las demás sesiones."""
    a = build_plan(make(sppb=8, days_available=5))
    b = build_plan(make(sppb=8, days_available=5, pains=["hombro"]))
    for sa, sb in zip(a["sesiones"], b["sesiones"]):
        if not {"F05", "X02"} & {e["id"] for e in sa["ejercicios"]}:
            assert sa == sb


def test_diff_plans_identity():
    plan = build_plan(make(sppb=8))
    d = diff_plans(plan, plan)
    assert not d["ejercicios_agregados"] and not d["ejercicios_quitados"]
    assert all(not d[k]["cambio"] for k in ("estado", "pasaporte", "riesgo_caidas"))


def test_validate_fields_dedups_lists():
    assert validate_fields({"pains": ["rodilla", "rodilla"]}) == {"pains": ["rodilla"]}
