"""API de RecomendAPI. Las reglas deciden; el LLM solo interpreta texto y redacta explicaciones."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import catalog, llm
from .counterfactual import what_if
from .models import (
    CONTRAINDICATIONS,
    DEFAULT_PROFILE,
    FIELD_LABELS,
    PAIN_LABELS,
    Profile,
)
from .rules import DISCLAIMER, build_plan

llm.load_dotenv()

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(
    title="RecomendAPI",
    description="Prototipo exploratorio: plan semanal de ejercicio con explicabilidad contrafactual.",
    version="0.1.0",
)


@app.exception_handler(ValueError)
async def value_error_handler(_: Request, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


class WhatIfRequest(BaseModel):
    profile: Profile
    changes: dict = Field(default_factory=dict)


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class ExplainRequest(BaseModel):
    profile: Profile
    changes: dict | None = None


@app.get("/api/meta")
def meta():
    fields = {}
    for name, info in Profile.model_fields.items():
        entry = {"etiqueta": FIELD_LABELS.get(name, name), "requerido": info.is_required()}
        for m in info.metadata:
            for attr in ("ge", "gt", "le", "lt"):
                if getattr(m, attr, None) is not None:
                    entry[attr] = getattr(m, attr)
        fields[name] = entry
    return {
        "campos": fields,
        "contraindicaciones": CONTRAINDICATIONS,
        "dolores": PAIN_LABELS,
        "componentes": catalog.COMPONENT_LABELS,
        "perfil_ejemplo": DEFAULT_PROFILE,
        "catalogo_aviso": catalog.ILLUSTRATIVE_NOTICE,
        "disclaimer": DISCLAIMER,
        "llm": {"habilitado": llm.is_enabled(), "modelo": llm.model_name()},
    }


@app.post("/api/plan")
def plan(profile: Profile):
    return build_plan(profile)


@app.post("/api/whatif")
def whatif(req: WhatIfRequest):
    return what_if(req.profile, req.changes)


@app.post("/api/extract")
def extract(req: ExtractRequest):
    """Propone cambios a partir de texto libre. NO los aplica: el usuario debe confirmarlos."""
    proposed = llm.extract_changes(req.text)
    return {
        "proposed_changes": proposed,
        "etiquetas": {k: FIELD_LABELS.get(k, k) for k in proposed},
        "llm_habilitado": llm.is_enabled(),
        "nota": (
            "Cambios propuestos, aún no aplicados. Revíselos y confírmelos."
            if proposed
            else (
                "No se extrajeron datos."
                if llm.is_enabled()
                else "Gemini no está configurado: complete el formulario manualmente."
            )
        ),
    }


@app.post("/api/explain")
def explain(req: ExplainRequest):
    """Recalcula el resultado con las reglas en el servidor y luego lo explica."""
    result = what_if(req.profile, req.changes) if req.changes else build_plan(req.profile)
    return {"resultado": result, "explicacion": llm.explain(result)}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
