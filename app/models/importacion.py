from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ahora
from app.models.constantes import en_lista


class EstadoLote:
    CARGADO = "cargado"
    ANALIZADO = "analizado"
    IMPORTADO = "importado"
    TODOS = (CARGADO, ANALIZADO, IMPORTADO)


class EstadoFila:
    OK = "ok"                    # lista para importar
    ADVERTENCIA = "advertencia"  # se importa, pero con alertas de revisión
    RETENIDA = "retenida"        # duplicado/conflicto: NO se importa automáticamente
    EXISTENTE = "existente"      # la licencia ya está en el sistema: se omite
    VACIA = "vacia"
    IMPORTADA = "importada"
    TODOS = (OK, ADVERTENCIA, RETENIDA, EXISTENTE, VACIA, IMPORTADA)


class ImportLote(Base):
    __tablename__ = "import_lotes"
    __table_args__ = (CheckConstraint(en_lista("estado", EstadoLote.TODOS), name="estado_valido"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    archivo_nombre: Mapped[str] = mapped_column(String(255))
    archivo_ruta: Mapped[str] = mapped_column(String(500))   # copia de trabajo, relativa a data/
    archivo_sha256: Mapped[str] = mapped_column(String(64))
    hoja: Mapped[str | None] = mapped_column(String(120))
    mapeo: Mapped[dict | None] = mapped_column(JSON)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoLote.CARGADO)
    resumen: Mapped[dict | None] = mapped_column(JSON)
    backup_previo: Mapped[str | None] = mapped_column(String(255))
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    importado_en: Mapped[datetime | None] = mapped_column(DateTime)


class ImportFila(Base):
    __tablename__ = "import_filas"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoFila.TODOS), name="estado_valido"),
        UniqueConstraint("lote_id", "numero_fila", name="uq_import_filas_lote_fila"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lote_id: Mapped[int] = mapped_column(ForeignKey("import_lotes.id", ondelete="CASCADE"), index=True)
    numero_fila: Mapped[int] = mapped_column(Integer)          # número de fila en la hoja original
    datos: Mapped[dict] = mapped_column(JSON)                  # valores ORIGINALES, sin tocar
    estado: Mapped[str] = mapped_column(String(12), default=EstadoFila.OK, index=True)
    mensajes: Mapped[list | None] = mapped_column(JSON)        # [{nivel, codigo, texto}]
    licencia_id: Mapped[int | None] = mapped_column(ForeignKey("licencias.id", ondelete="SET NULL"))
