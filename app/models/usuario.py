from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, ahora
from app.models.constantes import Rol, en_lista


class Usuario(Base):
    __tablename__ = "usuarios"
    __table_args__ = (CheckConstraint(en_lista("rol", Rol.TODOS), name="rol_valido"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    nombre_completo: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    rol: Mapped[str] = mapped_column(String(20), default=Rol.OPERADOR)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    intentos_fallidos: Mapped[int] = mapped_column(Integer, default=0)
    bloqueado_hasta: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_acceso: Mapped[datetime | None] = mapped_column(DateTime)
    sesion_version: Mapped[int] = mapped_column(Integer, default=0)  # invalida sesiones abiertas
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)

    @property
    def es_admin(self) -> bool:
        return self.rol == Rol.ADMIN


class RegistroActividad(Base):
    __tablename__ = "registro_actividad"

    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora, index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nombre: Mapped[str] = mapped_column(String(50), default="sistema")
    accion: Mapped[str] = mapped_column(String(60), index=True)
    entidad_tipo: Mapped[str | None] = mapped_column(String(40))
    entidad_id: Mapped[int | None] = mapped_column(Integer)
    detalle: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(45))
