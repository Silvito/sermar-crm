from __future__ import annotations

from sqlalchemy import CheckConstraint, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Auditable, Base
from app.models.constantes import EstadoVehiculo, Origen, en_lista


class Vehiculo(Base, Auditable):
    __tablename__ = "vehiculos"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoVehiculo.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("origen", Origen.TODOS), name="origen_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patente: Mapped[str | None] = mapped_column(String(15))
    # Clave de búsqueda/duplicados (se calcula sola). Única cuando existe.
    patente_normalizada: Mapped[str | None] = mapped_column(String(15), unique=True)
    marca: Mapped[str | None] = mapped_column(String(60))
    modelo: Mapped[str | None] = mapped_column(String(60))
    anio: Mapped[int | None] = mapped_column(Integer)
    observaciones: Mapped[str | None] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(10), default=EstadoVehiculo.ACTIVO)
    origen: Mapped[str] = mapped_column(String(10), default=Origen.MANUAL)
