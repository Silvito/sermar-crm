from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from datetime import date

from app.models import (Entidad, Equipo, Licencia, LicenciaTitular, OrdenTrabajo, Pago, PropiedadEquipo, Presupuesto,
                        Vehiculo)
from app.models.constantes import EstadoOrden, EstadoPresupuesto
from app.services import inventario, pagos
from app.services.alertas import contar_abiertas


def indicadores(db: Session) -> dict:
    def contar(modelo, *condiciones) -> int:
        return db.scalar(select(func.count()).select_from(modelo).where(*condiciones)) or 0

    hoy = date.today()
    inicio_mes = hoy.replace(day=1)
    return {
        "ordenes_abiertas": contar(OrdenTrabajo, OrdenTrabajo.estado.not_in(EstadoOrden.CERRADOS)),
        "ordenes_en_reparacion": contar(
            OrdenTrabajo, OrdenTrabajo.estado.in_(EstadoOrden.del_grupo(EstadoOrden.EN_REPARACION))),
        "presupuestos_pendientes": contar(Presupuesto, Presupuesto.estado == EstadoPresupuesto.ENVIADO),
        "entregadas_mes": contar(OrdenTrabajo, OrdenTrabajo.estado == EstadoOrden.ENTREGADO, OrdenTrabajo.fecha_fin >= inicio_mes),
        "saldo_a_cobrar": sum(f["saldo"] for f in pagos.pendientes(db)),
        "ingresos_mes": db.scalar(select(func.coalesce(func.sum(Pago.monto_centavos), 0))
                                  .where(Pago.anulado.is_(False), Pago.fecha >= inicio_mes)) or 0,
        "bajo_stock": inventario.cuantos_bajo_minimo(db),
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
