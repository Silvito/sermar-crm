from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Entidad, Equipo, Licencia, LicenciaTitular, PropiedadEquipo, Vehiculo
from app.services.alertas import contar_abiertas


def indicadores(db: Session) -> dict:
    def contar(modelo, *condiciones) -> int:
        return db.scalar(select(func.count()).select_from(modelo).where(*condiciones)) or 0

    return {
        "clientes": contar(Entidad, Entidad.es_propia.is_(False)),
        "licencias": contar(Licencia),
        "vehiculos": contar(Vehiculo),
        "equipos": contar(Equipo),
        "alertas": contar_abiertas(db),
        "equipos_a_revisar": contar(Equipo, Equipo.requiere_revision.is_(True)),
        "licencias_sin_titular": db.scalar(
            select(func.count()).select_from(Licencia).where(
                ~select(LicenciaTitular.id).where(LicenciaTitular.licencia_id == Licencia.id,
                                                  LicenciaTitular.fecha_fin.is_(None)).exists())) or 0,
        "equipos_sin_propietario": db.scalar(
            select(func.count()).select_from(Equipo).where(
                ~select(PropiedadEquipo.id).where(PropiedadEquipo.equipo_id == Equipo.id,
                                                  PropiedadEquipo.fecha_fin.is_(None)).exists())) or 0,
    }
