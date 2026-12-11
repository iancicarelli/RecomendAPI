import os
import sys
from pathlib import Path

# Las pruebas nunca usan claves reales ni la red. Las variables de entorno tienen
# prioridad sobre .env, así que se fijan vacías antes de cargar la configuración.
for _name in ("OPENROUTER_API_KEY", "GEMINI_API_KEY"):
    os.environ[_name] = ""
os.environ["LLM_PROVIDER"] = "openrouter"
os.environ["PMML_FILE"] = "tree/vivifrail_sppb_v1.pmml"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
