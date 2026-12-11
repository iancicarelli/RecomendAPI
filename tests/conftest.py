import os
import sys
from pathlib import Path

import pytest

# Las pruebas nunca usan claves reales ni la red. Las variables de entorno tienen
# prioridad sobre .env, así que se fijan vacías antes de cargar la configuración.
for _name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY"):
    os.environ[_name] = ""
os.environ["LLM_PROVIDER"] = "openrouter"
os.environ["PMML_FILE"] = "tree/vivifrail_sppb_v1.pmml"
os.environ["COUNTERFACTUALS"] = "on"
os.environ["MAX_CLARIFICATIONS"] = "2"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture
def api(tmp_path):
    """Cliente de la API con las sesiones en una carpeta temporal.

    `api.use_llm(fake)` reemplaza el LLM; `api.store` da acceso a las sesiones.
    """
    from fastapi.testclient import TestClient

    from app import main
    from app.sessions import SessionStore

    store = SessionStore(tmp_path / "sessions")
    main.app.dependency_overrides[main.get_store] = lambda: store
    client = TestClient(main.app)
    client.store = store
    client.use_llm = lambda llm: main.app.dependency_overrides.__setitem__(main.get_llm, lambda: llm)
    yield client
    main.app.dependency_overrides.clear()
