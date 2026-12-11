import re

from app.main import app
from conftest import ROOT

HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")


def test_ui_only_calls_existing_routes():
    routes = {r.path for r in app.routes}
    called = set(re.findall(r'"(/api/[a-z/]+)"', HTML))
    assert called, "la interfaz no llama a la API"
    assert called <= routes, called - routes


def test_ui_always_shows_the_prototype_notice_and_uses_usted():
    assert "Prototipo exploratorio." in HTML
    assert "No diagnostica ni reemplaza a un profesional de la salud" in HTML
    assert "Respuesta interpretada:" in HTML and ">Confirmar<" in HTML and ">Corregir<" in HTML
    # Textos para la persona mayor en "usted", no en "tú".
    for informal in ("Escribe ", "Elige ", "tu respuesta", "Confirma tu"):
        assert informal not in HTML


def test_ui_has_no_domain_text():
    for word in ("Vivifrail", "SPPB", "pasaporte", "caída"):
        assert word.lower() not in HTML.lower()
