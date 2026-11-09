from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Usuario, Vehiculo
from app.models.constantes import EstadoVehiculo
from app.services import vehiculos as svc

router = APIRouter(prefix="/vehiculos", dependencies=[Depends(usuario_actual)])


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, pagina_de(request))
    plantilla = "vehiculos/_tabla.html" if es_htmx(request) else "vehiculos/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, seccion="vehiculos",
                  estados=EstadoVehiculo.TODOS)


@router.get("/nuevo")
def nuevo(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "vehiculos/form.html", usuario, datos={}, error=None, seccion="vehiculos",
                  titulo="Nuevo vehículo", vehiculo=None, estados=EstadoVehiculo.TODOS)


@router.post("/nuevo", dependencies=[Depends(verificar_csrf)])
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    v, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "vehiculos/form.html", usuario, 422, datos=datos, error=error, seccion="vehiculos",
                      titulo="Nuevo vehículo", vehiculo=None, estados=EstadoVehiculo.TODOS)
    flash(request, "Vehículo creado.")
    return RedirectResponse(f"/vehiculos/{v.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    v = o404(db, Vehiculo, id_)
    return render(request, "vehiculos/detalle.html", usuario, vehiculo=v, seccion="vehiculos",
                  asignaciones=svc.historial_asignaciones(db, id_))


@router.get("/{id_}/editar")
def editar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    v = o404(db, Vehiculo, id_)
    return render(request, "vehiculos/form.html", usuario, datos=vars(v), error=None, seccion="vehiculos",
                  titulo="Editar vehículo", vehiculo=v, estados=EstadoVehiculo.TODOS)


@router.post("/{id_}/editar", dependencies=[Depends(verificar_csrf)])
def guardar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    v = o404(db, Vehiculo, id_)
    _, error = intentar(db, lambda: svc.actualizar(db, v, datos, usuario))
    if error:
        return render(request, "vehiculos/form.html", usuario, 422, datos=datos, error=error, seccion="vehiculos",
                      titulo="Editar vehículo", vehiculo=v, estados=EstadoVehiculo.TODOS)
    flash(request, "Cambios guardados.")
    return RedirectResponse(f"/vehiculos/{id_}", 303)
