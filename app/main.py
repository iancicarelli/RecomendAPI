"""API de RecomendAPI (rama develop). El árbol PMML decide; el LLM interpreta y redacta.

En construcción: las rutas de la entrevista llegan en los hitos D3 a D7.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .config import Settings, load_settings
from .llm import LLMClient, create_llm
from .tree import TreeEngine, load_tree

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="RecomendAPI",
    description="Prototipo exploratorio: un árbol PMML de Vivifrail decide y un LLM interpreta y redacta.",
    version="0.2.0-dev",
)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


@lru_cache(maxsize=1)
def get_tree() -> TreeEngine:
    """Árbol activo, validado al cargarlo (falla con todos sus errores)."""
    return load_tree(get_settings().pmml_file)


@lru_cache(maxsize=1)
def get_llm() -> LLMClient | None:
    """Cliente del proveedor configurado, o None si no hay clave."""
    return create_llm(get_settings())


@app.get("/api/meta")
def meta():
    settings = get_settings()
    return {
        "tree": get_tree().summary(),
        "llm": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "available": get_llm() is not None,
        },
        "speech": {"available": False},
        "counterfactuals": settings.counterfactuals,
    }


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
