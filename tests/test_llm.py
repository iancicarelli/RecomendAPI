import pytest
import requests
from google.genai import errors as genai_errors

from app.config import load_settings
from app.llm import LLMUnavailableError, create_llm
from app.llm.gemini import GeminiClient
from app.llm.openrouter import OpenRouterClient
from app.llm.retry import TransientLLMError, call_with_retry


# ------------------------------------------------------------------ falsos
class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code = status
        self._body = body

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def ok(text="hola"):
    return FakeResponse(200, {"choices": [{"message": {"content": text}}]})


class FakeSession:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def post(self, url, json, headers, timeout):
        self.calls.append({"url": url, "json": json, "headers": headers})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def openrouter(*outcomes):
    sleeps = []
    session = FakeSession(*outcomes)
    client = OpenRouterClient("clave-falsa", "modelo-x", sleep=sleeps.append, session=session)
    return client, session, sleeps


class FakeGeminiModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeGeminiResponse:
    def __init__(self, text):
        self.text = text


def gemini(*outcomes):
    sleeps = []
    fake = type("FakeGenai", (), {})()
    fake.models = FakeGeminiModels(outcomes)
    client = GeminiClient("clave-falsa", "gemini-x", sleep=sleeps.append, client=fake)
    return client, fake.models, sleeps


def api_error(cls, code):
    return cls(code, {"error": {"code": code, "message": "falla", "status": "X"}})


# --------------------------------------------------------------- reintentos
def test_retry_gives_up_after_two_retries():
    sleeps, calls = [], []

    def failing():
        calls.append(1)
        raise TransientLLMError("503")

    with pytest.raises(LLMUnavailableError):
        call_with_retry(failing, sleep=sleeps.append)
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]


# --------------------------------------------------------------- OpenRouter
def test_openrouter_503_then_200():
    client, session, sleeps = openrouter(FakeResponse(503), ok("respuesta"))
    assert client.ask("pregunta", system="sistema") == "respuesta"
    assert sleeps == [1.0]
    sent = session.calls[0]["json"]
    assert sent["temperature"] == 0
    assert sent["model"] == "modelo-x"
    assert sent["messages"] == [
        {"role": "system", "content": "sistema"},
        {"role": "user", "content": "pregunta"},
    ]
    assert session.calls[0]["headers"]["Authorization"] == "Bearer clave-falsa"


def test_openrouter_three_503_is_unavailable():
    client, session, sleeps = openrouter(FakeResponse(503), FakeResponse(502), FakeResponse(503))
    with pytest.raises(LLMUnavailableError):
        client.ask("p")
    assert len(session.calls) == 3
    assert sleeps == [1.0, 2.0]


def test_openrouter_401_fails_without_retry():
    client, session, sleeps = openrouter(FakeResponse(401))
    with pytest.raises(LLMUnavailableError, match="401"):
        client.ask("p")
    assert len(session.calls) == 1
    assert sleeps == []


@pytest.mark.parametrize("error", [requests.Timeout(), requests.ConnectionError()])
def test_openrouter_network_errors_are_retried(error):
    client, session, sleeps = openrouter(error, FakeResponse(429), ok())
    assert client.ask("p") == "hola"
    assert sleeps == [1.0, 2.0]


@pytest.mark.parametrize(
    "response",
    [FakeResponse(200, ValueError("no es JSON")), FakeResponse(200, {"choices": []}), ok("   ")],
)
def test_openrouter_malformed_response_fails_without_retry(response):
    client, session, sleeps = openrouter(response)
    with pytest.raises(LLMUnavailableError):
        client.ask("p")
    assert len(session.calls) == 1


def test_no_system_message_when_empty():
    client, session, _ = openrouter(ok())
    client.ask("p")
    assert [m["role"] for m in session.calls[0]["json"]["messages"]] == ["user"]


# ------------------------------------------------------------------- Gemini
def test_gemini_503_then_200():
    client, models, sleeps = gemini(api_error(genai_errors.ServerError, 503), FakeGeminiResponse(" ok "))
    assert client.ask("p", system="s") == "ok"
    assert sleeps == [1.0]
    config = models.calls[0]["config"]
    assert config.temperature == 0
    assert config.system_instruction == "s"
    assert models.calls[0]["model"] == "gemini-x"


def test_gemini_three_503_is_unavailable():
    errors = [api_error(genai_errors.ServerError, 503) for _ in range(3)]
    client, models, sleeps = gemini(*errors)
    with pytest.raises(LLMUnavailableError):
        client.ask("p")
    assert len(models.calls) == 3
    assert sleeps == [1.0, 2.0]


def test_gemini_429_is_retried_and_401_is_not():
    client, models, sleeps = gemini(api_error(genai_errors.ClientError, 429), FakeGeminiResponse("ok"))
    assert client.ask("p") == "ok"
    client, models, sleeps = gemini(api_error(genai_errors.ClientError, 401))
    with pytest.raises(LLMUnavailableError, match="401"):
        client.ask("p")
    assert len(models.calls) == 1 and sleeps == []


def test_gemini_timeout_is_retried_and_empty_text_fails():
    client, models, sleeps = gemini(TimeoutError(), FakeGeminiResponse("ok"))
    assert client.ask("p") == "ok"
    client, models, _ = gemini(FakeGeminiResponse(None))
    with pytest.raises(LLMUnavailableError):
        client.ask("p")
    assert len(models.calls) == 1


# ------------------------------------------------------------------ fábrica
def settings(**env):
    return load_settings(environ=env, env_file=None)


def test_factory_returns_none_without_key():
    assert create_llm(settings()) is None
    assert create_llm(settings(LLM_PROVIDER="gemini", OPENROUTER_API_KEY="x")) is None


def test_factory_switches_provider():
    env = {"OPENROUTER_API_KEY": "a", "GEMINI_API_KEY": "b", "GEMINI_MODEL": "gm"}
    llm = create_llm(settings(**env))
    assert isinstance(llm, OpenRouterClient) and llm.provider == "openrouter"
    llm = create_llm(settings(LLM_PROVIDER="gemini", **env))
    assert isinstance(llm, GeminiClient) and (llm.provider, llm.model) == ("gemini", "gm")
    assert isinstance(create_llm(settings(**env), provider="gemini"), GeminiClient)
    with pytest.raises(ValueError):
        create_llm(settings(**env), provider="otro")
