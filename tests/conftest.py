import os
import sys
from pathlib import Path

# Los tests nunca usan una clave real ni la red: se fija una clave vacía antes de cargar .env.
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
