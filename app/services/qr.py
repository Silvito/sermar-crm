"""Código QR del formulario público, generado localmente (librería segno, sin servicios externos)."""
from __future__ import annotations

import io
import ipaddress
from urllib.parse import urlsplit

import segno

from app.core.config import cargar_settings, guardar_settings
from app.core.errores import ErrorValidacion

RUTA_FORMULARIO = "/recepcion"


def url_publica() -> str:
    return (cargar_settings().get("recepcion_url_publica") or "").strip()


def problemas_de_url(url: str) -> tuple[list[str], list[str]]:
    """-> (errores que impiden usarla, advertencias). No se aceptan direcciones de desarrollo."""
    errores, advertencias = [], []
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        return ["Escriba la dirección completa, por ejemplo https://recepcion.ejemplo.com.ar/recepcion"], []
    if partes.username or partes.password or partes.query or partes.fragment:
        errores.append("La dirección no puede llevar usuario, contraseña ni parámetros.")
    host = partes.hostname.lower()
    if host in ("localhost", "testserver") or host.endswith(".localhost") or host.endswith(".local"):
        errores.append("Es una dirección de esta computadora o de desarrollo: desde un celular no funciona.")
    else:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and (ip.is_loopback or ip.is_unspecified):
            errores.append("Es una dirección de esta computadora: desde un celular no funciona.")
        elif ip is not None and ip.is_private:
            advertencias.append("Es una dirección de la red local: solo funciona conectado al Wi-Fi del taller.")
    if not partes.path.rstrip("/").endswith(RUTA_FORMULARIO):
        errores.append(f"La dirección tiene que terminar en {RUTA_FORMULARIO} (la página del formulario).")
    if partes.scheme == "http" and not advertencias:
        advertencias.append("La dirección no es segura (http): use https para el formulario publicado en Internet.")
    return errores, advertencias


def guardar_url(url: str | None) -> str:
    url = (url or "").strip()
    if url:
        errores, _ = problemas_de_url(url)
        if errores:
            raise ErrorValidacion(" ".join(errores))
    guardar_settings({"recepcion_url_publica": url})
    return url


def _qr(url: str):
    if not url:
        raise ErrorValidacion("Primero configure la dirección pública del formulario.")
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
