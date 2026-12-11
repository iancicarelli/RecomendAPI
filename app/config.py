"""Configuración de RecomendAPI desde variables de entorno y `.env`.

Importar este módulo no tiene efectos: nada se lee hasta llamar a `load_settings()`.
Las variables de entorno tienen prioridad sobre el archivo `.env`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = ROOT_DIR / ".env"

PROVIDERS = ("openrouter", "gemini")


class ConfigError(ValueError):
    """Un valor de configuración no es válido."""


@dataclass(frozen=True)
class Settings:
    llm_provider: str = "openrouter"
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-lite"
    pmml_file: Path = ROOT_DIR / "tree" / "vivifrail_sppb_v1.pmml"
    counterfactuals: bool = True
    stt_model: str = "small"
    stt_language: str = "es"
    max_clarifications: int = 2
    max_what_if: int = 5
    catalog_file: Path | None = ROOT_DIR / "catalog" / "vivifrail_catalogo_ilustrativo.json"

    @property
    def llm_api_key(self) -> str:
        """Clave del proveedor activo (vacía si no hay)."""
        return self.openrouter_api_key if self.llm_provider == "openrouter" else self.gemini_api_key

    @property
    def llm_model(self) -> str:
        return self.openrouter_model if self.llm_provider == "openrouter" else self.gemini_model


def read_env_file(path: Path) -> dict[str, str]:
    """Lee un archivo `.env` simple (CLAVE=valor). Ignora comentarios y líneas vacías."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def _as_bool(name: str, value: str) -> bool:
    lowered = value.strip().lower()
    if lowered in ("on", "true", "1", "si", "sí", "yes"):
        return True
    if lowered in ("off", "false", "0", "no"):
        return False
    raise ConfigError(f"{name} debe ser 'on' u 'off' (se recibió {value!r})")


def _as_int(name: str, value: str, minimum: int) -> int:
    try:
        number = int(value)
    except ValueError:
        raise ConfigError(f"{name} debe ser un número entero (se recibió {value!r})") from None
    if number < minimum:
        raise ConfigError(f"{name} debe ser mayor o igual a {minimum} (se recibió {number})")
    return number


def load_settings(
    environ: Mapping[str, str] | None = None,
    env_file: Path | None = DEFAULT_ENV_FILE,
) -> Settings:
    """Construye la configuración. `environ` reemplaza a `os.environ` (útil en pruebas)."""
    values = read_env_file(env_file) if env_file is not None else {}
    values.update(os.environ if environ is None else environ)
    defaults = Settings()

    def get(name: str, default: str) -> str:
        value = values.get(name, "")
        return value.strip() if value and value.strip() else default

    provider = get("LLM_PROVIDER", defaults.llm_provider).lower()
    if provider not in PROVIDERS:
        raise ConfigError(f"LLM_PROVIDER debe ser uno de {', '.join(PROVIDERS)} (se recibió {provider!r})")

    pmml = Path(get("PMML_FILE", str(defaults.pmml_file)))
    if not pmml.is_absolute():
        pmml = ROOT_DIR / pmml

    return Settings(
        llm_provider=provider,
        openrouter_api_key=get("OPENROUTER_API_KEY", ""),
        openrouter_model=get("OPENROUTER_MODEL", defaults.openrouter_model),
        gemini_api_key=get("GEMINI_API_KEY", ""),
        gemini_model=get("GEMINI_MODEL", defaults.gemini_model),
        pmml_file=pmml,
        counterfactuals=_as_bool("COUNTERFACTUALS", get("COUNTERFACTUALS", "on")),
        stt_model=get("STT_MODEL", defaults.stt_model),
        stt_language=get("STT_LANGUAGE", defaults.stt_language),
        max_clarifications=_as_int("MAX_CLARIFICATIONS", get("MAX_CLARIFICATIONS", "2"), 0),
        max_what_if=_as_int("MAX_WHAT_IF", get("MAX_WHAT_IF", "5"), 0),
        catalog_file=_catalog_path(get("CATALOG_FILE", str(defaults.catalog_file))),
    )


def _catalog_path(value: str) -> Path | None:
    """Catálogo del plan semanal. "off" lo desactiva."""
    if value.strip().lower() == "off":
        return None
    path = Path(value)
    return path if path.is_absolute() else ROOT_DIR / path
