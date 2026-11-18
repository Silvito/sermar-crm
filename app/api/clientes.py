from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Entidad, Usuario
from app.models.constantes import EstadoEntidad
from app.services import entidades as svc, ordenes as svc_ordenes, pagos, presupuestos as svc_pres, tarifadas

router = APIRouter(prefix="/clientes", dependencies=[Depends(usuario_actual)])


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, pagina_de(request))
    plantilla = "clientes/_tabla.html" if es_htmx(request) else "clientes/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, seccion="clientes",
                  estados=EstadoEntidad.TODOS)


@router.get("/nuevo")
def nuevo(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "clientes/form.html", usuario, datos={}, error=None, seccion="clientes",
                  titulo="Nuevo cliente", entidad=None)


@router.post("/nuevo", dependencies=[Depends(verificar_csrf)])
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    entidad, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "clientes/form.html", usuario, 422, datos=datos, error=error, seccion="clientes",
                      titulo="Nuevo cliente", entidad=None)
    flash(request, "Cliente creado.")
    return RedirectResponse(f"/clientes/{entidad.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    entidad = o404(db, Entidad, id_)
    return render(request, "clientes/detalle.html", usuario, entidad=entidad, seccion="clientes",
                  licencias=svc.licencias_de(db, id_), equipos=svc.equipos_de(db, id_),
                  unidades=svc.unidades_de(db, id_), ordenes=svc_ordenes.listar(db, entidad_id=id_).items,
                  presupuestos=svc_pres.listar(db, entidad_id=id_).items,
                  deuda=sum(f["saldo"] for f in pagos.pendientes(db, id_)),
                  certificados=tarifadas.certificados_de_cliente(db, id_), etiquetas_certificado=tarifadas.ETIQUETA_ESTADO)


@router.get("/{id_}/editar")
def editar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    entidad = o404(db, Entidad, id_)
    return render(request, "clientes/form.html", usuario, datos=vars(entidad), error=None, seccion="clientes",
                  titulo="Editar cliente", entidad=entidad, estados=EstadoEntidad.TODOS)


@router.post("/{id_}/editar", dependencies=[Depends(verificar_csrf)])
def guardar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    entidad = o404(db, Entidad, id_)
    _, error = intentar(db, lambda: svc.actualizar(db, entidad, datos, usuario))
    if error:
        return render(request, "clientes/form.html", usuario, 422, datos=datos, error=error, seccion="clientes",
                      titulo="Editar cliente", entidad=entidad, estados=EstadoEntidad.TODOS)
    flash(request, "Cambios guardados.")
    return RedirectResponse(f"/clientes/{id_}", 303)
