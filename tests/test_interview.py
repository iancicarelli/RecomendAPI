import pytest

from app.interview import NOT_INTERPRETED, fallback_question, interpret
from app.llm import LLMUnavailableError
from app.tree.validator import load_tree
from fakes import FakeLLM

from conftest import ROOT

V1 = load_tree(ROOT / "tree" / "vivifrail_sppb_v1.pmml")
FALLS_NODE = "sppb_4_6"
OPTIONS_FALLS = "¿Podría responderlo de otra forma? Las opciones son: si, no, no lo sabe."


def run(llm, text="respuesta", clarifications=None, node=FALLS_NODE, max_clarifications=2):
    return interpret(llm, V1, node, text, clarifications, max_clarifications=max_clarifications)


def test_determined_value():
    llm = FakeLLM({"status": "determined", "value": "si", "evidence": "me caí dos veces"})
    result = run(llm, "me caí dos veces este año")
    assert result["status"] == "determined"
    assert (result["value"], result["evidence"]) == ("si", "me caí dos veces")
    assert result["node"] == FALLS_NODE and result["input_field"] == "riesgo_caidas"
    assert result["value_hint"].startswith("Cumple al menos un criterio")
    assert len(llm.prompts) == 1


def test_fenced_json_and_missing_evidence_uses_person_text():
    llm = FakeLLM('```json\n{"status": "determined", "value": "no"}\n```')
    result = run(llm, "nunca me he caído")
    assert (result["value"], result["evidence"]) == ("no", "nunca me he caído")


def test_indeterminate_and_determined_unknown():
    result = run(FakeLLM({"status": "indeterminate", "value": "indeterminate", "evidence": "no sé"}))
    assert (result["status"], result["value"]) == ("indeterminate", "indeterminate")
    result = run(FakeLLM({"status": "determined", "value": "indeterminate", "evidence": "no recuerdo"}))
    assert result["status"] == "indeterminate"


def test_llm_asks_for_clarification():
    llm = FakeLLM({"status": "need_clarification", "question": "¿Cuántas veces se cayó?"})
    result = run(llm)
    assert result == {"status": "need_clarification", "question": "¿Cuántas veces se cayó?",
                      "node": FALLS_NODE, "input_field": "riesgo_caidas"}
    assert len(llm.prompts) == 1


@pytest.mark.parametrize(
    "bad_output",
    [
        "esto no es JSON",
        {"status": "determined", "value": "quizas"},
        {"status": "otro_estado", "value": "si"},
        {"status": "need_clarification", "question": "  "},
        ["si"],
    ],
    ids=["json-roto", "valor-no-permitido", "estado-desconocido", "pregunta-vacia", "no-objeto"],
)
def test_invalid_output_counts_as_a_clarification(bad_output):
    llm = FakeLLM(bad_output, {"question": "¿Podría contarme un poco más?"})
    result = run(llm)
    assert result["status"] == "need_clarification"
    assert result["question"] == "¿Podría contarme un poco más?"
    assert len(llm.prompts) == 2
    assert "pregunta de aclaración" in llm.prompts[1].lower()


def test_invalid_clarification_uses_question_from_tree():
    llm = FakeLLM("roto", "también roto")
    result = run(llm)
    assert result["question"] == OPTIONS_FALLS
    assert fallback_question(["0-3", "4-6", "indeterminate"]).endswith("0-3, 4-6, no lo sabe.")


def test_exhausted_clarifications_give_indeterminate():
    previous = [{"question": "¿a?", "answer": "b"}, {"question": "¿c?", "answer": "d"}]
    for output in ("roto", {"status": "need_clarification", "question": "¿otra?"}):
        llm = FakeLLM(output)
        result = run(llm, clarifications=previous)
        assert result["status"] == "indeterminate"
        assert result["value"] == "indeterminate"
        assert result["evidence"] == NOT_INTERPRETED
        assert len(llm.prompts) == 1


def test_valid_answer_is_accepted_even_at_the_limit():
    previous = [{"question": "¿a?", "answer": "b"}, {"question": "¿c?", "answer": "sí, dos veces"}]
    result = run(FakeLLM({"status": "determined", "value": "si"}), clarifications=previous)
    assert result["status"] == "determined"
    assert result["evidence"] == "respuesta / b / sí, dos veces"


def test_prompt_has_tree_content_and_transcription_rule():
    llm = FakeLLM({"status": "determined", "value": "4-6"})
    run(llm, "es 12", clarifications=[{"question": "¿Seguro?", "answer": "cinco"}], node="contra_no")
    prompt = llm.prompts[0]
    assert "{{" not in prompt
    assert V1.domain in prompt
    assert V1.nodes["contra_no"].question in prompt          # la pregunta de su propio nodo
    assert "- 4-6: SPPB de 4 a 6 puntos" in prompt
    assert "«es 12»" in prompt and "«¿Seguro?»" in prompt and "«cinco»" in prompt
    assert "errores pequeños de transcripción" in prompt
    assert "JSON" in llm.systems[0]


def test_llm_failure_propagates():
    with pytest.raises(LLMUnavailableError):
        run(FakeLLM(LLMUnavailableError("caído")))
