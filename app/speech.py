"""Transcripción local de voz con faster-whisper (opcional).

El audio no sale del equipo. El modelo se carga la primera vez que se usa.
Si el paquete no está instalado, `available()` es False y la API responde 503.

El texto transcrito **no** se interpreta aquí: vuelve a la caja de respuesta
para que la persona lo revise antes de enviarlo a `/api/interpret`.
"""
from __future__ import annotations

import importlib.util
import os
import tempfile
import threading
from typing import Any, Callable


class SpeechUnavailableError(RuntimeError):
    """La transcripción local no está instalada."""


class TranscriptionError(RuntimeError):
    """El audio no se pudo transcribir."""


def _default_factory(model_name: str) -> Any:
    from faster_whisper import WhisperModel

    return WhisperModel(model_name, device="cpu", compute_type="int8")


class Transcriber:
    def __init__(
        self,
        model_name: str = "small",
        language: str = "es",
        model_factory: Callable[[str], Any] | None = None,
    ):
        self.model_name = model_name
        self.language = language
        self._factory = model_factory
        self._model: Any = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        if self._factory is not None:
            return True
        return importlib.util.find_spec("faster_whisper") is not None

    def _get_model(self) -> Any:
        with self._lock:
            if self._model is None:
                if not self.available():
                    raise SpeechUnavailableError("faster-whisper no está instalado")
                factory = self._factory or _default_factory
                self._model = factory(self.model_name)
            return self._model

    def transcribe(self, audio: bytes, suffix: str = ".webm") -> dict[str, Any]:
        """Devuelve `{"text", "duration_s"}`."""
        model = self._get_model()
        fd, path = tempfile.mkstemp(suffix=suffix, prefix="recomendapi_")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(audio)
            try:
                segments, info = model.transcribe(path, language=self.language, vad_filter=True)
                text = " ".join(s.text.strip() for s in segments if s.text and s.text.strip())
            except Exception as exc:  # el decodificador puede fallar de muchas formas
                raise TranscriptionError(str(exc) or type(exc).__name__) from exc
        finally:
            os.unlink(path)
        duration = getattr(info, "duration", None)
        return {"text": text, "duration_s": round(float(duration), 2) if duration is not None else None}
