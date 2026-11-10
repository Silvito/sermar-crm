"""Asignaciones: qué vehículo y qué taxímetro usa cada licencia, con historial.

Reglas: una licencia tiene una asignación vigente; un taxímetro no puede estar en dos licencias a la vez;
un vehículo tampoco, salvo excepción autorizada por un administrador (con motivo); los períodos no se
superponen; instalar o cambiar un taxímetro exige un número de precinto nuevo."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import Asignacion, AsignacionExcepcion, Equipo, Licencia, Usuario, Vehiculo
from app.models.constantes import EstadoEquipo, EstadoLicencia, EstadoVehiculo, UbicacionEquipo
from app.services import auditoria, precintos, propiedad
from app.services.comun import fecha_o_none, limpiar, texto_libre


def vigente(db: Session, licencia_id: int) -> Asignacion | None:
    return db.scalar(select(Asignacion).where(Asignacion.licencia_id == licencia_id, Asignacion.fecha_fin.is_(None)))


def _otras_vigentes(db: Session, campo, valor: int, licencia_id: int) -> list[Asignacion]:
    return list(db.scalars(select(Asignacion).where(campo == valor, Asignacion.fecha_fin.is_(None),
                                                    Asignacion.licencia_id != licencia_id)))


def _verificar_superposicion(db: Session, campo, valor: int, desde: date, licencia_id: int, que: str) -> None:
    """Un período cerrado de otra licencia que termina DESPUÉS del inicio nuevo se superpondría."""
    otras = db.scalars(select(Asignacion).where(campo == valor, Asignacion.fecha_fin.is_not(None),
                                                Asignacion.fecha_fin > desde, Asignacion.licencia_id != licencia_id))
    for o in otras:
        raise ErrorValidacion(f"{que} estuvo en la licencia {o.licencia.numero} hasta el "
                              f"{o.fecha_fin:%d/%m/%Y}: la fecha elegida se superpone con ese período.")


def cambiar(db: Session, licencia: Licencia, *, vehiculo_id: int | None, equipo_id: int | None, fecha,
            actor: Usuario, orden_id: int | None = None, precinto_numero: str | None = None,
            observaciones: str | None = None, motivo_excepcion: str | None = None) -> Asignacion | None:
    """Deja a la licencia con (vehiculo_id, equipo_id). None = sin ese elemento. Devuelve la nueva
    asignación vigente (o None si la licencia queda sin vehículo ni taxímetro)."""
    if licencia.estado == EstadoLicencia.BAJA:
        raise ErrorValidacion("La licencia está dada de baja")
    fecha = fecha_o_none(fecha) or date.today()
    if fecha > date.today():
        raise ErrorValidacion("La fecha no puede ser futura")
    actual = vigente(db, licencia.id)
    cur_v, cur_e = (actual.vehiculo_id, actual.equipo_id) if actual else (None, None)
    if (vehiculo_id, equipo_id) == (cur_v, cur_e):
        raise ErrorValidacion("No hay cambios: la licencia ya tiene ese vehículo y ese taxímetro")
    if actual and actual.fecha_inicio and fecha < actual.fecha_inicio:
        raise ErrorValidacion("La fecha es anterior al inicio de la asignación actual")

    vehiculo = equipo = None
    if vehiculo_id:
        vehiculo = db.get(Vehiculo, vehiculo_id)
        if vehiculo is None or vehiculo.estado != EstadoVehiculo.ACTIVO:
            raise ErrorValidacion("El vehículo no existe o está dado de baja")
    if equipo_id:
        equipo = db.get(Equipo, equipo_id)
        if equipo is None:
            raise ErrorValidacion("El taxímetro no existe")
        if equipo.estado == EstadoEquipo.RETIRADO:
            raise ErrorValidacion("El taxímetro está retirado de servicio")

    conflicto_vehiculo: list[Asignacion] = []
    equipo_nuevo = bool(equipo_id) and equipo_id != cur_e
    if equipo_nuevo:
        otra = _otras_vigentes(db, Asignacion.equipo_id, equipo_id, licencia.id)
        if otra:
            raise ErrorValidacion(f"El taxímetro ya está instalado en la licencia {otra[0].licencia.numero}. "
                                  "Primero hay que retirarlo de esa licencia.")
        _verificar_superposicion(db, Asignacion.equipo_id, equipo_id, fecha, licencia.id, "El taxímetro")
        precintos.validar_numero_nuevo(db, precinto_numero)       # instalación nueva = precinto nuevo
    if vehiculo_id and vehiculo_id != cur_v:
        conflicto_vehiculo = _otras_vigentes(db, Asignacion.vehiculo_id, vehiculo_id, licencia.id)
        if conflicto_vehiculo:
            if not limpiar(motivo_excepcion):
                raise ErrorValidacion(
                    f"El vehículo ya está asignado a la licencia {conflicto_vehiculo[0].licencia.numero}. "
                    "Un administrador puede autorizar una excepción indicando el motivo.")
            if not actor.es_admin:
                raise ErrorValidacion("Solo un administrador puede autorizar que un vehículo tenga dos licencias")
        _verificar_superposicion(db, Asignacion.vehiculo_id, vehiculo_id, fecha, licencia.id, "El vehículo")

    # ---- todo validado: se aplica ----
    if actual:
        actual.fecha_fin = fecha
        actual.orden_fin_id = orden_id
        db.flush()
    if cur_e and cur_e != equipo_id:                              # equipo que sale de la licencia
        saliente = db.get(Equipo, cur_e)
        precintos.retirar_vigente(db, saliente, fecha, "Desinstalación", actor, orden_id)
        saliente.ubicacion = UbicacionEquipo.TALLER
    nueva = None
    if vehiculo_id or equipo_id:
        nueva = Asignacion(licencia_id=licencia.id, vehiculo_id=vehiculo_id, equipo_id=equipo_id, fecha_inicio=fecha,
                           tecnico_id=actor.id, orden_id=orden_id, observaciones=texto_libre(observaciones))
        db.add(nueva)
        db.flush()
        for otra in conflicto_vehiculo:
            db.add(AsignacionExcepcion(asignacion_id=nueva.id, asignacion_conflicto_id=otra.id,
                                       motivo=limpiar(motivo_excepcion), autorizado_por_id=actor.id))
        if equipo_nuevo:
            equipo.ubicacion = UbicacionEquipo.EN_VEHICULO
            precintos.cambiar_precinto(db, equipo, precinto_numero, fecha, "Instalación", actor, orden_id)
            propiedad.asegurar_propietario_desde_titular(db, equipo, licencia, actor)
    auditoria.registrar(db, accion="asignacion.cambiar", usuario=actor, entidad_tipo="licencia", entidad_id=licencia.id,
                        detalle={"vehiculo_id": vehiculo_id, "equipo_id": equipo_id, "fecha": fecha.isoformat(),
                                 "orden_id": orden_id, "excepcion": bool(conflicto_vehiculo)})
    return nueva


def excepciones_de(db: Session, asignacion_ids: list[int]) -> list[AsignacionExcepcion]:
    if not asignacion_ids:
        return []
    return list(db.scalars(select(AsignacionExcepcion).where(AsignacionExcepcion.asignacion_id.in_(asignacion_ids))))
