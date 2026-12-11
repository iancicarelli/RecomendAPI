import pytest

from app.counterfactual import (
    extract_whatif,
    sensitivity,
    unclear_example,
    validate_extraction,
    what_if,
)
from app.llm import LLMUnavailableError
from app.tree.validator import load_tree
from fakes import FakeLLM

from conftest import ROOT

V1 = load_tree(ROOT / "tree" / "vivifrail_sppb_v1.pmml")
V2 = load_tree(ROOT / "tree" / "vivifrail_cribado_v2.pmml")

ANSWERS = {"contraindicacion": "no", "banda_sppb": "4-6", "riesgo_caidas": "si"}
EVIDENCE = {"banda_sppb": "me salió 5", "riesgo_caidas": "me caí dos veces este año"}
QUESTION = "¿y si no me hubiera caído?"


def _row(rows, field):
    return next(r for r in rows if r["input_field"] == field)


# -------------------------------------------------------------- sensibilidad
def test_sensitivity_covers_every_answer_and_unknown():
    rows = sensitivity(V1, ANSWERS)
    assert [r["input_field"] for r in rows] == ["contraindicacion", "banda_sppb", "riesgo_caidas"]
    falls = {a["value"]: a["decision"] for a in _row(rows, "riesgo_caidas")["alternatives"]}
    assert falls == {"no": "B", "indeterminate": "B+"}
    sppb = {a["value"]: a["decision"] for a in _row(rows, "banda_sppb")["alternatives"]}
    assert sppb == {"0-3": "A", "7-9": "C+", "10-12": "D", "indeterminate": "evaluacion_pendiente"}
    contra = {a["value"]: a["decision"] for a in _row(rows, "contraindicacion")["alternatives"]}
    assert contra == {"si": "derivar_evaluacion_medica", "indeterminate": "verificar_contraindicaciones"}


def test_sensitivity_reports_a_question_the_new_branch_needs():
    rows = sensitivity(V2, ANSWERS)
    unknown = next(a for a in _row(rows, "banda_sppb")["alternatives"] if a["value"] == "indeterminate")
    assert unknown["status"] == "needs_answer"
    assert unknown["pending_field"] == "marcha_6m"


# ---------------------------------------------------------------- extracción
def test_extract_gets_what_the_person_said():
    llm = FakeLLM({"status": "changes", "changes": {"riesgo_caidas": "no"}})
    out = extract_whatif(llm, V1, ANSWERS, EVIDENCE, QUESTION)
    assert out["status"] == "proposed"
    assert out["changes"] == {"riesgo_caidas": "no"}
    assert out["proposed"][0]["from"] == "si" and out["proposed"][0]["to"] == "no"
    prompt = llm.prompts[0]
    assert "{{" not in prompt
    assert "«me caí dos veces este año»" in prompt            # la evidencia, no solo el valor
    assert "no mencionó cuentan como ausentes" in prompt
    assert "«¿y si no me hubiera caído?»" in prompt
    assert "- marcha_6m" not in prompt                        # v1 no tiene ese campo


def test_same_as_current_has_its_own_message():
    llm = FakeLLM({"status": "changes", "changes": {"riesgo_caidas": "si"}})
    out = extract_whatif(llm, V1, ANSWERS, EVIDENCE, "¿y si me hubiera caído dos veces?")
    assert out["status"] == "same_as_current"
    assert out["same_as_current"] == ["riesgo_caidas"]
    assert "ya coincide" in out["message"] and "riesgo de caídas" in out["message"]
    assert "No entendí" not in out["message"]


def test_validate_separates_real_and_same_changes():
    data = {"status": "changes", "changes": {"riesgo_caidas": "no", "banda_sppb": "4-6", "edad": "70"}}
    assert validate_extraction(data, V1, ANSWERS) == ("proposed", {"riesgo_caidas": "no"}, ["banda_sppb"])


@pytest.mark.parametrize(
    "output,status",
    [
        ("no es JSON", "unclear"),
        ({"status": "unclear"}, "unclear"),
        ({"status": "changes", "changes": {"riesgo_caidas": "quizas"}}, "unclear"),
        ({"status": "out_of_scope"}, "out_of_scope"),
    ],
)
def test_unclear_and_out_of_scope(output, status):
    out = extract_whatif(FakeLLM(output), V1, ANSWERS, EVIDENCE, "¿y si…?")
    assert out["status"] == status
    if status == "unclear":
        assert out["message"].startswith("No entendí")
        assert "¿y si cambiara mi respuesta sobre contraindicaciones?" in out["message"]


def test_unclear_example_comes_from_the_tree():
    first = V2.traverse({})
    assert unclear_example(V2, first) == "¿y si cambiara mi respuesta sobre contraindicaciones?"


# ------------------------------------------------------------------- what-if
def test_without_falls_b_plus_becomes_b_with_llm_narration():
    llm = FakeLLM("Es una hipótesis. Hoy su resultado es B+; sin caídas sería B.")
    out = what_if(llm, V1, ANSWERS, EVIDENCE, {"riesgo_caidas": "no"}, QUESTION)
    assert (out["before"]["decision"], out["after"]["decision"]) == ("B+", "B")
    assert out["comparison"]["changed"] is True
    assert out["comparison"]["differences"] == [{"input_field": "riesgo_caidas", "from": "si", "to": "no"}]
    assert out["source"] == "llm" and out["fidelity"]["ok"]
    assert "Decisión del árbol con los cambios: B" in llm.prompts[0]


@pytest.mark.parametrize(
    "narration",
    ["Sin caídas su resultado sería C.", "Sería B. Camine 30 minutos al día."],
    ids=["decision-ajena", "numero-inventado"],
)
def test_unfaithful_narration_falls_back_to_template(narration):
    out = what_if(FakeLLM(narration), V1, ANSWERS, EVIDENCE, {"riesgo_caidas": "no"}, QUESTION)
    assert out["source"] == "plantilla"
    assert not out["fidelity"]["ok"]
    assert "el resultado sería B." in out["narration"]
    assert "en lugar de «si»" in out["narration"]


def test_faithful_narration_citing_the_domain_is_accepted():
    narration = "Para personas de 60 años o más, sin caídas su resultado pasaría de B+ a B."
    out = what_if(FakeLLM(narration), V1, ANSWERS, EVIDENCE, {"riesgo_caidas": "no"}, QUESTION)
    assert out["source"] == "llm" and out["narration"] == narration


def test_template_without_llm_or_when_llm_fails():
    for llm in (None, FakeLLM(LLMUnavailableError("caído"))):
        out = what_if(llm, V1, ANSWERS, EVIDENCE, {"riesgo_caidas": "no"}, QUESTION)
        assert out["source"] == "plantilla"
        assert out["narration"].startswith("Esto es una hipótesis")


def test_unchanged_decision_template():
    answers = {"contraindicacion": "no", "banda_sppb": "10-12", "riesgo_caidas": "si"}
    out = what_if(None, V1, answers, {}, {"riesgo_caidas": "no"}, QUESTION)
    assert out["comparison"]["changed"] is False
    assert "seguiría siendo D" in out["narration"]


def test_new_branch_asks_for_the_missing_answer():
    out = what_if(FakeLLM(), V2, ANSWERS, EVIDENCE, {"banda_sppb": "indeterminate"}, "¿y si no supiera mi SPPB?")
    assert out["needs_answer"]["input_field"] == "marcha_6m"
    assert out["narration"] is None
    out = what_if(None, V2, ANSWERS, EVIDENCE, {"banda_sppb": "indeterminate", "marcha_6m": "intermedia"}, "")
    assert out["after"]["decision"] == "C+"      # sigue con riesgo de caídas = si
