"""El código no tiene texto del dominio: el dominio viene del PMML y del catálogo.

`config.py` es la excepción: solo nombra los archivos de datos por defecto.
"""
import re

from conftest import ROOT

DOMAIN_WORDS = ("vivifrail", "sppb", "pasaporte", "caída", "caidas", "tug", "contraindicaci")


def test_app_code_has_no_domain_text():
    offenders = []
    for path in sorted((ROOT / "app").rglob("*.py")):
        if path.name == "config.py":
            continue
        text = path.read_text(encoding="utf-8").lower()
        for word in DOMAIN_WORDS:
            if re.search(rf"(?<!\w){word}", text):
                offenders.append(f"{path.relative_to(ROOT)}: {word}")
    assert not offenders, offenders
