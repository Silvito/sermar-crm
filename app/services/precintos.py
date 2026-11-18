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


MARCA_CORRECCION = "Corrige el precinto"      # comienzo de `observaciones` de un registro hecho por corregir_historico


def es_correccion_historica(p: Precinto) -> bool:
    """True si el registro corrige un número mal registrado (no es un precinto colocado de verdad en ese momento)."""
    return (p.observaciones or "").startswith(MARCA_CORRECCION)


def corregir_historico(db: Session, anterior: Precinto, numero: str | None, fecha, motivo: str | None,
                       actor: Usuario | None = None, orden_id: int | None = None) -> Precinto:
    """Corrige un precinto que ya NO está vigente (lo retiró un trabajo posterior: reparación, reinstalación…), p. ej.
    un número mal tipeado. Se registra el número correcto en el mismo período (colocación y retiro) que el registro
    equivocado, que queda en el historial sin cambios. El precinto vigente del taxímetro no se toca.
    Solo se corrige el último precinto que registró la orden: uno que la propia orden ya reemplazó, no."""
    if anterior.fecha_retiro is None:
        raise ErrorValidacion("Ese precinto sigue vigente: se cambia con el registro común de precinto")
    if anterior.orden_id and db.scalar(select(Precinto.id).where(Precinto.orden_id == anterior.orden_id,
                                                                 Precinto.equipo_id == anterior.equipo_id,
                                                                 Precinto.id > anterior.id).limit(1)):
        raise ErrorValidacion(f"El precinto {anterior.numero} ya fue reemplazado en la propia orden y no está "
                              "vigente: corrija el último precinto que registró la orden.")
    numero = validar_numero_nuevo(db, numero)
    fecha = fecha_o_none(fecha) or anterior.fecha_colocacion
    if fecha is None:
        raise ErrorValidacion("Indique la fecha en que se colocó el precinto")
    if fecha > date.today():
        raise ErrorValidacion("La fecha del precinto no puede ser futura")
    if fecha > anterior.fecha_retiro:
        raise ErrorValidacion(f"La fecha de colocación no puede ser posterior al retiro del precinto {anterior.numero} "
                              f"({anterior.fecha_retiro:%d/%m/%Y})")
    motivo = limpiar(motivo) or f"Corrección del precinto {anterior.numero}"
    corregido = Precinto(equipo_id=anterior.equipo_id, numero=numero, fecha_colocacion=fecha,
                         fecha_retiro=anterior.fecha_retiro, motivo=motivo, tecnico_id=actor.id if actor else None,
                         orden_id=orden_id,
                         observaciones=f"{MARCA_CORRECCION} {anterior.numero} (registrado por error). Ya estaba "
                                       "retirado por un trabajo posterior: el precinto vigente no se modificó.")
    db.add(corregido)
    db.flush()
    actual = vigente(db, anterior.equipo_id)
    auditoria.registrar(db, accion="precinto.corregir", usuario=actor, entidad_tipo="equipo",
                        entidad_id=anterior.equipo_id,
                        detalle={"anterior": anterior.numero, "anterior_id": anterior.id, "numero": numero,
                                 "nuevo_id": corregido.id, "fecha_colocacion": fecha.isoformat(),
                                 "fecha_retiro": anterior.fecha_retiro.isoformat(), "motivo": motivo,
                                 "orden_id": orden_id, "vigente_sin_cambios": actual.numero if actual else None})
    return corregido
