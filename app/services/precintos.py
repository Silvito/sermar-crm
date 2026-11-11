"""Precintos. Regla del taller: un taxímetro lleva UN solo precinto vigente, y se cambia cada vez
que se cambia la tarifa o se hace una instalación nueva. Los anteriores quedan en el historial."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo
from app.models import Equipo, Precinto, Usuario
from app.services import auditoria
from app.services.comun import fecha_o_none, limpiar, texto_libre


def vigente(db: Session, equipo_id: int) -> Precinto | None:
    return db.scalar(select(Precinto).where(Precinto.equipo_id == equipo_id, Precinto.fecha_retiro.is_(None)))


def validar_numero_nuevo(db: Session, numero: str | None) -> str:
    numero = limpiar(numero)
    clave = normalizar_codigo(numero)
    if not clave:
        raise ErrorValidacion("Ingrese el número del precinto nuevo")
    usado = db.scalar(select(Precinto).where(Precinto.numero_normalizado == clave))
    if usado:
        raise ErrorValidacion(f"El precinto {numero} ya fue registrado antes (taxímetro n.º {usado.equipo_id}). "
                              "Cada número de precinto se usa una sola vez.")
    return numero


def retirar_vigente(db: Session, equipo: Equipo, fecha: date, motivo: str, actor: Usuario | None = None,
                    orden_id: int | None = None) -> Precinto | None:
    actual = vigente(db, equipo.id)
    if actual is None:
        return None
    if actual.fecha_colocacion and fecha < actual.fecha_colocacion:
        raise ErrorValidacion("La fecha de retiro es anterior a la colocación del precinto actual")
    actual.fecha_retiro = fecha
    actual.motivo = actual.motivo or f"Retirado: {motivo}"
    db.flush()
    auditoria.registrar(db, accion="precinto.retirar", usuario=actor, entidad_tipo="equipo", entidad_id=equipo.id,
                        detalle={"numero": actual.numero, "motivo": motivo, "orden_id": orden_id})
    return actual


def cambiar_precinto(db: Session, equipo: Equipo, numero: str | None, fecha, motivo: str | None,
                     actor: Usuario | None = None, orden_id: int | None = None,
                     observaciones: str | None = None) -> Precinto:
    """Retira el precinto vigente (si hay) y registra el nuevo con la misma fecha."""
    numero = validar_numero_nuevo(db, numero)
    fecha = fecha_o_none(fecha) or date.today()
    if fecha > date.today():
        raise ErrorValidacion("La fecha del precinto no puede ser futura")
    motivo = limpiar(motivo) or "Cambio de precinto"
    retirar_vigente(db, equipo, fecha, motivo, actor, orden_id)
    nuevo = Precinto(equipo_id=equipo.id, numero=numero, fecha_colocacion=fecha, motivo=motivo,
                     tecnico_id=actor.id if actor else None, orden_id=orden_id,
                     observaciones=texto_libre(observaciones))
    db.add(nuevo)
    db.flush()
    auditoria.registrar(db, accion="precinto.colocar", usuario=actor, entidad_tipo="equipo", entidad_id=equipo.id,
                        detalle={"numero": numero, "motivo": motivo, "orden_id": orden_id})
    return nuevo
