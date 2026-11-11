"""Asignaciones: qué vehículos y taxímetros usa cada licencia, con historial.

Una licencia puede tener VARIAS «unidades» vigentes a la vez (cada una: un vehículo, un taxímetro o ambos).
Reglas: un taxímetro no puede estar en dos lugares a la vez; un vehículo tampoco, salvo excepción
autorizada por un administrador (con motivo) y nunca repetido dentro de la misma licencia; los períodos
no se superponen; instalar o cambiar un taxímetro exige un número de precinto nuevo."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import Asignacion, AsignacionExcepcion, Equipo, Licencia, Usuario, Vehiculo
from app.models.constantes import EstadoEquipo, EstadoLicencia, EstadoVehiculo, UbicacionEquipo
from app.services import auditoria, precintos, propiedad
from app.services.comun import fecha_o_none, limpiar, texto_libre


def unidades_vigentes(db: Session, licencia_id: int) -> list[Asignacion]:
    """Todas las unidades (vehículo y/o taxímetro) en servicio hoy en la licencia."""
    return list(db.scalars(select(Asignacion).where(Asignacion.licencia_id == licencia_id, Asignacion.fecha_fin.is_(None))
                           .order_by(Asignacion.id)))


def vigente(db: Session, licencia_id: int) -> Asignacion | None:
    """Compatibilidad: la unidad vigente (la primera, si la licencia tiene varias)."""
    unidades = unidades_vigentes(db, licencia_id)
    return unidades[0] if unidades else None


def _otras_vigentes(db: Session, campo, valor: int, excluir_id: int | None) -> list[Asignacion]:
    return list(db.scalars(select(Asignacion).where(campo == valor, Asignacion.fecha_fin.is_(None),
                                                    Asignacion.id != (excluir_id or 0))))


def _verificar_superposicion(db: Session, campo, valor: int, desde: date, excluir_id: int | None, que: str) -> None:
    """Un período cerrado que termina DESPUÉS del inicio nuevo se superpondría."""
    otras = db.scalars(select(Asignacion).where(campo == valor, Asignacion.fecha_fin.is_not(None),
                                                Asignacion.fecha_fin > desde, Asignacion.id != (excluir_id or 0)))
    for o in otras:
        raise ErrorValidacion(f"{que} estuvo en la licencia {o.licencia.numero} hasta el "
                              f"{o.fecha_fin:%d/%m/%Y}: la fecha elegida se superpone con ese período.")


def _elegir_unidad(db: Session, licencia: Licencia, asignacion_id: int | None, agregar: bool) -> Asignacion | None:
    unidades = unidades_vigentes(db, licencia.id)
    if agregar:
        if asignacion_id:
            raise ErrorValidacion("Indique una unidad a modificar o agregue una nueva, no ambas cosas")
        return None
    if asignacion_id:
        for u in unidades:
            if u.id == asignacion_id:
                return u
        raise ErrorValidacion("La unidad elegida no pertenece a esta licencia o ya no está vigente")
    if len(unidades) > 1:
        raise ErrorValidacion("La licencia tiene varias unidades (vehículo/taxímetro): elija cuál modificar "
                              "o agregue una unidad nueva.")
    return unidades[0] if unidades else None


def cambiar(db: Session, licencia: Licencia, *, vehiculo_id: int | None, equipo_id: int | None, fecha,
            actor: Usuario, orden_id: int | None = None, precinto_numero: str | None = None,
            observaciones: str | None = None, motivo_excepcion: str | None = None,
            asignacion_id: int | None = None, agregar: bool = False) -> Asignacion | None:
    """Agrega una unidad a la licencia (agregar=True) o modifica la indicada (asignacion_id).
    Sin ninguna de las dos: si la licencia tiene 0 o 1 unidad se opera sobre ella; con varias, se pide elegir.
    La unidad queda con (vehiculo_id, equipo_id); None = sin ese elemento. Devuelve la unidad vigente
    resultante (o None si la unidad se retiró por completo)."""
    if licencia.estado == EstadoLicencia.BAJA:
        raise ErrorValidacion("La licencia está dada de baja")
    fecha = fecha_o_none(fecha) or date.today()
    if fecha > date.today():
        raise ErrorValidacion("La fecha no puede ser futura")
    actual = _elegir_unidad(db, licencia, asignacion_id, agregar)
    cur_v, cur_e = (actual.vehiculo_id, actual.equipo_id) if actual else (None, None)
    if (vehiculo_id, equipo_id) == (cur_v, cur_e):
        raise ErrorValidacion("Elija el vehículo o el taxímetro que se agrega" if actual is None
                              else "No hay cambios: la unidad ya tiene ese vehículo y ese taxímetro")
    if actual and actual.fecha_inicio and fecha < actual.fecha_inicio:
        raise ErrorValidacion("La fecha es anterior al inicio de la asignación actual")
    excluir = actual.id if actual else None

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
        otra = _otras_vigentes(db, Asignacion.equipo_id, equipo_id, excluir)
        if otra:
            donde = ("en otra unidad de esta misma licencia" if otra[0].licencia_id == licencia.id
                     else f"en la licencia {otra[0].licencia.numero}")
            raise ErrorValidacion(f"El taxímetro ya está instalado {donde}. Primero hay que retirarlo de ahí.")
        _verificar_superposicion(db, Asignacion.equipo_id, equipo_id, fecha, excluir, "El taxímetro")
        precintos.validar_numero_nuevo(db, precinto_numero)       # instalación nueva = precinto nuevo
    if vehiculo_id and vehiculo_id != cur_v:
        conflicto_vehiculo = _otras_vigentes(db, Asignacion.vehiculo_id, vehiculo_id, excluir)
        if any(o.licencia_id == licencia.id for o in conflicto_vehiculo):
            raise ErrorValidacion("Ese vehículo ya figura en otra unidad de esta misma licencia")
        if conflicto_vehiculo:
            if not limpiar(motivo_excepcion):
                raise ErrorValidacion(
                    f"El vehículo ya está asignado a la licencia {conflicto_vehiculo[0].licencia.numero}. "
                    "Un administrador puede autorizar una excepción indicando el motivo.")
            if not actor.es_admin:
                raise ErrorValidacion("Solo un administrador puede autorizar que un vehículo tenga dos licencias")
        _verificar_superposicion(db, Asignacion.vehiculo_id, vehiculo_id, fecha, excluir, "El vehículo")

    # ---- todo validado: se aplica ----
    if actual:
        actual.fecha_fin = fecha
        actual.orden_fin_id = orden_id
        db.flush()
    if cur_e and cur_e != equipo_id:                              # equipo que sale de la unidad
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
                                 "orden_id": orden_id, "excepcion": bool(conflicto_vehiculo),
                                 "unidad_anterior": actual.id if actual else None, "agregada": actual is None})
    return nueva


def retirar_unidad(db: Session, licencia: Licencia, asignacion_id: int, fecha, actor: Usuario,
                   orden_id: int | None = None) -> None:
    """Retira una unidad completa (vehículo y taxímetro) de la licencia. El historial se conserva."""
    cambiar(db, licencia, vehiculo_id=None, equipo_id=None, fecha=fecha, actor=actor, orden_id=orden_id,
            asignacion_id=asignacion_id)


def excepciones_de(db: Session, asignacion_ids: list[int]) -> list[AsignacionExcepcion]:
    if not asignacion_ids:
        return []
    return list(db.scalars(select(AsignacionExcepcion).where(AsignacionExcepcion.asignacion_id.in_(asignacion_ids))))
