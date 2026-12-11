from pathlib import Path

from app.llm import LLMUnavailableError
from app.recommender import TREE_NOTICE, describe_path, recommend, tree_recommendation
from app.tree.engine import TreeEngine
from app.tree.validator import load_tree
from fakes import FakeLLM

from conftest import ROOT

V1 = load_tree(ROOT / "tree" / "vivifrail_sppb_v1.pmml")
MINI = TreeEngine.from_file(Path(__file__).parent / "fixtures" / "mini.pmml")

ANSWERS = {
    "contraindicacion": {"value": "no", "evidence": "ninguna de esas"},
    "banda_sppb": {"value": "4-6", "evidence": "me salió 5"},
    "riesgo_caidas": {"value": "si", "evidence": "me caí dos veces"},
}
RESULT = V1.traverse(
    {k: v["value"] for k, v in ANSWERS.items()}, {k: v["evidence"] for k, v in ANSWERS.items()}
)


# ------------------------------------------------------------- recomendador
def test_describe_path_has_labels_meanings_and_evidence():
    text = describe_path(V1, RESULT)
    assert "- Puntaje SPPB: 4-6 (SPPB de 4 a 6 puntos). La persona dijo: «me salió 5»" in text
    assert "- Riesgo de caídas: si (Cumple al menos un criterio" in text
    assert text.endswith("Resultado: B+")


def test_tree_recommendation_without_llm():
    text, source, fidelity = recommend(None, V1, RESULT)
    assert source == "arbol" and fidelity is None
    assert text.startswith(TREE_NOTICE)
    assert "Resultado: B+." in text
    assert RESULT["description"] in text
    assert "- Contraindicaciones: no (No presenta ninguna de esas condiciones)" in text


def test_llm_narrates_from_the_tree():
    llm = FakeLLM("  Su resultado es B+. Le recomendamos…  ")
    text, source, fidelity = recommend(llm, V1, RESULT)
    assert (text, source) == ("Su resultado es B+. Le recomendamos…", "llm")
    assert fidelity == {"ok": True, "problems": []}
    prompt = llm.prompts[0]
    assert "{{" not in prompt
    assert V1.domain in prompt
    assert describe_path(V1, RESULT) in prompt
    assert "Decisión del árbol: B+" in prompt
    assert RESULT["description"] in prompt


def test_llm_failure_or_empty_falls_back_to_tree():
    for output in (LLMUnavailableError("caído"), "   "):
        text, source, fidelity = recommend(FakeLLM(output), V1, RESULT)
        assert source == "arbol" and text.startswith(TREE_NOTICE) and fidelity is None


def test_unfaithful_narration_falls_back_to_tree():
    cases = {
        "Su resultado es B. Puede hacer los ejercicios sin apoyo.": "decisiones que el árbol no entregó: B",
        "Su resultado es B+. Camine 90 minutos al día.": "números que no vienen del árbol: 90",
        "Le recomendamos ejercicios con supervisión.": "no menciona la decisión: B+",
    }
    for narration, problem in cases.items():
        text, source, fidelity = recommend(FakeLLM(narration), V1, RESULT)
        assert source == "arbol" and text.startswith(TREE_NOTICE)
        assert fidelity["ok"] is False
        assert any(problem in p for p in fidelity["problems"]), fidelity


def test_numbers_from_domain_and_description_are_faithful():
    # Lección 3: los hechos incluyen todo lo que recibió el LLM, también el dominio.
    narration = "Para personas de 60 años o más, su resultado es B+: de 45 a 60 minutos, hasta 5 sesiones."
    text, source, fidelity = recommend(FakeLLM(narration), V1, RESULT)
    assert (text, source) == (narration, "llm") and fidelity["ok"]


def test_no_decision_does_not_call_the_llm():
    result = MINI.traverse({"color": "rojo", "talla": "indeterminate"})
    llm = FakeLLM()
    text, source, fidelity = recommend(llm, MINI, result)
    assert source == "arbol" and llm.prompts == [] and fidelity is None
    assert "No fue posible llegar a una recomendación" in text
    assert "no se pudo determinar" in tree_recommendation(MINI, result)


# ---------------------------------------------------------------------- API
def test_recommend_without_llm_saves_traceable_session(api):
    api.use_llm(None)
    body = {
        "answers": ANSWERS,
        "conversation": [{"role": "persona", "text": "me salió 5"}],
        "input_modalities": {"banda_sppb": "speech"},
    }
    data = api.post("/api/recommend", json=body).json()
    assert data["recommendation_source"] == "arbol"
    assert data["result"]["decision"] == "B+"
    assert data["recommendation"].startswith(TREE_NOTICE)

    session = api.store.load(data["session_id"])
    assert set(session) >= {
        "timestamp", "tree", "answers", "decision", "conversation", "recommendation",
        "recommendation_source", "recommendation_fidelity", "counterfactuals", "what_if", "input", "llm", "session_id",
    }
    assert session["tree"]["file"] == "vivifrail_sppb_v1.pmml"
    assert session["tree"]["fingerprint"] == V1.fingerprint
    assert (session["tree"]["levels"], session["tree"]["leaves"]) == (3, 15)
    assert session["answers"]["path"][2]["evidence"] == "me caí dos veces"
    assert session["decision"]["decision"] == "B+"
    assert session["input"] == {"contraindicacion": "text", "banda_sppb": "speech", "riesgo_caidas": "text"}
    assert session["llm"] == {"provider": "openrouter", "model": None}
    assert session["conversation"] == body["conversation"]


def test_recommend_with_llm(api):
    api.use_llm(FakeLLM("Su resultado es B+."))
    data = api.post("/api/recommend", json={"answers": ANSWERS}).json()
    assert (data["recommendation"], data["recommendation_source"]) == ("Su resultado es B+.", "llm")
    assert data["recommendation_fidelity"]["ok"] is True
    session = api.store.load(data["session_id"])
    assert session["llm"]["model"] == "modelo-falso"
    assert session["recommendation_fidelity"]["ok"] is True


def test_recommend_unfaithful_llm_uses_tree_and_is_traced(api):
    api.use_llm(FakeLLM("Su resultado es A."))
    data = api.post("/api/recommend", json={"answers": ANSWERS}).json()
    assert data["recommendation_source"] == "arbol"
    assert data["recommendation"].startswith(TREE_NOTICE)
    assert data["recommendation_fidelity"]["ok"] is False
    session = api.store.load(data["session_id"])
    assert session["recommendation_source"] == "arbol"
    assert session["recommendation_fidelity"] == data["recommendation_fidelity"]


def test_recommend_llm_down_still_answers(api):
    api.use_llm(FakeLLM(LLMUnavailableError("503")))
    response = api.post("/api/recommend", json={"answers": ANSWERS})
    assert response.status_code == 200
    assert response.json()["recommendation_source"] == "arbol"


def test_recommend_rejects_incomplete_or_injected_answers(api):
    api.use_llm(None)
    response = api.post("/api/recommend", json={"answers": {"contraindicacion": "no"}})
    assert response.status_code == 422
    assert response.json()["detail"]["pending_node"]["input_field"] == "banda_sppb"
    # El cliente no puede inyectar la decisión: el campo objetivo no se pregunta.
    injected = {**ANSWERS, "pasaporte": "D"}
    assert api.post("/api/recommend", json={"answers": injected}).status_code == 422
    bad_modality = {"answers": ANSWERS, "input_modalities": {"banda_sppb": "telepatia"}}
    assert api.post("/api/recommend", json=bad_modality).status_code == 422
