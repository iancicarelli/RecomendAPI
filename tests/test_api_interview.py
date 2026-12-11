from app.llm import LLMUnavailableError
from fakes import FakeLLM


def test_next_walks_the_tree(api):
    first = api.post("/api/next", json={"answers": {}}).json()
    assert first["status"] == "needs_answer"
    assert first["node"] == "root" and first["input_field"] == "contraindicacion"
    assert first["label"] == "Contraindicaciones"
    assert first["allowed_values"] == ["si", "no", "indeterminate"]
    assert "si" in first["value_hints"]

    second = api.post("/api/next", json={"answers": {"contraindicacion": "no"}}).json()
    assert second["input_field"] == "banda_sppb"
    assert len(second["path"]) == 1

    final = api.post(
        "/api/next",
        json={"answers": {
            "contraindicacion": "no",
            "banda_sppb": {"value": "4-6", "evidence": "saqué 5"},
            "riesgo_caidas": "si",
        }},
    ).json()
    assert final["status"] == "completed" and final["decision"] == "B+"
    assert final["path"][1]["evidence"] == "saqué 5"


def test_next_rejects_unknown_values_and_fields(api):
    response = api.post("/api/next", json={"answers": {"contraindicacion": "tal vez"}})
    assert response.status_code == 422
    assert "Valores permitidos" in response.json()["detail"]
    assert api.post("/api/next", json={"answers": {"edad": "70"}}).status_code == 422


def test_interpret_without_llm_is_503(api):
    api.use_llm(None)
    response = api.post("/api/interpret", json={"node_id": "root", "text": "no"})
    assert response.status_code == 503
    assert response.json()["detail"] == "No fue posible contactar al servicio de lenguaje"


def test_interpret_llm_down_is_503(api):
    api.use_llm(FakeLLM(LLMUnavailableError("timeout")))
    response = api.post("/api/interpret", json={"node_id": "root", "text": "no"})
    assert response.status_code == 503


def test_interpret_unknown_or_leaf_node_is_422(api):
    api.use_llm(FakeLLM())
    assert api.post("/api/interpret", json={"node_id": "nada", "text": "x"}).status_code == 422
    assert api.post("/api/interpret", json={"node_id": "contra_si", "text": "x"}).status_code == 422


def test_interpret_proposes_without_applying(api):
    llm = FakeLLM({"status": "need_clarification", "question": "¿Se refiere a este mes?"},
                  {"status": "determined", "value": "no", "evidence": "nada de eso"})
    api.use_llm(llm)
    first = api.post("/api/interpret", json={"node_id": "root", "text": "tuve algo"}).json()
    assert first["status"] == "need_clarification"
    second = api.post("/api/interpret", json={
        "node_id": "root", "text": "tuve algo",
        "clarifications": [{"question": first["question"], "answer": "no, nada de eso"}],
    }).json()
    assert (second["status"], second["value"]) == ("determined", "no")
    # Interpretar no avanza el árbol: la pregunta pendiente sigue siendo la raíz.
    assert api.post("/api/next", json={"answers": {}}).json()["node"] == "root"
