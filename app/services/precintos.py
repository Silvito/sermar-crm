"""Precintos. Regla del taller (0.8.0): solo importa el ÚLTIMO número colocado en cada reloj.

Hay una sola fila en uso por taxímetro (la que tiene fecha_retiro NULL), que se sobrescribe al cargar otro número; el
anterior queda únicamente en el registro de actividad. Los números se pueden repetir (el proveedor los repite).
Las filas retiradas que dejaron las versiones anteriores se conservan en la base, pero no se muestran ni se modifican."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.core.errores import ErrorValidacion
from app.models import Equipo, Precinto, Usuario
from app.models.constantes import Origen
from app.services import auditoria
from app.services.comun import fecha_o_none, limpiar


def id_ultimo(equipo_id):
    """Subconsulta con el id del último precinto de un taxímetro (sirve para unir tablas en los listados).
    Si no hay fila en uso (reloj desinstalado con una versión anterior), vale la última que se retiró."""
    p = aliased(Precinto)
    return (select(p.id).where(p.equipo_id == equipo_id)
            .order_by(p.fecha_retiro.is_(None).desc(), p.fecha_retiro.desc(), p.id.desc()).limit(1)
            .correlate_except(p).scalar_subquery())


def ultimo(db: Session, equipo_id: int) -> Precinto | None:
    return db.scalar(select(Precinto).where(Precinto.id == id_ultimo(equipo_id)))


def cambiar_precinto(db: Session, equipo: Equipo, numero: str | None, fecha=None, motivo: str | None = None,
                     actor: Usuario | None = None, orden_id: int | None = None) -> Precinto:
    """Guarda el último número colocado en el reloj. Solo hace falta el número; sin fecha, vale la de hoy."""
    numero = limpiar(numero)
    if not numero:
        raise ErrorValidacion("Ingrese el número del precinto")
    fecha = fecha_o_none(fecha) or date.today()
    anterior = ultimo(db, equipo.id)
    actual = anterior if anterior is not None and anterior.fecha_retiro is None else None
    detalle = {"numero": numero, "anterior": anterior.numero if anterior else None,
               "motivo": limpiar(motivo), "orden_id": orden_id}
    if actual is None:                       # primer precinto, o solo hay filas retiradas (no se tocan)
        actual = Precinto(equipo_id=equipo.id)
        db.add(actual)
    actual.numero, actual.fecha_colocacion, actual.motivo = numero, fecha, limpiar(motivo)
    actual.tecnico_id, actual.orden_id = actor.id if actor else None, orden_id
    actual.origen, actual.observaciones = Origen.MANUAL, None
    db.flush()
    auditoria.registrar(db, accion="precinto.colocar", usuario=actor, entidad_tipo="equipo", entidad_id=equipo.id,
                        detalle=detalle)
    return actual
