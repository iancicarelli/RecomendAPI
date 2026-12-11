from app import main
from app.config import load_settings
from fakes import FakeLLM

ANSWERS = {
    "contraindicacion": "no",
    "banda_sppb": "4-6",
    "riesgo_caidas": {"value": "si", "evidence": "me caí dos veces"},
}


def use_settings(**env):
    settings = load_settings(environ=env, env_file=None)
    main.app.dependency_overrides[main.get_settings] = lambda: settings


def start_session(api):
    api.use_llm(None)
    data = api.post("/api/recommend", json={"answers": ANSWERS}).json()
    return data


def test_recommend_includes_sensitivity_and_records_it(api):
    data = start_session(api)
    falls = next(r for r in data["sensitivity"] if r["input_field"] == "riesgo_caidas")
    assert {a["value"]: a["decision"] for a in falls["alternatives"]}["no"] == "B"
    session = api.store.load(data["session_id"])
    assert session["counterfactuals"]["sensitivity"] == data["sensitivity"]


def test_extract_needs_llm_and_proposes(api):
    api.use_llm(None)
    assert api.post("/api/whatif/extract", json={"answers": ANSWERS, "text": "¿y si no?"}).status_code == 503
    api.use_llm(FakeLLM({"status": "changes", "changes": {"riesgo_caidas": "no"}}))
    out = api.post("/api/whatif/extract", json={"answers": ANSWERS, "text": "¿y si no me hubiera caído?"}).json()
    assert out["status"] == "proposed" and out["changes"] == {"riesgo_caidas": "no"}


def test_whatif_is_recorded_in_the_session_up_to_the_limit(api):
    use_settings(MAX_WHAT_IF="1")
    session_id = start_session(api)["session_id"]
    body = {"answers": ANSWERS, "changes": {"riesgo_caidas": "no"},
            "text": "¿y si no me hubiera caído?", "session_id": session_id}
    out = api.post("/api/whatif", json=body).json()
    assert (out["before"]["decision"], out["after"]["decision"]) == ("B+", "B")
    assert out["source"] == "plantilla"
    recorded = api.store.load(session_id)["what_if"]
    assert len(recorded) == 1 and recorded[0]["decision_after"] == "B"
    assert api.post("/api/whatif", json=body).status_code == 429


def test_whatif_rejects_bad_changes_and_sessions(api):
    api.use_llm(None)
    bad = {"answers": ANSWERS, "changes": {"riesgo_caidas": "quizas"}}
    assert api.post("/api/whatif", json=bad).status_code == 422
    assert api.post("/api/whatif", json={"answers": ANSWERS, "changes": {}}).status_code == 422
    missing = {"answers": ANSWERS, "changes": {"riesgo_caidas": "no"}, "session_id": "abc123"}
    assert api.post("/api/whatif", json=missing).status_code == 404
    invalid = {**missing, "session_id": "../etc"}
    assert api.post("/api/whatif", json=invalid).status_code == 422


def test_counterfactuals_off(api):
    use_settings(COUNTERFACTUALS="off")
    data = start_session(api)
    assert "sensitivity" not in data
    assert api.store.load(data["session_id"])["counterfactuals"] is None
    body = {"answers": ANSWERS, "changes": {"riesgo_caidas": "no"}}
    assert api.post("/api/whatif", json=body).status_code == 404
    assert api.post("/api/whatif/extract", json={"answers": ANSWERS, "text": "x"}).status_code == 404
