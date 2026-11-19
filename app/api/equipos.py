from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Equipo, Usuario
from app.models.constantes import EstadoEquipo, UbicacionEquipo
from app.services import certificados_precinto as svc_precintados, equipos as svc, ordenes as svc_ordenes, precintos, transacciones

router = APIRouter(prefix="/equipos", dependencies=[Depends(usuario_actual)])
_OPCIONES = dict(estados=EstadoEquipo.TODOS, ubicaciones=UbicacionEquipo.TODOS, marcas=svc.MARCAS_CONOCIDAS)


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", marca: str = "", revision: str = "",
          db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, marca or None, revision == "1", pagina_de(request))
    plantilla = "equipos/_tabla.html" if es_htmx(request) else "equipos/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, marca=marca, revision=revision,
                  seccion="equipos", **_OPCIONES)


@router.get("/nuevo")
def nuevo(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "equipos/form.html", usuario, datos={}, error=None, seccion="equipos",
                  titulo="Nuevo taxímetro", equipo=None, **_OPCIONES)


@router.post("/nuevo", dependencies=[Depends(verificar_csrf)])
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    e, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "equipos/form.html", usuario, 422, datos=datos, error=error, seccion="equipos",
                      titulo="Nuevo taxímetro", equipo=None, **_OPCIONES)
    flash(request, "Taxímetro creado.")
    if e.requiere_revision:
        flash(request, "Ese ID_RELOJ ya existe en otro equipo: quedó marcado para revisar.", "aviso")
    return RedirectResponse(f"/equipos/{e.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    e = o404(db, Equipo, id_)
    from sqlalchemy import select
    from app.models import Equipo as E
    mismos = list(db.scalars(select(E).where(E.id_reloj_normalizado == e.id_reloj_normalizado, E.id != e.id))) \
        if e.id_reloj_normalizado else []
    return render(request, "equipos/detalle.html", usuario, equipo=e, seccion="equipos", mismos=mismos,
                  propiedad=svc.historial_propiedad(db, id_), asignaciones=svc.historial_asignaciones(db, id_),
                  precintos=svc.historial_precintos(db, id_), transacciones=transacciones.transacciones_de_equipo(db, id_),
                  ordenes=svc_ordenes.listar(db, equipo_id=id_).items,
                  certificados_precinto=svc_precintados.de_equipo(db, id_))


@router.post("/{id_}/precinto", dependencies=[Depends(verificar_csrf)])
def cambiar_precinto(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                     usuario: Usuario = Depends(usuario_actual)):
    e = o404(db, Equipo, id_)
    r, *_ = ejecutar(request, db, lambda: precintos.cambiar_precinto(db, e, datos.get("numero"), datos.get("fecha"),
                                                                    datos.get("motivo"), usuario),
                     "Precinto nuevo registrado; el anterior quedó en el historial.", f"/equipos/{id_}")
    return r


@router.get("/{id_}/editar")
def editar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    e = o404(db, Equipo, id_)
    return render(request, "equipos/form.html", usuario, datos=vars(e), error=None, seccion="equipos",
                  titulo="Editar taxímetro", equipo=e, **_OPCIONES)


@router.post("/{id_}/editar", dependencies=[Depends(verificar_csrf)])
def guardar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    e = o404(db, Equipo, id_)
    _, error = intentar(db, lambda: svc.actualizar(db, e, datos, usuario))
    if error:
        return render(request, "equipos/form.html", usuario, 422, datos=datos, error=error, seccion="equipos",
                      titulo="Editar taxímetro", equipo=e, **_OPCIONES)
    flash(request, "Cambios guardados.")
    return RedirectResponse(f"/equipos/{id_}", 303)
