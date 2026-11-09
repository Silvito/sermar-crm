"""Piezas comunes de las rutas: formularios, mensajes, errores, render."""
from __future__ import annotations

from fastapi import HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.web import templates
from app.models import Usuario


async def form_datos(request: Request) -> dict:
    """Campos de texto del formulario como diccionario."""
    return {k: v for k, v in (await request.form()).items() if isinstance(v, str)}


def flash(request: Request, texto: str, nivel: str = "ok") -> None:
    request.session.setdefault("flash", []).append([nivel, texto])


def o404(db: Session, modelo, id_: int):
    obj = db.get(modelo, id_)
    if obj is None:
        raise HTTPException(404, "No se encontró el registro pedido")
    return obj


def intentar(db: Session, accion):
    """Ejecuta accion() y confirma. -> (resultado, mensaje_de_error)."""
    try:
        resultado = accion()
        db.commit()
        return resultado, None
    except ErrorValidacion as exc:
        db.rollback()
        return None, exc.mensaje
    except IntegrityError:
        db.rollback()
        return None, "No se pudo guardar: el dato choca con otro registro existente."


def render(request: Request, plantilla: str, usuario: Usuario, status_code: int = 200, **contexto):
    return templates.TemplateResponse(request, plantilla, {"usuario": usuario, **contexto},
                                      status_code=status_code)


def pagina_de(request: Request) -> int:
    try:
        return max(1, int(request.query_params.get("pagina", 1)))
    except ValueError:
        return 1


def es_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true" and not request.headers.get("HX-Boosted")
