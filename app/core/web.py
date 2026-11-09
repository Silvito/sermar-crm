from __future__ import annotations

from datetime import date, datetime

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.core.config import APP_NOMBRE, APP_SUBTITULO, APP_VERSION, BASE_DIR
from app.core.dinero import formatear_pesos
from app.core.seguridad import nuevo_token_csrf

templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


def obtener_csrf(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = nuevo_token_csrf()
        request.session["csrf"] = token
    return token


def pop_flash(request: Request) -> list:
    return request.session.pop("flash", [])


def _fecha(valor, desconocida: str = "fecha desconocida") -> str:
    if valor is None:
        return desconocida
    return valor.strftime("%d/%m/%Y")


def _fechahora(valor) -> str:
    return valor.strftime("%d/%m/%Y %H:%M") if isinstance(valor, datetime) else _fecha(valor, "—")


def _iso(valor) -> str:
    return valor.isoformat() if isinstance(valor, date) else ""


templates.env.filters.update(fecha=_fecha, fechahora=_fechahora, iso=_iso)
templates.env.globals.update(
    APP_NOMBRE=APP_NOMBRE, APP_SUBTITULO=APP_SUBTITULO, APP_VERSION=APP_VERSION,
    csrf_token=obtener_csrf, pesos=formatear_pesos, pop_flash=pop_flash,
)
