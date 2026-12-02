import json

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.counterfactual import what_if
from app.main import app
from app.models import DEFAULT_PROFILE, Profile
from app.rules import build_plan

client = TestClient(app)
PROFILE = dict(DEFAULT_PROFILE)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Por defecto ningún test llama a Gemini."""
    monkeypatch.setenv("GEMINI_API_KEY", "")


def fake_generate(response):
    calls = []

    def _gen(prompt, json_mode=False):
        calls.append({"prompt": prompt, "json_mode": json_mode})
        return response

    _gen.calls = calls
    return _gen


# ---------------------------------------------------------------- generate

def test_generate_without_key_returns_none():
    assert llm.generate("hola") is None


def test_generate_handles_sdk_failure(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-falsa")
    import google.genai as genai

    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("sin red")

    monkeypatch.setattr(genai, "Client", Boom)
    assert llm.generate("hola") is None


# ---------------------------------------------------------------- extracción

def test_extract_without_key_is_empty():
    assert llm.extract_changes("Tengo 80 años") == {}


def test_extract_valid(monkeypatch):
    gen = fake_generate(json.dumps({"age": 80, "pains": ["espalda"], "days_available": "4"}))
    monkeypatch.setattr(llm, "generate", gen)
    assert llm.extract_changes("Tengo 80 años, me duele la espalda, puedo 4 días") == {
        "age": 80, "pains": ["espalda"], "days_available": 4,
    }
    assert gen.calls[0]["json_mode"] is True


def test_extract_discards_invalid_and_unknown(monkeypatch):
    monkeypatch.setattr(llm, "generate", fake_generate(json.dumps({
        "age": 30, "sppb": 15, "pains": ["pie"], "diagnostico": "x", "falls_last_year": 2,
    })))
    assert llm.extract_changes("texto") == {"falls_last_year": 2}


@pytest.mark.parametrize("raw", ["no es json", "[1, 2]", "", None])
def test_extract_bad_output_is_empty(monkeypatch, raw):
    monkeypatch.setattr(llm, "generate", fake_generate(raw))
    assert llm.extract_changes("texto") == {}


def test_extract_strips_code_fence(monkeypatch):
    monkeypatch.setattr(llm, "generate", fake_generate('```json\n{"sppb": 5}\n```'))
    assert llm.extract_changes("texto") == {"sppb": 5}


# ---------------------------------------------------------------- fidelidad / explicación

def plan():
    return build_plan(Profile(**PROFILE))


def test_template_is_faithful():
    p = plan()
    assert llm.is_faithful(llm.template_explanation(p), p)
    r = what_if(Profile(**PROFILE), {"pains": []})
    assert llm.is_faithful(llm.template_explanation(r), r)


def test_unfaithful_unknown_exercise():
    p = plan()
    # F06 está excluida por dolor de rodilla: aparece en el resultado, así que mencionarla es fiel.
    assert llm.is_faithful("Se excluyó Media sentadilla con apoyo.", p)
    # En pasaporte A no hay aeróbico: A01 no está en el resultado.
    p_a = build_plan(Profile(**{**PROFILE, "sppb": 2, "pains": []}))
    assert not llm.is_faithful("Haga caminata rápida al aire libre.", p_a)
    assert not llm.is_faithful("Incluye A01.", p_a)


def test_unfaithful_invented_number():
    p = plan()
    assert llm.is_faithful("Tendrá 3 sesiones de 50 minutos.", p)
    assert not llm.is_faithful("Tendrá 4 sesiones de 90 minutos.", p)


def test_explain_uses_faithful_llm(monkeypatch):
    p = plan()
    monkeypatch.setattr(llm, "generate", fake_generate("Su pasaporte es C con 3 sesiones de 50 minutos."))
    out = llm.explain(p)
    assert out["fuente"] == "llm"


def test_explain_falls_back_on_unfaithful(monkeypatch):
    p = plan()
    monkeypatch.setattr(llm, "generate", fake_generate("Haga 7 sesiones de 120 minutos."))
    out = llm.explain(p)
    assert out == {"texto": llm.template_explanation(p), "fuente": "plantilla"}


def test_explain_without_key_uses_template():
    p = plan()
    assert llm.explain(p)["fuente"] == "plantilla"


def test_blocked_template():
    p = build_plan(Profile(**{**PROFILE, "contraindications": ["fractura_ultimo_mes"]}))
    assert "contraindicación" in llm.template_explanation(p)


# ---------------------------------------------------------------- API

def test_meta():
    r = client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert "fractura_ultimo_mes" in body["contraindicaciones"]
    assert body["campos"]["sppb"]["le"] == 12
    assert body["llm"]["habilitado"] is False


def test_api_plan_ok():
    r = client.post("/api/plan", json=PROFILE)
    assert r.status_code == 200
    assert r.json()["plan_hash"] == plan()["plan_hash"]


def test_api_plan_missing_functional_data_422():
    r = client.post("/api/plan", json={**PROFILE, "sppb": None, "gait_6m_s": None})
    assert r.status_code == 422
    assert "SPPB" in r.json()["detail"]


@pytest.mark.parametrize("bad", [{"age": 40}, {"sppb": 13}, {"pains": ["pie"]}, {"extra": 1}, {"days_available": 0}])
def test_api_plan_invalid_422(bad):
    assert client.post("/api/plan", json={**PROFILE, **bad}).status_code == 422


def test_api_whatif():
    r = client.post("/api/whatif", json={"profile": PROFILE, "changes": {"days_available": 2, "basura": 1}})
    assert r.status_code == 200
    body = r.json()
    assert body["applied_changes"] == {"days_available": 2}
    assert body["diff"]["sesiones_por_semana"]["despues"] == 2


def test_api_whatif_422_when_no_functional_data():
    prof = {**PROFILE, "sppb": None, "gait_6m_s": None}
    assert client.post("/api/whatif", json={"profile": prof, "changes": {}}).status_code == 422


def test_api_extract_without_key():
    r = client.post("/api/extract", json={"text": "Tengo 80 años"})
    assert r.status_code == 200
    assert r.json()["proposed_changes"] == {}
    assert r.json()["llm_habilitado"] is False


def test_api_extract_does_not_apply(monkeypatch):
    monkeypatch.setattr(llm, "generate", fake_generate('{"sppb": 3}'))
    r = client.post("/api/extract", json={"text": "SPPB 3"})
    assert r.json()["proposed_changes"] == {"sppb": 3}
    # El plan sigue dependiendo solo del perfil enviado.
    assert client.post("/api/plan", json=PROFILE).json()["pasaporte"] == "C"


def test_api_extract_empty_text_422():
    assert client.post("/api/extract", json={"text": ""}).status_code == 422


def test_api_explain_plan_and_whatif():
    r = client.post("/api/explain", json={"profile": PROFILE})
    assert r.status_code == 200 and r.json()["explicacion"]["fuente"] == "plantilla"
    r = client.post("/api/explain", json={"profile": PROFILE, "changes": {"pains": []}})
    assert "diff" in r.json()["resultado"]


def test_index_served():
    r = client.get("/")
    assert r.status_code == 200 and "Prototipo exploratorio" in r.text
