import pytest

from app.config import ROOT_DIR, ConfigError, load_settings, read_env_file


def test_defaults_without_env_or_file():
    s = load_settings(environ={}, env_file=None)
    assert s.llm_provider == "openrouter"
    assert s.pmml_file == ROOT_DIR / "tree" / "vivifrail_sppb_v1.pmml"
    assert s.counterfactuals is True
    assert (s.stt_model, s.stt_language) == ("small", "es")
    assert (s.max_clarifications, s.max_what_if) == (2, 5)
    assert s.llm_api_key == ""


def test_env_file_is_read_and_environment_wins(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# comentario\nLLM_PROVIDER=gemini\nGEMINI_API_KEY='clave-archivo'\nMAX_WHAT_IF=3\n",
        encoding="utf-8",
    )
    assert read_env_file(env)["GEMINI_API_KEY"] == "clave-archivo"
    s = load_settings(environ={"MAX_WHAT_IF": "7"}, env_file=env)
    assert s.llm_provider == "gemini"
    assert s.llm_api_key == "clave-archivo"
    assert s.max_what_if == 7


def test_api_key_follows_provider():
    env = {"OPENROUTER_API_KEY": "or", "GEMINI_API_KEY": "gm", "OPENROUTER_MODEL": "m1"}
    assert load_settings(environ=env, env_file=None).llm_api_key == "or"
    s = load_settings(environ={**env, "LLM_PROVIDER": "Gemini"}, env_file=None)
    assert s.llm_provider == "gemini"
    assert s.llm_api_key == "gm"


def test_relative_pmml_path_is_resolved_from_repo_root():
    s = load_settings(environ={"PMML_FILE": "tree/vivifrail_cribado_v2.pmml"}, env_file=None)
    assert s.pmml_file == ROOT_DIR / "tree" / "vivifrail_cribado_v2.pmml"


@pytest.mark.parametrize("value,expected", [("off", False), ("ON", True), ("0", False)])
def test_counterfactuals_switch(value, expected):
    assert load_settings(environ={"COUNTERFACTUALS": value}, env_file=None).counterfactuals is expected


@pytest.mark.parametrize(
    "env",
    [
        {"LLM_PROVIDER": "otro"},
        {"COUNTERFACTUALS": "quizas"},
        {"MAX_CLARIFICATIONS": "dos"},
        {"MAX_WHAT_IF": "-1"},
    ],
)
def test_invalid_values_raise(env):
    with pytest.raises(ConfigError):
        load_settings(environ=env, env_file=None)
