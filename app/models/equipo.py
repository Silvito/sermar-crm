from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base
from app.models.constantes import EstadoEquipo, Origen, UbicacionEquipo, en_lista
from app.models.licencia import FECHAS_COHERENTES


class Equipo(Base, Auditable):
    """Ficha de un taxímetro.

    Tres conceptos separados (no mezclar):
      - PROPIEDAD  -> PropiedadEquipo
      - INSTALACIÓN en licencia/vehículo -> Asignacion
      - UBICACIÓN FÍSICA -> columna ubicacion
    id_reloj NO es único (hay repetidos en los datos): se detectan y se revisan a mano.
    """
    __tablename__ = "equipos"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoEquipo.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("ubicacion", UbicacionEquipo.TODOS), name="ubicacion_valida"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    marca: Mapped[str | None] = mapped_column(String(60))      # FUL-MAR, DIGITAC, otras
    modelo: Mapped[str | None] = mapped_column(String(60))
    id_reloj: Mapped[str | None] = mapped_column(String(30))   # número de chapa identificatoria
    id_reloj_normalizado: Mapped[str | None] = mapped_column(String(30), index=True)  # NO único
    nro_serie: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(12), default=EstadoEquipo.DESCONOCIDO)
    ubicacion: Mapped[str] = mapped_column(String(12), default=UbicacionEquipo.DESCONOCIDA)
    fecha_adquisicion: Mapped[date | None] = mapped_column(Date)
    observaciones: Mapped[str | None] = mapped_column(Text)
    requiere_revision: Mapped[bool] = mapped_column(Boolean, default=False)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    propiedades: Mapped[list[PropiedadEquipo]] = relationship(back_populates="equipo")
    precintos: Mapped[list[Precinto]] = relationship(back_populates="equipo")


class PropiedadEquipo(Base, Auditable):
    """Historial de propietarios de un equipo. Vigente = fecha_fin NULL."""
    __tablename__ = "propiedad_equipo"
    __table_args__ = (
        CheckConstraint(FECHAS_COHERENTES, name="fechas_coherentes"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
        Index("uq_propiedad_equipo_vigente", "equipo_id", unique=True,
              sqlite_where=text("fecha_fin IS NULL")),
        Index("ix_propiedad_equipo_entidad_id", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"))
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"))
    fecha_inicio: Mapped[date | None] = mapped_column(Date)
    fecha_fin: Mapped[date | None] = mapped_column(Date)
    motivo: Mapped[str | None] = mapped_column(String(255))
    # Se enlazará con transacciones_equipo (clave foránea en la Etapa 4).
    transaccion_id: Mapped[int | None] = mapped_column(Integer)
    observaciones: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    equipo: Mapped[Equipo] = relationship(back_populates="propiedades")
    entidad: Mapped["Entidad"] = relationship()  # noqa: F821


class Precinto(Base, Auditable):
    """Historial de precintos. Nunca se sobrescribe: se registra el retiro y se agrega otro."""
    __tablename__ = "precintos"
    __table_args__ = (
        CheckConstraint("fecha_retiro IS NULL OR fecha_colocacion IS NULL OR fecha_retiro >= fecha_colocacion",
                        name="fechas_coherentes"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
        # Un taxímetro lleva UN solo precinto a la vez. Cada cambio de tarifa o instalación
        # nueva retira el anterior (fecha_retiro) y registra uno nuevo.
        Index("uq_precintos_vigente", "equipo_id", unique=True, sqlite_where=text("fecha_retiro IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"), index=True)
    numero: Mapped[str] = mapped_column(String(30))
    numero_normalizado: Mapped[str | None] = mapped_column(String(30), index=True)
    fecha_colocacion: Mapped[date | None] = mapped_column(Date)  # NULL = desconocida
    fecha_retiro: Mapped[date | None] = mapped_column(Date)
    motivo: Mapped[str | None] = mapped_column(String(255))
    tecnico_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    orden_id: Mapped[int | None] = mapped_column(Integer)  # FK a ordenes_trabajo en la Etapa 5
    observaciones: Mapped[str | None] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    equipo: Mapped[Equipo] = relationship(back_populates="precintos")
