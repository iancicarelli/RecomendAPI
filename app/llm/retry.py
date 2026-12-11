"""Reintentos compartidos por los clientes LLM.

Cada cliente traduce los errores de su proveedor:
- `TransientLLMError` (timeout, conexión, 429, 5xx): se reintenta.
- `LLMUnavailableError` (otro 4xx, respuesta mal formada): falla de inmediato.
"""
from __future__ import annotations

import time
from typing import Callable, Sequence, TypeVar

from .base import LLMUnavailableError

T = TypeVar("T")

DEFAULT_DELAYS: tuple[float, ...] = (1.0, 2.0)


class TransientLLMError(Exception):
    """Falla pasajera del proveedor: vale la pena reintentar."""


def is_transient_status(status: int) -> bool:
    return status == 429 or 500 <= status <= 599


def call_with_retry(
    call: Callable[[], T],
    delays: Sequence[float] = DEFAULT_DELAYS,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Ejecuta `call`; ante `TransientLLMError` espera y reintenta una vez por cada demora."""
    attempts = len(delays) + 1
    for attempt in range(attempts):
        try:
            return call()
        except TransientLLMError as exc:
            if attempt == attempts - 1:
                raise LLMUnavailableError(
                    f"El servicio de lenguaje falló {attempts} veces seguidas: {exc}"
                ) from exc
            sleep(delays[attempt])
    raise AssertionError("inalcanzable")
