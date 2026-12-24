"""Tarifadas y certificados técnicos (módulo RETIRADO en la 0.8.0).

Solo quedan los modelos: las tablas y sus filas se conservan, sin pantallas ni servicios que las usen.

- CampanaTarifa: una actualización de tarifas («Tarifada diciembre 2026»).
- CampanaItem: un taxímetro en servicio incluido en la campaña (licencia + vehículo + reloj). Se reutilizan los
  datos existentes (no se copian clientes ni vehículos): el renglón solo apunta a ellos.
- Certificado: cada versión emitida. Guarda una COPIA de los datos usados y el PDF tal como se emitió.
  Nunca se regenera ni se sobrescribe: una corrección crea otra versión (triggers de la base, migración 0005).
- TarifadaEvento: historial de acciones y cambios de estado (fecha y usuario). No se modifica ni se borra.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (JSON, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text,
                        UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base, ahora
from app.models.constantes import EstadoCertificado, EstadoItemTarifada, EventoTarifada, en_lista


class CampanaTarifa(Base, Auditable):
    __tablename__ = "campanas_tarifa"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    nombre_normalizado: Mapped[str] = mapped_column(String(120), unique=True)
    fecha_inicio: Mapped[date] = mapped_column(Date)
    observaciones: Mapped[str | None] = mapped_column(Text)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))


class CampanaItem(Base, Auditable):
    __tablename__ = "campana_items"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoItemTarifada.TODOS), name="estado_valido"),
        # Un taxímetro figura una sola vez en cada campaña.
        UniqueConstraint("campana_id", "equipo_id", name="uq_campana_items_campana_equipo"),
        Index("ix_campana_items_entidad_id", "entidad_id"),
        # Una orden de trabajo respalda una sola tarifada (la orden es la fuente del precinto).
        Index("uq_campana_items_orden_id", "orden_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campana_id: Mapped[int] = mapped_column(ForeignKey("campanas_tarifa.id"), index=True)
    licencia_id: Mapped[int] = mapped_column(ForeignKey("licencias.id"))
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"))
    asignacion_id: Mapped[int | None] = mapped_column(ForeignKey("asignaciones.id"))  # unidad al incorporarlo
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"))  # titular (se actualiza al emitir)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoItemTarifada.PENDIENTE)
    tarifada_fecha: Mapped[date | None] = mapped_column(Date)
    tarifada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    # Orden de trabajo de cambio de tarifa que respalda la tarifada. Sin ON DELETE: la base impide borrar una orden
    # vinculada (además, el servicio de órdenes bloquea eliminarla y cancelarla).
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"))
    precinto_id: Mapped[int | None] = mapped_column(ForeignKey("precintos.id"))  # precinto registrado por esa orden
    motivo_exclusion: Mapped[str | None] = mapped_column(Text)
    ultima_accion_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)

    campana: Mapped[CampanaTarifa] = relationship()
    orden: Mapped["OrdenTrabajo | None"] = relationship()  # noqa: F821
    licencia: Mapped["Licencia"] = relationship()  # noqa: F821
    equipo: Mapped["Equipo"] = relationship()  # noqa: F821
    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
    precinto: Mapped["Precinto | None"] = relationship()  # noqa: F821


class Certificado(Base, Auditable):
    """Una versión de un certificado. Vigente = reemplazado_en NULL. Número correlativo por año: 2026-0001."""
    __tablename__ = "certificados"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoCertificado.TODOS), name="estado_valido"),
        CheckConstraint("version >= 1", name="version_valida"),
        UniqueConstraint("numero", "version", name="uq_certificados_numero_version"),
        # Una sola versión vigente por número y un solo certificado vigente por renglón de campaña.
        Index("uq_certificados_numero_vigente", "numero", unique=True, sqlite_where=text("reemplazado_en IS NULL")),
        Index("uq_certificados_item_vigente", "item_id", unique=True, sqlite_where=text("reemplazado_en IS NULL")),
        Index("ix_certificados_entidad_id", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer, default=1)
    item_id: Mapped[int] = mapped_column(ForeignKey("campana_items.id"), index=True)
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"))   # titular al emitir (no cambia entre versiones)
    licencia_id: Mapped[int] = mapped_column(ForeignKey("licencias.id"))
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"))
    fecha_emision: Mapped[date] = mapped_column(Date)
    datos: Mapped[dict] = mapped_column(JSON)            # copia de los datos impresos (no se recalcula)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)      # el documento tal como se emitió
    sha256: Mapped[str] = mapped_column(String(64))
    estado: Mapped[str] = mapped_column(String(12), default=EstadoCertificado.GENERADO)
    emitido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    enviado_en: Mapped[datetime | None] = mapped_column(DateTime)
    presentado_en: Mapped[datetime | None] = mapped_column(DateTime)
    firmado_en: Mapped[datetime | None] = mapped_column(DateTime)
    entregado_en: Mapped[datetime | None] = mapped_column(DateTime)
    reemplaza_id: Mapped[int | None] = mapped_column(ForeignKey("certificados.id"))   # versión anterior
    motivo_correccion: Mapped[str | None] = mapped_column(Text)
    reemplazado_en: Mapped[datetime | None] = mapped_column(DateTime)

    item: Mapped[CampanaItem] = relationship()
    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
    reemplaza: Mapped["Certificado | None"] = relationship(remote_side=[id])

    @property
    def identificador(self) -> str:
        return self.numero if self.version == 1 else f"{self.numero} v{self.version}"

    @property
    def vigente(self) -> bool:
        return self.reemplazado_en is None


class TarifadaEvento(Base):
    __tablename__ = "tarifada_eventos"
    __table_args__ = (CheckConstraint(en_lista("tipo", EventoTarifada.TODOS), name="tipo_valido"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("campana_items.id"), index=True)
    certificado_id: Mapped[int | None] = mapped_column(ForeignKey("certificados.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(25))
    estado_anterior: Mapped[str | None] = mapped_column(String(12))
    estado_nuevo: Mapped[str | None] = mapped_column(String(12))
    detalle: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nombre: Mapped[str] = mapped_column(String(50), default="sistema")
