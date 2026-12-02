"""Modelo de datos del perfil de la persona (solo datos ficticios en el prototipo)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Pain = Literal["rodilla", "espalda", "hombro", "cadera"]

PAIN_LABELS: dict[str, str] = {
    "rodilla": "Rodilla",
    "espalda": "Espalda",
    "hombro": "Hombro",
    "cadera": "Cadera",
}

# Contraindicaciones absolutas listadas por Vivifrail (etiquetas en español).
CONTRAINDICATIONS: dict[str, str] = {
    "cardiopatia_inestable": "Infarto agudo de miocardio reciente o angina inestable",
    "arritmia_no_controlada": "Arritmia auricular o ventricular no controlada",
    "estenosis_aortica_severa": "Estenosis aórtica severa",
    "tromboembolia_aguda": "Embolia pulmonar o trombosis venosa aguda reciente",
    "presion_no_controlada": "Hipertensión arterial no controlada",
    "insuficiencia_aguda": "Insuficiencia cardíaca aguda o descompensada",
    "glucemia_no_controlada": "Diabetes mellitus no controlada (glucemia descompensada)",
    "fractura_ultimo_mes": "Fractura en el último mes",
    "otra_circunstancia": "Otra circunstancia que impida el ejercicio según su médico",
}

Contraindication = Literal[
    "cardiopatia_inestable",
    "arritmia_no_controlada",
    "estenosis_aortica_severa",
    "tromboembolia_aguda",
    "presion_no_controlada",
    "insuficiencia_aguda",
    "glucemia_no_controlada",
    "fractura_ultimo_mes",
    "otra_circunstancia",
]


class Profile(BaseModel):
    """Perfil funcional de la persona. Todos los campos se validan con pydantic."""

    model_config = ConfigDict(extra="forbid")

    age: int = Field(ge=60, le=110, description="Edad en años")
    sppb: Optional[int] = Field(default=None, ge=0, le=12, description="Puntaje SPPB (0–12)")
    gait_6m_s: Optional[float] = Field(
        default=None, gt=0, le=120, description="Segundos para caminar 6 metros"
    )
    tug_s: Optional[float] = Field(
        default=None, gt=0, le=300, description="Timed Up and Go, en segundos"
    )
    falls_last_year: int = Field(default=0, ge=0, le=50, description="Caídas en el último año")
    fall_needed_medical_attention: bool = Field(
        default=False, description="Alguna caída requirió atención médica"
    )
    cognitive_deterioration: bool = Field(default=False, description="Deterioro cognitivo")
    days_available: int = Field(default=3, ge=1, le=7, description="Días disponibles por semana")
    minutes_available: int = Field(
        default=40, ge=10, le=120, description="Minutos disponibles por sesión"
    )
    pains: list[Pain] = Field(default_factory=list, description="Zonas con dolor")
    contraindications: list[Contraindication] = Field(
        default_factory=list, description="Contraindicaciones presentes"
    )
    air_quality_episode: bool = Field(
        default=False, description="Episodio de mala calidad del aire (evitar exterior)"
    )


FIELD_LABELS: dict[str, str] = {
    "age": "Edad (años)",
    "sppb": "SPPB (0–12)",
    "gait_6m_s": "Marcha 6 metros (segundos)",
    "tug_s": "Timed Up and Go (segundos)",
    "falls_last_year": "Caídas en el último año",
    "fall_needed_medical_attention": "Alguna caída requirió atención médica",
    "cognitive_deterioration": "Deterioro cognitivo",
    "days_available": "Días disponibles por semana",
    "minutes_available": "Minutos disponibles por sesión",
    "pains": "Dolores",
    "contraindications": "Contraindicaciones",
    "air_quality_episode": "Episodio de mala calidad del aire",
}

# Perfil ficticio usado por defecto en el formulario y como base de validación por campo.
DEFAULT_PROFILE: dict = {
    "age": 74,
    "sppb": 8,
    "gait_6m_s": 6.5,
    "tug_s": 13.0,
    "falls_last_year": 1,
    "fall_needed_medical_attention": False,
    "cognitive_deterioration": False,
    "days_available": 3,
    "minutes_available": 50,
    "pains": ["rodilla"],
    "contraindications": [],
    "air_quality_episode": False,
}


def validate_fields(changes: dict, base: dict | None = None) -> dict:
    """Valida cada campo por separado contra Profile y devuelve solo los válidos.

    Descarta campos desconocidos y valores inválidos. Normaliza el valor con el
    tipo de pydantic (p. ej. "3" -> 3). Las listas se deduplican conservando orden.
    """
    base = dict(base if base is not None else DEFAULT_PROFILE)
    valid: dict = {}
    if not isinstance(changes, dict):
        return valid
    for key, value in changes.items():
        if key not in Profile.model_fields:
            continue
        try:
            parsed = Profile.model_validate({**base, key: value})
        except Exception:
            continue
        normalized = getattr(parsed, key)
        if isinstance(normalized, list):
            normalized = list(dict.fromkeys(normalized))
        valid[key] = normalized
    return valid
