from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.seguridad import tokens_iguales
from app.models import Usuario
from app.models.constantes import Rol


class NoAutenticado(Exception):
    pass


def usuario_actual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    uid = request.session.get("usuario_id")
    if uid:
        usuario = db.get(Usuario, uid)
        if usuario and usuario.activo and usuario.sesion_version == request.session.get("sv"):
            return usuario
        request.session.clear()
    raise NoAutenticado()


def requiere_admin(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
    if usuario.rol != Rol.ADMIN:
        raise HTTPException(403, "Esta función requiere rol administrador")
    return usuario


async def verificar_csrf(request: Request) -> None:
    """Token CSRF: encabezado X-CSRF-Token (HTMX/fetch) o campo oculto csrf_token (formularios)."""
    token = request.headers.get("X-CSRF-Token")
    if not token:
        try:
            token = (await request.form()).get("csrf_token")
        except Exception:
            token = None
    if not tokens_iguales(request.session.get("csrf"), token):
        raise HTTPException(403, "Token CSRF inválido")
