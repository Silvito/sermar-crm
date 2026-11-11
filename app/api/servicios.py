from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, flash, form_datos, intentar, o404, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Servicio, Usuario
from app.services import servicios as svc

router = APIRouter(prefix="/servicios", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


@router.get("")
def lista(request: Request, q: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "servicios/lista.html", usuario, filas=svc.listar(db, q), q=q, seccion="servicios")


@router.get("/nuevo")
def nuevo(request: Request, usuario: Usuario = Depends(requiere_admin)):
    return render(request, "servicios/form.html", usuario, datos={}, error=None, seccion="servicios", servicio=None)


@router.post("/nuevo", dependencies=CSRF)
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(requiere_admin)):
    s, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "servicios/form.html", usuario, 422, datos=datos, error=error, seccion="servicios", servicio=None)
    flash(request, "Servicio creado.")
    return RedirectResponse(f"/servicios/{s.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    s = o404(db, Servicio, id_)
    return render(request, "servicios/detalle.html", usuario, s=s, seccion="servicios", vigente=svc.precio_vigente(db, id_))


@router.post("/{id_}/editar", dependencies=CSRF)
def editar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(requiere_admin)):
    s = o404(db, Servicio, id_)
    r, *_ = ejecutar(request, db, lambda: svc.actualizar(db, s, datos, usuario), "Cambios guardados.", f"/servicios/{id_}")
    return r


@router.post("/{id_}/precio", dependencies=CSRF)
def precio(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(requiere_admin)):
    s = o404(db, Servicio, id_)
    r, *_ = ejecutar(request, db, lambda: svc.cambiar_precio(db, s, datos.get("precio"), datos.get("desde"), usuario),
                     "Precio actualizado. Las órdenes y presupuestos ya cargados conservan su precio.", f"/servicios/{id_}")
    return r
