from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, opciones, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Entidad, Licencia, Usuario
from app.models.constantes import EstadoEntidad, EstadoLicencia
from app.services import asignaciones, licencias as svc, precintos as precintos_svc

router = APIRouter(prefix="/licencias", dependencies=[Depends(usuario_actual)])


def _titulares_posibles(db: Session):
    return list(db.scalars(select(Entidad).where(Entidad.es_propia.is_(False), Entidad.estado == EstadoEntidad.ACTIVO)
                           .order_by(Entidad.nombre_normalizado)))


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, pagina_de(request))
    plantilla = "licencias/_tabla.html" if es_htmx(request) else "licencias/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, seccion="licencias",
                  estados=EstadoLicencia.TODOS)


@router.get("/nueva")
def nueva(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "licencias/form.html", usuario, datos={}, error=None, seccion="licencias",
                  titulares=_titulares_posibles(db), estados=EstadoLicencia.TODOS)


@router.post("/nueva", dependencies=[Depends(verificar_csrf)])
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    licencia, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "licencias/form.html", usuario, 422, datos=datos, error=error, seccion="licencias",
                      titulares=_titulares_posibles(db), estados=EstadoLicencia.TODOS)
    flash(request, "Licencia creada.")
    return RedirectResponse(f"/licencias/{licencia.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual),
            error: str | None = None):
    licencia = o404(db, Licencia, id_)
    historial = svc.historial_asignaciones(db, id_)
    unidades = [{"a": a, "precinto": precintos_svc.vigente(db, a.equipo_id) if a.equipo_id else None}
                for a in asignaciones.unidades_vigentes(db, id_)]
    return render(request, "licencias/detalle.html", usuario, licencia=licencia, seccion="licencias",
                  titulares=svc.historial_titulares(db, id_), asignaciones=historial, unidades=unidades,
                  posibles=_titulares_posibles(db), estados=EstadoLicencia.TODOS, error=error,
                  excepciones={e.asignacion_id: e for e in asignaciones.excepciones_de(db, [a.id for a in historial])},
                  **{k: v for k, v in opciones(db).items() if k in ("equipos_op", "vehiculos_op")})


@router.post("/{id_}/editar", dependencies=[Depends(verificar_csrf)])
def guardar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    licencia = o404(db, Licencia, id_)
    _, error = intentar(db, lambda: svc.actualizar(db, licencia, datos, usuario))
    flash(request, error or "Cambios guardados.", "error" if error else "ok")
    return RedirectResponse(f"/licencias/{id_}", 303)


def _id(valor):
    return int(valor) if str(valor or "").strip().isdigit() else None


@router.post("/{id_}/asignacion", dependencies=[Depends(verificar_csrf)])
def cambiar_asignacion(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                       usuario: Usuario = Depends(usuario_actual)):
    """Agrega una unidad (agregar=1) o modifica la indicada (asignacion_id)."""
    licencia = o404(db, Licencia, id_)
    r, *_ = ejecutar(request, db, lambda: asignaciones.cambiar(
        db, licencia, vehiculo_id=_id(datos.get("vehiculo_id")), equipo_id=_id(datos.get("equipo_id")),
        fecha=datos.get("fecha"), actor=usuario, precinto_numero=datos.get("precinto"),
        motivo_excepcion=datos.get("motivo_excepcion"), asignacion_id=_id(datos.get("asignacion_id")),
        agregar=datos.get("agregar") == "1"), "Cambio registrado. El historial anterior se conservó.",
        f"/licencias/{id_}")
    return r


@router.post("/{id_}/retirar-unidad", dependencies=[Depends(verificar_csrf)])
def retirar_unidad(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                   usuario: Usuario = Depends(usuario_actual)):
    licencia = o404(db, Licencia, id_)
    r, *_ = ejecutar(request, db, lambda: asignaciones.retirar_unidad(
        db, licencia, _id(datos.get("asignacion_id")) or 0, datos.get("fecha"), usuario),
        "Unidad retirada de la licencia. El historial se conservó.", f"/licencias/{id_}")
    return r


@router.post("/{id_}/cambiar-titular", dependencies=[Depends(verificar_csrf)])
def cambiar_titular(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                    usuario: Usuario = Depends(usuario_actual)):
    licencia = o404(db, Licencia, id_)

    def accion():
        if not datos.get("titular_id"):
            from app.core.errores import ErrorValidacion
            raise ErrorValidacion("Elija el nuevo titular")
        return svc.cambiar_titular(db, licencia, int(datos["titular_id"]), datos.get("fecha"),
                                   datos.get("motivo"), usuario)

    _, error = intentar(db, accion)
    flash(request, error or "Titular actualizado. El anterior quedó en el historial.", "error" if error else "ok")
    return RedirectResponse(f"/licencias/{id_}", 303)
