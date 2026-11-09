from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ahora
from app.models.constantes import CategoriaAdjunto, EstadoAlerta, en_lista


class Secuencia(Base):
    """Contadores transaccionales (p. ej. órdenes OT-AAAA-0001, reinicia cada año)."""
    __tablename__ = "secuencias"
    __table_args__ = (UniqueConstraint("clave", "anio", name="uq_secuencias_clave_anio"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    clave: Mapped[str] = mapped_column(String(30))
    anio: Mapped[int] = mapped_column(Integer)
    ultimo: Mapped[int] = mapped_column(Integer, default=0)


class Adjunto(Base):
    """Foto o documento guardado en data/uploads, asociado a cualquier entidad del sistema."""
    __tablename__ = "adjuntos"
    __table_args__ = (
        CheckConstraint(en_lista("categoria", CategoriaAdjunto.TODOS), name="categoria_valida"),
        Index("ix_adjuntos_entidad", "entidad_tipo", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entidad_tipo: Mapped[str] = mapped_column(String(40))
    entidad_id: Mapped[int] = mapped_column(Integer)
    categoria: Mapped[str] = mapped_column(String(15), default=CategoriaAdjunto.OTRO)
    nombre_original: Mapped[str] = mapped_column(String(255))
    ruta_relativa: Mapped[str] = mapped_column(String(500))  # relativa a data/uploads
    mime_type: Mapped[str | None] = mapped_column(String(100))
    tamano_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    descripcion: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))


class AlertaRevision(Base):
    """Registros dudosos que una persona debe revisar (ID_RELOJ repetido, duplicados, etc.)."""
    __tablename__ = "alertas_revision"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoAlerta.TODOS), name="estado_valido"),
        Index("ix_alertas_revision_entidad", "entidad_tipo", "entidad_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(40), index=True)
    entidad_tipo: Mapped[str] = mapped_column(String(40))
    entidad_id: Mapped[int | None] = mapped_column(Integer)
    descripcion: Mapped[str] = mapped_column(Text)
    datos: Mapped[dict | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoAlerta.ABIERTA, index=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    resuelto_en: Mapped[datetime | None] = mapped_column(DateTime)
    resuelto_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    nota_resolucion: Mapped[str | None] = mapped_column(Text)
