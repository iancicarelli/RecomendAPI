from types import SimpleNamespace

import pytest

from app import main, speech
from app.speech import SpeechUnavailableError, Transcriber, TranscriptionError


class FakeModel:
    def __init__(self, segments=("  hola ", "", "me caí dos veces"), fail=False):
        self.segments = segments
        self.fail = fail
        self.calls = []

    def transcribe(self, path, language, vad_filter):
        with open(path, "rb") as handle:
            self.calls.append({"bytes": handle.read(), "language": language, "suffix": path[-5:]})
        if self.fail:
            raise RuntimeError("audio dañado")
        return [SimpleNamespace(text=t) for t in self.segments], SimpleNamespace(duration=3.456)


def fake_transcriber(model=None):
    created = []

    def factory(name):
        created.append(name)
        return model or FakeModel()

    t = Transcriber("tiny", "es", model_factory=factory)
    t.created = created
    return t


# ----------------------------------------------------------------- módulo
def test_transcribe_joins_segments_and_loads_model_once():
    t = fake_transcriber()
    assert t.transcribe(b"audio", ".webm") == {"text": "hola me caí dos veces", "duration_s": 3.46}
    t.transcribe(b"otro", ".ogg")
    assert t.created == ["tiny"]                     # carga perezosa, una sola vez
    assert t._model.calls[0] == {"bytes": b"audio", "language": "es", "suffix": ".webm"}


def test_decoder_failure_is_a_transcription_error():
    with pytest.raises(TranscriptionError):
        fake_transcriber(FakeModel(fail=True)).transcribe(b"x")


def test_not_installed(monkeypatch):
    monkeypatch.setattr(speech.importlib.util, "find_spec", lambda name: None)
    t = Transcriber()
    assert t.available() is False
    with pytest.raises(SpeechUnavailableError):
        t.transcribe(b"x")


# ---------------------------------------------------------------------- API
def use_transcriber(t):
    main.app.dependency_overrides[main.get_transcriber] = lambda: t


def upload(api, data=b"audio", content_type="audio/webm;codecs=opus"):
    return api.post("/api/transcribe", files={"audio": ("grabacion.webm", data, content_type)})


def test_transcribe_returns_text_for_review(api):
    use_transcriber(fake_transcriber())
    response = upload(api)
    assert response.status_code == 200
    assert response.json() == {"text": "hola me caí dos veces", "duration_s": 3.46}
    assert api.get("/api/meta").json()["speech"]["available"] is True


def test_transcribe_503_when_not_installed(api, monkeypatch):
    monkeypatch.setattr(speech.importlib.util, "find_spec", lambda name: None)
    use_transcriber(Transcriber())
    response = upload(api)
    assert response.status_code == 503
    assert response.json()["detail"] == "La entrada por voz no está instalada en este equipo"
    assert api.get("/api/meta").json()["speech"]["available"] is False


def test_transcribe_rejects_bad_uploads(api, monkeypatch):
    use_transcriber(fake_transcriber(FakeModel(fail=True)))
    assert upload(api, content_type="text/plain").status_code == 415
    assert upload(api, data=b"").status_code == 422
    assert upload(api).status_code == 422             # el decodificador falló
    monkeypatch.setattr(main, "MAX_AUDIO_BYTES", 4)
    assert upload(api, data=b"12345").status_code == 413


def test_speech_modality_is_recorded(api):
    api.use_llm(None)
    body = {
        "answers": {"contraindicacion": "no", "banda_sppb": "4-6", "riesgo_caidas": "si"},
        "input_modalities": {"riesgo_caidas": "speech", "banda_sppb": "text"},
    }
    session = api.store.load(api.post("/api/recommend", json=body).json()["session_id"])
    assert session["input"] == {"contraindicacion": "text", "banda_sppb": "text", "riesgo_caidas": "speech"}
