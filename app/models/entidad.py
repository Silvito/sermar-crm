from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Auditable, Base
from app.models.constantes import EstadoEntidad, Origen, TipoEntidad, en_lista


class Entidad(Base, Auditable):
    """Parte comercial: persona u organización.

    Un 'titular' es una Entidad que figura como titular de una licencia (LicenciaTitular).
    SERMAR es una Entidad (es_propia=True): puede comprar, vender, ser propietaria de
    equipos y prestar servicios, pero NO es titular de licencias salvo carga explícita.
    """
    __tablename__ = "entidades"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoEntidad.TODOS), name="tipo_valido"),
        CheckConstraint(en_lista("estado", EstadoEntidad.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
        Index("uq_entidades_es_propia", "es_propia", unique=True, sqlite_where=text("es_propia = 1")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(15), default=TipoEntidad.PERSONA)
    nombre: Mapped[str] = mapped_column(String(120))  # organización: razón social
    apellido: Mapped[str | None] = mapped_column(String(120))
    nombre_normalizado: Mapped[str] = mapped_column(String(260), index=True, default="")
    telefono: Mapped[str | None] = mapped_column(String(60))
    whatsapp: Mapped[str | None] = mapped_column(String(60))
    direccion: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(120))
    observaciones: Mapped[str | None] = mapped_column(Text)
    fecha_alta: Mapped[date] = mapped_column(Date, default=date.today)
    estado: Mapped[str] = mapped_column(String(10), default=EstadoEntidad.ACTIVO)
    es_propia: Mapped[bool] = mapped_column(Boolean, default=False)  # True solo para SERMAR
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)

    @property
    def nombre_completo(self) -> str:
        return f"{self.nombre} {self.apellido}".strip() if self.apellido else self.nombre
