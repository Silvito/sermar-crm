"""Certificados de precintado (CP-AAAA-0001). Módulo RETIRADO en la 0.8.0.

Solo queda el modelo: la tabla y sus filas se conservan, sin pantallas ni servicios que las usen. Lo que sigue describe
cómo funcionaba.

Un certificado se emite solamente con un precinto nuevo:
  - rotura_precinto: se coloca en el momento un precinto nuevo (el anterior se retira y queda en el historial);
  - nueva_instalacion: se certifica el precinto que ya colocó la instalación de la unidad actual (no se pide otro).

Guarda una COPIA de los datos impresos y el PDF tal como se emitió. No se modifica ni se borra (triggers de la
migración 0007). Solo un administrador lo anula, con motivo; un certificado de reemplazo es otro certificado que
apunta al anulado (reemplaza_id). Sin vínculo con órdenes de trabajo en esta etapa.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Index, LargeBinary, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base
from app.models.constantes import en_lista


class MotivoPrecintado:
    ROTURA = "rotura_precinto"
    INSTALACION = "nueva_instalacion"
    TODOS = (ROTURA, INSTALACION)
    NOMBRES = {ROTURA: "Rotura de precinto", INSTALACION: "Nueva instalación"}
    OBSERVACIONES = {ROTURA: "ROTURA DE PRECINTO", INSTALACION: "NUEVA INSTALACIÓN"}   # precargadas, editables


class CertificadoPrecinto(Base, Auditable):
    __tablename__ = "certificados_precinto"
    __table_args__ = (
        CheckConstraint(en_lista("motivo", MotivoPrecintado.TODOS), name="motivo_valido"),
        CheckConstraint("anulado_en IS NULL OR length(trim(coalesce(motivo_anulacion, ''))) > 0",
                        name="anulacion_con_motivo"),
        # Un precinto tiene a lo sumo un certificado activo (no anulado).
        Index("uq_certificados_precinto_activo", "precinto_id", unique=True, sqlite_where=text("anulado_en IS NULL")),
        # Un certificado anulado se reemplaza una sola vez.
        Index("uq_certificados_precinto_reemplaza", "reemplaza_id", unique=True),
        Index("ix_certificados_precinto_equipo_id", "equipo_id"),
        Index("ix_certificados_precinto_entidad_id", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(20), unique=True)
    motivo: Mapped[str] = mapped_column(String(20))
    fecha_emision: Mapped[date] = mapped_column(Date)
    licencia_id: Mapped[int] = mapped_column(ForeignKey("licencias.id"))
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"))
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"))          # titular al emitir
    precinto_id: Mapped[int] = mapped_column(ForeignKey("precintos.id"))        # precinto que se certifica
    precinto_anterior_id: Mapped[int | None] = mapped_column(ForeignKey("precintos.id"))   # NULL = no había
    reemplaza_id: Mapped[int | None] = mapped_column(ForeignKey("certificados_precinto.id"))
    datos: Mapped[dict] = mapped_column(JSON)            # copia de los datos impresos (no se recalcula)
    pdf: Mapped[bytes] = mapped_column(LargeBinary)      # el documento tal como se emitió
    sha256: Mapped[str] = mapped_column(String(64))
    emitido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    anulado_en: Mapped[datetime | None] = mapped_column(DateTime)
    anulado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
    # Precinto con el número correcto registrado al anular por «número mal cargado».
    precinto_correccion_id: Mapped[int | None] = mapped_column(ForeignKey("precintos.id"))

    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
    precinto: Mapped["Precinto"] = relationship(foreign_keys=[precinto_id])  # noqa: F821
    reemplaza: Mapped["CertificadoPrecinto | None"] = relationship(remote_side=[id])

    @property
    def anulado(self) -> bool:
        return self.anulado_en is not None

    @property
    def nombre_motivo(self) -> str:
        return MotivoPrecintado.NOMBRES.get(self.motivo, self.motivo)
