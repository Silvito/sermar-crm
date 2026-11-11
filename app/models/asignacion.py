from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base, ahora
from app.models.constantes import Origen, en_lista
from app.models.licencia import FECHAS_COHERENTES


class Asignacion(Base, Auditable):
    """Una licencia usa un vehículo y/o un taxímetro durante un período. Vigente = fecha_fin NULL.

    Una licencia puede tener varias asignaciones vigentes a la vez («unidades»: un vehículo y/o un taxímetro).
    Garantías en la base:
      - un equipo está en a lo sumo UNA asignación vigente.
    El vehículo en dos licencias a la vez es excepcional: lo valida el servicio y exige una
    AsignacionExcepcion autorizada por un administrador. El mismo vehículo no puede repetirse dentro de una licencia.
    """
    __tablename__ = "asignaciones"
    __table_args__ = (
        CheckConstraint(FECHAS_COHERENTES, name="fechas_coherentes"),
        CheckConstraint("vehiculo_id IS NOT NULL OR equipo_id IS NOT NULL", name="con_vehiculo_o_equipo"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
        # Una licencia puede tener VARIAS unidades (vehículo y/o taxímetro) vigentes a la vez.
        Index("ix_asignaciones_licencia_vigente", "licencia_id", sqlite_where=text("fecha_fin IS NULL")),
        Index("uq_asignaciones_equipo_vigente", "equipo_id", unique=True,
              sqlite_where=text("fecha_fin IS NULL AND equipo_id IS NOT NULL")),
        Index("ix_asignaciones_vehiculo_vigente", "vehiculo_id",
              sqlite_where=text("fecha_fin IS NULL AND vehiculo_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    licencia_id: Mapped[int] = mapped_column(ForeignKey("licencias.id"))
    vehiculo_id: Mapped[int | None] = mapped_column(ForeignKey("vehiculos.id"))
    equipo_id: Mapped[int | None] = mapped_column(ForeignKey("equipos.id"))
    fecha_inicio: Mapped[date | None] = mapped_column(Date)
    fecha_fin: Mapped[date | None] = mapped_column(Date)
    tecnico_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"), index=True)      # orden que la creó
    orden_fin_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"))               # orden que la cerró
    observaciones: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    licencia: Mapped["Licencia"] = relationship()  # noqa: F821
    vehiculo: Mapped["Vehiculo | None"] = relationship()  # noqa: F821
    equipo: Mapped["Equipo | None"] = relationship()  # noqa: F821


class AsignacionExcepcion(Base):
    """Autorización expresa para que un vehículo tenga dos asignaciones vigentes a la vez."""
    __tablename__ = "asignacion_excepciones"
    __table_args__ = (
        CheckConstraint("asignacion_id <> asignacion_conflicto_id", name="asignaciones_distintas"),
        CheckConstraint("length(trim(motivo)) > 0", name="motivo_obligatorio"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    asignacion_id: Mapped[int] = mapped_column(ForeignKey("asignaciones.id"), index=True)
    asignacion_conflicto_id: Mapped[int] = mapped_column(ForeignKey("asignaciones.id"))
    motivo: Mapped[str] = mapped_column(Text)
    autorizado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    autorizado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
