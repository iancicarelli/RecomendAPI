"""Catálogo de ejercicios.

⚠️ CONTENIDO ILUSTRATIVO: estos ejercicios son ejemplos redactados para el
prototipo. NO son el catálogo oficial de Vivifrail ni han sido validados por
profesionales de la salud. Solo sirven para demostrar la arquitectura.
"""
from __future__ import annotations

from dataclasses import dataclass

ILLUSTRATIVE_NOTICE = (
    "Catálogo ILUSTRATIVO creado para el prototipo; no es el catálogo oficial de Vivifrail."
)

COMPONENT_LABELS: dict[str, str] = {
    "fuerza": "Fuerza",
    "equilibrio": "Equilibrio",
    "marcha": "Marcha",
    "aerobico": "Aeróbico",
    "flexibilidad": "Flexibilidad",
}

# Orden estable de componentes por pasaporte (determinista).
COMPONENTS_BY_PASSPORT: dict[str, tuple[str, ...]] = {
    "A": ("fuerza", "equilibrio", "flexibilidad"),
    "B": ("fuerza", "equilibrio", "marcha", "flexibilidad"),
    "C": ("fuerza", "equilibrio", "marcha", "aerobico", "flexibilidad"),
    "D": ("fuerza", "equilibrio", "marcha", "aerobico", "flexibilidad"),
}

ALL = ("A", "B", "C", "D")


@dataclass(frozen=True)
class Exercise:
    id: str
    nombre: str
    componente: str
    pasaportes: tuple[str, ...]
    ubicacion: str  # "interior" | "exterior"
    dolores_desaconsejan: tuple[str, ...] = ()


CATALOG: tuple[Exercise, ...] = (
    # Fuerza
    Exercise("F01", "Sentarse y levantarse de la silla", "fuerza", ALL, "interior", ("rodilla", "cadera")),
    Exercise("F02", "Elevación de talones apoyado en silla", "fuerza", ALL, "interior"),
    Exercise("F03", "Extensión de rodilla sentado", "fuerza", ALL, "interior", ("rodilla",)),
    Exercise("F04", "Flexión de codo con botella de agua", "fuerza", ALL, "interior"),
    Exercise("F05", "Empuje contra la pared", "fuerza", ("B", "C", "D"), "interior", ("hombro",)),
    Exercise("F06", "Media sentadilla con apoyo", "fuerza", ("C", "D"), "interior", ("rodilla", "espalda")),
    # Equilibrio
    Exercise("E01", "Apoyo en un pie con ayuda de silla", "equilibrio", ALL, "interior", ("cadera",)),
    Exercise("E02", "Pies en tándem sostenido", "equilibrio", ALL, "interior"),
    Exercise("E03", "Transferencia de peso lateral", "equilibrio", ALL, "interior"),
    Exercise("E04", "Caminar talón-punta en línea", "equilibrio", ("B", "C", "D"), "interior", ("rodilla",)),
    Exercise("E05", "Alcance funcional hacia adelante", "equilibrio", ("C", "D"), "interior", ("espalda",)),
    # Marcha
    Exercise("M01", "Marcha en el lugar", "marcha", ("B", "C", "D"), "interior", ("rodilla",)),
    Exercise("M02", "Caminata por pasillo con giros", "marcha", ("B", "C", "D"), "interior"),
    Exercise("M03", "Caminata al aire libre a ritmo cómodo", "marcha", ("B", "C", "D"), "exterior", ("cadera",)),
    Exercise("M04", "Caminata con cambios de dirección", "marcha", ("C", "D"), "exterior", ("rodilla",)),
    # Aeróbico
    Exercise("A01", "Caminata rápida al aire libre", "aerobico", ("C", "D"), "exterior", ("rodilla", "cadera")),
    Exercise("A02", "Pedaleo sentado (pedalera)", "aerobico", ("C", "D"), "interior", ("rodilla",)),
    Exercise("A03", "Baile suave con música", "aerobico", ("C", "D"), "interior", ("espalda",)),
    # Flexibilidad
    Exercise("X01", "Estiramiento de pantorrillas en pared", "flexibilidad", ALL, "interior"),
    Exercise("X02", "Estiramiento de hombros cruzando el brazo", "flexibilidad", ALL, "interior", ("hombro",)),
    Exercise("X03", "Estiramiento de isquiotibiales sentado", "flexibilidad", ALL, "interior", ("espalda",)),
)

BY_ID: dict[str, Exercise] = {e.id: e for e in CATALOG}


def pool(component: str) -> list[Exercise]:
    """Pool COMPLETO de un componente, en orden estable por id (sin filtrar)."""
    return sorted((e for e in CATALOG if e.componente == component), key=lambda e: e.id)
