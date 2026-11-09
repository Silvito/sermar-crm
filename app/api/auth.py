from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import usuario_actual
from app.core.db import get_db
from app.core.errores import ErrorAutenticacion
from app.core.seguridad import tokens_iguales
from app.core.web import obtener_csrf, templates
from app.models import Usuario
from app.services import auditoria, dashboard, usuarios
from app.services.backup import estado_destino_externo, fecha_ultimo_backup

router = APIRouter()


def _destino_seguro(destino: str | None) -> str:
    """Solo rutas internas ('/algo'); evita redirecciones a otros sitios."""
    if destino and destino.startswith("/") and not destino.startswith("//") and "\\" not in destino:
        return destino
    return "/"


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/salud", include_in_schema=False)
def salud():
    return {"estado": "ok"}


@router.get("/login")
def login_form(request: Request, next: str | None = None):
    if request.session.get("usuario_id"):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"error": None, "next": _destino_seguro(next)})


@router.post("/login")
def login_enviar(request: Request, username: str = Form(""), password: str = Form(""),
                 csrf_token: str = Form(""), next: str = Form("/"), db: Session = Depends(get_db)):
    if not tokens_iguales(request.session.get("csrf"), csrf_token):
        request.session.clear()
        return templates.TemplateResponse(
            request, "login.html",
            {"error": "La página venció. Intente nuevamente.", "next": _destino_seguro(next)}, status_code=400)
    try:
        usuario = usuarios.autenticar(db, username, password, ip=_ip(request))
    except ErrorAutenticacion as exc:
        return templates.TemplateResponse(
            request, "login.html", {"error": exc.mensaje, "next": _destino_seguro(next)}, status_code=401)
    request.session.clear()  # nueva sesión: evita fijación de sesión
    request.session["usuario_id"] = usuario.id
    request.session["sv"] = usuario.sesion_version
    obtener_csrf(request)
    return RedirectResponse(_destino_seguro(next), status_code=303)


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form(""), db: Session = Depends(get_db)):
    if tokens_iguales(request.session.get("csrf"), csrf_token):
        uid = request.session.get("usuario_id")
        if uid:
            auditoria.registrar(db, accion="logout", usuario=db.get(Usuario, uid), ip=_ip(request))
            db.commit()
        request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/")
def inicio(request: Request, usuario: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "inicio.html", {
        "usuario": usuario, "seccion": "inicio", "ind": dashboard.indicadores(db),
        "ultimo_backup": fecha_ultimo_backup(), "externo": estado_destino_externo(),
    })
