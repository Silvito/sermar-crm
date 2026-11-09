from __future__ import annotations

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


templates.env.globals.update(
    APP_NOMBRE=APP_NOMBRE, APP_SUBTITULO=APP_SUBTITULO, APP_VERSION=APP_VERSION,
    csrf_token=obtener_csrf, pesos=formatear_pesos,
)
