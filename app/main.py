"""API de RecomendAPI (rama develop). El árbol PMML decide; el LLM interpreta y redacta.

La API no guarda el estado de la entrevista: el cliente envía las respuestas
confirmadas y el servidor vuelve a recorrer el árbol en cada llamada.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import interview, recommender
from .config import Settings, load_settings
from .llm import LLMClient, LLMUnavailableError, create_llm
from .sessions import SessionStore, build_record
from .tree import TreeEngine, load_tree
from .tree.engine import INVALID_VALUE, NEEDS_ANSWER

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
LLM_DOWN = "No fue posible contactar al servicio de lenguaje"

app = FastAPI(
    title="RecomendAPI",
    description="Prototipo exploratorio: un árbol PMML de Vivifrail decide y un LLM interpreta y redacta.",
    version="0.2.0-dev",
)


# ------------------------------------------------------------- dependencias
@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


@lru_cache(maxsize=1)
def _tree() -> TreeEngine:
    return load_tree(get_settings().pmml_file)


def get_tree() -> TreeEngine:
    """Árbol activo, validado al cargarlo (falla con todos sus errores)."""
    return _tree()


@lru_cache(maxsize=1)
def _llm() -> LLMClient | None:
    return create_llm(get_settings())


def get_llm() -> LLMClient | None:
    """Cliente del proveedor configurado, o None si no hay clave."""
    return _llm()


def get_store() -> SessionStore:
    return SessionStore()


@app.exception_handler(LLMUnavailableError)
async def llm_unavailable(_: Request, exc: LLMUnavailableError):
    return JSONResponse(status_code=503, content={"detail": LLM_DOWN})


# ------------------------------------------------------------------ modelos
class AnswerIn(BaseModel):
    value: str = Field(min_length=1, max_length=100)
    evidence: str | None = Field(default=None, max_length=2000)


Answers = dict[str, str | AnswerIn]


class NextRequest(BaseModel):
    answers: Answers = Field(default_factory=dict)


class Clarification(BaseModel):
    question: str = Field(max_length=1000)
    answer: str = Field(max_length=2000)


class InterpretRequest(BaseModel):
    node_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)
    clarifications: list[Clarification] = Field(default_factory=list, max_length=10)


class RecommendRequest(BaseModel):
    answers: Answers = Field(default_factory=dict)
    conversation: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    input_modalities: dict[str, Literal["text", "speech"]] = Field(default_factory=dict)


# ---------------------------------------------------------------- utilidades
def split_answers(engine: TreeEngine, answers: Answers) -> tuple[dict[str, str], dict[str, str]]:
    """Separa valores y evidencias, y rechaza campos o valores que el árbol no conoce (422)."""
    fields = engine.get_fields_info()
    values: dict[str, str] = {}
    evidence: dict[str, str] = {}
    for name, answer in answers.items():
        if name not in fields:
            raise HTTPException(422, f"El árbol no pregunta por el campo '{name}'")
        value = answer if isinstance(answer, str) else answer.value
        if value not in fields[name]["allowed_values"]:
            raise HTTPException(
                422,
                f"'{value}' no es un valor permitido para '{name}'. "
                f"Valores permitidos: {', '.join(fields[name]['allowed_values'])}",
            )
        values[name] = value
        if isinstance(answer, AnswerIn) and answer.evidence:
            evidence[name] = answer.evidence
    return values, evidence


def traverse_or_422(engine: TreeEngine, answers: Answers) -> dict[str, Any]:
    values, evidence = split_answers(engine, answers)
    result = engine.traverse(values, evidence)
    if result["status"] == INVALID_VALUE:
        raise HTTPException(
            422, f"'{result['answer']}' no es un valor permitido en el nodo '{result['node']}'"
        )
    return result


# -------------------------------------------------------------------- rutas
@app.get("/api/meta")
def meta(
    settings: Settings = Depends(get_settings),
    engine: TreeEngine = Depends(get_tree),
    llm: LLMClient | None = Depends(get_llm),
):
    return {
        "tree": engine.summary(),
        "llm": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "available": llm is not None,
        },
        "speech": {"available": False},
        "counterfactuals": settings.counterfactuals,
    }


@app.post("/api/next")
def next_question(body: NextRequest, engine: TreeEngine = Depends(get_tree)):
    result = traverse_or_422(engine, body.answers)
    if result["status"] == NEEDS_ANSWER:
        return {"status": NEEDS_ANSWER, **result["pending_node"], "path": result["path"]}
    return result


@app.post("/api/interpret")
def interpret(
    body: InterpretRequest,
    settings: Settings = Depends(get_settings),
    engine: TreeEngine = Depends(get_tree),
    llm: LLMClient | None = Depends(get_llm),
):
    node = engine.nodes.get(body.node_id)
    if node is None or node.is_leaf:
        raise HTTPException(422, f"No existe una pregunta con el nodo '{body.node_id}'")
    if llm is None:
        raise HTTPException(503, LLM_DOWN)
    return interview.interpret(
        llm,
        engine,
        body.node_id,
        body.text,
        [c.model_dump() for c in body.clarifications],
        max_clarifications=settings.max_clarifications,
    )


@app.post("/api/recommend")
def recommend(
    body: RecommendRequest,
    engine: TreeEngine = Depends(get_tree),
    llm: LLMClient | None = Depends(get_llm),
    settings: Settings = Depends(get_settings),
    store: SessionStore = Depends(get_store),
):
    # El servidor vuelve a recorrer el árbol: el cliente no puede inyectar una decisión.
    result = traverse_or_422(engine, body.answers)
    if result["status"] == NEEDS_ANSWER:
        raise HTTPException(
            422,
            {"message": "Faltan respuestas para llegar a una decisión", "pending_node": result["pending_node"]},
        )
    for name in body.input_modalities:
        if name not in engine.get_fields_info():
            raise HTTPException(422, f"El árbol no pregunta por el campo '{name}'")

    text, source = recommender.recommend(llm, engine, result)
    record = build_record(
        tree_summary=engine.summary(),
        result=result,
        conversation=body.conversation,
        recommendation=text,
        recommendation_source=source,
        modalities=dict(body.input_modalities),
        llm_provider=settings.llm_provider,
        llm_model=llm.model if llm is not None else None,
    )
    try:
        session_id = store.save(record)
    except OSError:
        session_id = None
    return {
        "result": result,
        "recommendation": text,
        "recommendation_source": source,
        "session_id": session_id,
    }


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
