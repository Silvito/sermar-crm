"""Propiedad de los taxímetros (independiente de su instalación y de su ubicación física).

Regla del taller: el dueño de un taxímetro instalado es el titular de la licencia donde está.
Si hay una venta u otra situación en que el dueño es otro, se respeta y se deja un aviso."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import Entidad, Equipo, Licencia, LicenciaTitular, PropiedadEquipo, Usuario
from app.services import alertas, auditoria
from app.services.comun import fecha_o_none, limpiar

MOTIVO_TITULAR = "Titular de la licencia asignada"


def vigente(db: Session, equipo_id: int) -> PropiedadEquipo | None:
    return db.scalar(select(PropiedadEquipo).where(PropiedadEquipo.equipo_id == equipo_id,
                                                   PropiedadEquipo.fecha_fin.is_(None)))


def entidad_propia(db: Session) -> Entidad:
    sermar = db.scalar(select(Entidad).where(Entidad.es_propia.is_(True)))
    if sermar is None:
        raise ErrorValidacion("No existe la entidad SERMAR en el sistema")
    return sermar


def transferir(db: Session, equipo: Equipo, nuevo_id: int, fecha, motivo: str | None,
               actor: Usuario | None = None, transaccion_id: int | None = None) -> PropiedadEquipo:
    """Cierra la propiedad vigente y abre otra. No sobrescribe a los propietarios anteriores."""
    if db.get(Entidad, nuevo_id) is None:
        raise ErrorValidacion("El nuevo propietario no existe")
    fecha = fecha_o_none(fecha) or date.today()
    actual = vigente(db, equipo.id)
    if actual:
        if actual.entidad_id == nuevo_id:
            raise ErrorValidacion("Esa persona ya es la propietaria actual del taxímetro")
        if actual.fecha_inicio and fecha < actual.fecha_inicio:
            raise ErrorValidacion("La fecha es anterior al inicio de la propiedad actual")
        actual.fecha_fin = fecha
        db.flush()
    nueva = PropiedadEquipo(equipo_id=equipo.id, entidad_id=nuevo_id, fecha_inicio=fecha,
                            motivo=limpiar(motivo), transaccion_id=transaccion_id)
    db.add(nueva)
    db.flush()
    auditoria.registrar(db, accion="equipo.transferir_propiedad", usuario=actor, entidad_tipo="equipo",
                        entidad_id=equipo.id, detalle={"nuevo_propietario_id": nuevo_id, "fecha": fecha.isoformat(),
                                                       "transaccion_id": transaccion_id})
    return nueva


def titular_de(db: Session, licencia_id: int) -> LicenciaTitular | None:
    return db.scalar(select(LicenciaTitular).where(LicenciaTitular.licencia_id == licencia_id,
                                                   LicenciaTitular.fecha_fin.is_(None)))


def alertar_propietario_distinto(db: Session, equipo: Equipo, licencia: Licencia, propietario_id: int,
                                 titular_id: int) -> None:
    alertas.crear_alerta(
        db, tipo="propietario_distinto", entidad_tipo="equipo", entidad_id=equipo.id,
        descripcion=(f"El taxímetro {equipo.id_reloj or equipo.id} está instalado en la licencia {licencia.numero}, "
                     "pero su propietario no es el titular de esa licencia. Confirme si corresponde "
                     "(venta pendiente de registrar, préstamo, etc.)."),
        datos={"licencia_id": licencia.id, "propietario_id": propietario_id, "titular_id": titular_id})


def asegurar_propietario_desde_titular(db: Session, equipo: Equipo, licencia: Licencia,
                                       actor: Usuario | None = None) -> None:
    """Al instalar un equipo: si no tiene dueño, lo es el titular de la licencia; si tiene otro, se avisa."""
    titular = titular_de(db, licencia.id)
    if titular is None:
        return
    actual = vigente(db, equipo.id)
    if actual is None:
        db.add(PropiedadEquipo(equipo_id=equipo.id, entidad_id=titular.entidad_id, motivo=MOTIVO_TITULAR,
                               fecha_inicio=date.today()))
        db.flush()
    elif actual.entidad_id != titular.entidad_id:
        alertar_propietario_distinto(db, equipo, licencia, actual.entidad_id, titular.entidad_id)
