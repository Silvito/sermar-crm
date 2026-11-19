"""Código QR del formulario público, generado localmente (librería segno, sin servicios externos)."""
from __future__ import annotations

import io

import segno

from app.core.config import cargar_settings
from app.core.errores import ErrorValidacion
from app.services.tailscale import hostname_valido, url_formulario

RUTA_FORMULARIO = "/recepcion"


def url_publica() -> str:
    """https://NOMBRE/recepcion, armada desde el nombre de Tailscale verificado y guardado ("" si no hay uno válido).
    No es una prueba de que el formulario esté disponible: eso lo dice el estado del túnel."""
    host = hostname_valido(cargar_settings().get("recepcion_hostname"))
    return url_formulario(host) if host else ""


def _qr(url: str):
    if not url:
        raise ErrorValidacion("Primero verifique la dirección pública del formulario con Tailscale.")
    return segno.make(url, error="m", micro=False)


def svg(url: str) -> bytes:
    salida = io.BytesIO()
    _qr(url).save(salida, kind="svg", scale=10, border=4, dark="#000", light="#fff", xmldecl=False,
                  title="Formulario de recepción")
    return salida.getvalue()


def png(url: str) -> bytes:
    salida = io.BytesIO()
    _qr(url).save(salida, kind="png", scale=16, border=4)
    return salida.getvalue()
