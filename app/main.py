"""API de RecomendAPI (rama develop). El árbol PMML decide; el LLM interpreta y redacta.

La API no guarda el estado de la entrevista: el cliente envía las respuestas
confirmadas y el servidor vuelve a recorrer el árbol en cada llamada.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import counterfactual, interview, recommender
from .config import Settings, load_settings
from .llm import LLMClient, LLMUnavailableError, create_llm
from .plan import Catalog, PlanInput, build_plan
from .sessions import SessionStore, build_record
from .speech import SpeechUnavailableError, Transcriber, TranscriptionError
from .tree import TreeEngine, load_tree
from .tree.engine import INVALID_VALUE, NEEDS_ANSWER

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
LLM_DOWN = "No fue posible contactar al servicio de lenguaje"
SPEECH_DOWN = "La entrada por voz no está instalada en este equipo"
MAX_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_SUFFIXES = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav",
                  "audio/x-wav": ".wav", "audio/mpeg": ".mp3", "audio/mp4": ".m4a"}

app = FastAPI(
    title="RecomendAPI",
    description="Prototipo exploratorio: un árbol PMML decide y un LLM interpreta y redacta.",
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


@lru_cache(maxsize=1)
def _catalog() -> Catalog | None:
    path = get_settings().catalog_file
    return Catalog.from_file(path) if path is not None else None


def get_catalog() -> Catalog | None:
    """Catálogo del plan semanal, validado al cargarlo; None si está desactivado."""
    return _catalog()


@lru_cache(maxsize=1)
def _transcriber() -> Transcriber:
    settings = get_settings()
    return Transcriber(settings.stt_model, settings.stt_language)


def get_transcriber() -> Transcriber:
    """Transcriptor local. El modelo se carga recién en la primera transcripción."""
    return _transcriber()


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


class PlanInputIn(BaseModel):
    days_per_week: int = Field(ge=1, le=7)
    minutes_per_session: int = Field(ge=5, le=240)
    conditions: list[str] = Field(default_factory=list, max_length=30)


class RecommendRequest(BaseModel):
    answers: Answers = Field(default_factory=dict)
    plan_input: PlanInputIn | None = None
    conversation: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    input_modalities: dict[str, Literal["text", "speech"]] = Field(default_factory=dict)


class WhatIfExtractRequest(BaseModel):
    answers: Answers = Field(default_factory=dict)
    text: str = Field(min_length=1, max_length=2000)


class WhatIfRequest(BaseModel):
    answers: Answers = Field(default_factory=dict)
    changes: dict[str, str] = Field(min_length=1)
    text: str = Field(default="", max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)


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
    transcriber: Transcriber = Depends(get_transcriber),
    catalog: Catalog | None = Depends(get_catalog),
):
    return {
        "tree": engine.summary(),
        "llm": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "available": llm is not None,
        },
        "speech": {"available": transcriber.available(), "language": settings.stt_language},
        "counterfactuals": settings.counterfactuals,
        "plan": {"available": catalog is not None, **(catalog.summary() if catalog else {})},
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
    catalog: Catalog | None = Depends(get_catalog),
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

    plan = None
    if catalog is not None and body.plan_input is not None and result.get("decision"):
        data = body.plan_input
        try:
            plan = build_plan(
                catalog,
                result["decision"],
                PlanInput(data.days_per_week, data.minutes_per_session, tuple(data.conditions)),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    text, source, fidelity = recommender.recommend(llm, engine, result)
    values, evidence = split_answers(engine, body.answers)
    sensitivity = (
        counterfactual.sensitivity(engine, values, evidence) if settings.counterfactuals else None
    )
    record = build_record(
        tree_summary=engine.summary(),
        result=result,
        conversation=body.conversation,
        recommendation=text,
        recommendation_source=source,
        recommendation_fidelity=fidelity,
        modalities=dict(body.input_modalities),
        llm_provider=settings.llm_provider,
        llm_model=llm.model if llm is not None else None,
        counterfactuals={"sensitivity": sensitivity} if sensitivity is not None else None,
        plan=plan,
    )
    try:
        session_id = store.save(record)
    except OSError:
        session_id = None
    response = {
        "result": result,
        "recommendation": text,
        "recommendation_source": source,
        "recommendation_fidelity": fidelity,
        "session_id": session_id,
    }
    if sensitivity is not None:
        response["sensitivity"] = sensitivity
    if plan is not None:
        response["plan"] = plan
    return response


def require_counterfactuals(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.counterfactuals:
        raise HTTPException(404, "Los contrafactuales están desactivados (COUNTERFACTUALS=off)")
    return settings


@app.post("/api/whatif/extract")
def whatif_extract(
    body: WhatIfExtractRequest,
    _: Settings = Depends(require_counterfactuals),
    engine: TreeEngine = Depends(get_tree),
    llm: LLMClient | None = Depends(get_llm),
):
    values, evidence = split_answers(engine, body.answers)
    if llm is None:
        raise HTTPException(503, LLM_DOWN)
    return counterfactual.extract_whatif(llm, engine, values, evidence, body.text)


@app.post("/api/whatif")
def whatif(
    body: WhatIfRequest,
    settings: Settings = Depends(require_counterfactuals),
    engine: TreeEngine = Depends(get_tree),
    llm: LLMClient | None = Depends(get_llm),
    store: SessionStore = Depends(get_store),
):
    values, evidence = split_answers(engine, body.answers)
    changes, _ = split_answers(engine, dict(body.changes))

    session = None
    if body.session_id:
        try:
            session = store.load(body.session_id)
        except ValueError:
            raise HTTPException(422, "Identificador de sesión inválido") from None
        except FileNotFoundError:
            raise HTTPException(404, "No existe esa sesión") from None
        if len(session.get("what_if", [])) >= settings.max_what_if:
            raise HTTPException(
                429, f"Se alcanzó el máximo de {settings.max_what_if} preguntas hipotéticas por sesión"
            )

    result = counterfactual.what_if(llm, engine, values, evidence, changes, body.text)
    if session is not None and result.get("needs_answer") is None:
        session.setdefault("what_if", []).append({
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text": body.text,
            "changes": changes,
            "decision_before": result["before"].get("decision"),
            "decision_after": result["after"].get("decision"),
            "narration": result["narration"],
            "source": result["source"],
            "fidelity": result.get("fidelity"),
        })
        store.save(session)
    return result


@app.post("/api/transcribe")
async def transcribe(
    audio: UploadFile = File(...),
    transcriber: Transcriber = Depends(get_transcriber),
):
    """Transcribe el audio en este equipo. El texto vuelve a la persona para que lo revise."""
    if not transcriber.available():
        raise HTTPException(503, SPEECH_DOWN)
    content_type = (audio.content_type or "").split(";")[0].strip().lower()
    if content_type not in AUDIO_SUFFIXES:
        raise HTTPException(415, f"Formato de audio no admitido: {content_type or 'desconocido'}")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "La grabación es demasiado larga")
    if not data:
        raise HTTPException(422, "La grabación está vacía")
    try:
        # La transcripción usa CPU: se ejecuta fuera del bucle de eventos.
        return await run_in_threadpool(transcriber.transcribe, data, AUDIO_SUFFIXES[content_type])
    except SpeechUnavailableError:
        raise HTTPException(503, SPEECH_DOWN) from None
    except TranscriptionError:
        raise HTTPException(422, "No fue posible transcribir el audio. Intente grabar de nuevo.") from None


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")
