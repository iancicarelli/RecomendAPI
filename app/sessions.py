"""Registro de sesiones en JSON, para trazar cada recomendación."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import ROOT_DIR

DEFAULT_DIR = ROOT_DIR / "results" / "sessions"


class SessionStore:
    def __init__(self, directory: Path = DEFAULT_DIR):
        self.directory = Path(directory)

    def path_for(self, session_id: str) -> Path:
        if not session_id or not all(c in "0123456789abcdef" for c in session_id):
            raise ValueError("Identificador de sesión inválido")
        return self.directory / f"{session_id}.json"

    def save(self, record: dict[str, Any]) -> str:
        session_id = record.get("session_id") or uuid.uuid4().hex
        record = {**record, "session_id": session_id}
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.path_for(session_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return session_id

    def load(self, session_id: str) -> dict[str, Any]:
        return json.loads(self.path_for(session_id).read_text(encoding="utf-8"))


def build_record(
    *,
    tree_summary: dict[str, Any],
    result: dict[str, Any],
    conversation: list[Any],
    recommendation: str,
    recommendation_source: str,
    modalities: dict[str, str],
    llm_provider: str,
    llm_model: str | None,
    counterfactuals: Any = None,
    plan: dict[str, Any] | None = None,
    recommendation_fidelity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    path = result.get("path", [])
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tree": {k: tree_summary.get(k) for k in ("file", "name", "fingerprint", "levels", "leaves")},
        "answers": {"path": path},
        "decision": {
            "status": result["status"],
            "decision": result.get("decision"),
            "leaf": result.get("leaf"),
            "description": result.get("description"),
        },
        "conversation": conversation,
        "recommendation": recommendation,
        "recommendation_source": recommendation_source,
        "recommendation_fidelity": recommendation_fidelity,
        "plan": plan,
        "counterfactuals": counterfactuals,
        "what_if": [],
        "input": {s["input_field"]: modalities.get(s["input_field"], "text") for s in path},
        "llm": {"provider": llm_provider, "model": llm_model},
    }
