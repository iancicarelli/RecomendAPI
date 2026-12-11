from fastapi.testclient import TestClient

from app.main import app


def test_meta_reports_tree_and_llm_without_key():
    data = TestClient(app).get("/api/meta").json()
    assert data["tree"]["file"] == "vivifrail_sppb_v1.pmml"
    assert (data["tree"]["levels"], data["tree"]["leaves"]) == (3, 15)
    assert len(data["tree"]["fingerprint"]) == 64
    assert data["llm"] == {"provider": "openrouter", "model": data["llm"]["model"], "available": False}
    assert data["counterfactuals"] is True


def test_index_is_served():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "Prototipo exploratorio" in response.text
