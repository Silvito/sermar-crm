from __future__ import annotations

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base
from app.models.constantes import EstadoLicencia, Origen, en_lista

FECHAS_COHERENTES = "fecha_fin IS NULL OR fecha_inicio IS NULL OR fecha_fin >= fecha_inicio"


class Licencia(Base, Auditable):
    __tablename__ = "licencias"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoLicencia.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(20), unique=True)
    fecha_alta: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoLicencia.ACTIVA)
    observaciones: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    titulares: Mapped[list[LicenciaTitular]] = relationship(back_populates="licencia")


class LicenciaTitular(Base, Auditable):
    """Historial de titulares. Vigente = fecha_fin NULL. fecha NULL = desconocida (no se inventa)."""
    __tablename__ = "licencia_titulares"
    __table_args__ = (
        CheckConstraint(FECHAS_COHERENTES, name="fechas_coherentes"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
        # Una licencia tiene como máximo UN titular vigente.
        Index("uq_licencia_titulares_vigente", "licencia_id", unique=True,
              sqlite_where=text("fecha_fin IS NULL")),
        Index("ix_licencia_titulares_entidad_id", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    licencia_id: Mapped[int] = mapped_column(ForeignKey("licencias.id"))
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"))
    fecha_inicio: Mapped[date | None] = mapped_column(Date)
    fecha_fin: Mapped[date | None] = mapped_column(Date)
    motivo: Mapped[str | None] = mapped_column(String(255))
    observaciones: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    licencia: Mapped[Licencia] = relationship(back_populates="titulares")
    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
