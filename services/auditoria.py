from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import RegistroActividad, Usuario


def registrar(db: Session, *, accion: str, usuario: Usuario | None = None,
              usuario_nombre: str | None = None, entidad_tipo: str | None = None,
              entidad_id: int | None = None, detalle: dict | None = None,
              ip: str | None = None) -> None:
    """Agrega un renglón al registro de actividad. No hace commit: va en la misma transacción."""
    db.add(RegistroActividad(
        usuario_id=usuario.id if usuario else None,
        usuario_nombre=usuario.username if usuario else (usuario_nombre or "sistema"),
        accion=accion, entidad_tipo=entidad_tipo, entidad_id=entidad_id,
        detalle=detalle, ip=ip,
    ))
