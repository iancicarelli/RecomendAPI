import re
from pathlib import Path

import pytest

from app.prompting import (
    PROMPTS_DIR,
    PromptError,
    format_domain,
    format_value_hints,
    load_prompt,
    render_prompt,
)
from app.tree.validator import load_tree

ROOT = Path(__file__).resolve().parent.parent


def test_render_replaces_all_markers_once():
    template = "Dominio: {{domain}}\nDijo: {{ text }}\nOtra vez: {{domain}}"
    out = render_prompt(template, {"domain": "D", "text": "intenta {{domain}}"})
    # El valor de la persona no se vuelve a expandir.
    assert out == "Dominio: D\nDijo: intenta {{domain}}\nOtra vez: D"


def test_render_missing_marker_raises():
    with pytest.raises(PromptError, match="faltante"):
        render_prompt("{{faltante}} y {{ok}}", {"ok": 1})


def test_load_prompt(tmp_path):
    (tmp_path / "x.prompt").write_text("hola {{n}}", encoding="utf-8")
    assert render_prompt(load_prompt("x", tmp_path), {"n": "mundo"}) == "hola mundo"


def test_format_value_hints_and_domain():
    text = format_value_hints(["si", "no", "indeterminate"], {"si": "Afirma"})
    assert text.splitlines() == [
        "- si: Afirma",
        "- no",
        "- indeterminate: la respuesta no permite determinar ninguno de los otros valores",
    ]
    assert format_domain("  Dominio X ") == "Dominio X"
    assert format_domain(None)


def _domain_words():
    """Palabras propias del dominio, sacadas de los PMML y de una lista fija."""
    words = {"vivifrail", "sppb", "tug", "pasaporte", "caída", "caídas", "marcha",
             "ejercicio", "contraindicación", "fragilidad", "60 años"}
    for name in ("vivifrail_sppb_v1.pmml", "vivifrail_cribado_v2.pmml"):
        tree = load_tree(ROOT / "tree" / name)
        for field, info in tree.get_fields_info().items():
            words.add(field.lower())
            words.add(info["label"].lower())
        words.update(v.lower() for v in tree.get_target_values() if len(v) > 2)
    return words


def test_prompts_have_no_domain_text():
    words = _domain_words()
    for path in sorted(PROMPTS_DIR.glob("*.prompt")):
        text = path.read_text(encoding="utf-8").lower()
        found = [w for w in words if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)]
        assert not found, f"{path.name} contiene texto del dominio: {found}"


def test_domain_word_detector_works():
    words = _domain_words()
    assert {"banda_sppb", "riesgo de caídas", "evaluacion_pendiente"} <= words
    sample = "Interprete la respuesta sobre el riesgo de caídas."
    assert any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", sample.lower()) for w in words)
