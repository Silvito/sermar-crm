"""Arranque del sistema: carpetas, migraciones (con backup previo) y datos base."""
from __future__ import annotations

import logging
import shutil
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_rutas
from app.core.db import session_scope
from app.core.migraciones import hay_pendientes, revision_actual, upgrade_to_head
from app.models import Entidad
from app.models.constantes import TipoEntidad

log = logging.getLogger("sermar")


def sembrar_datos_base(db: Session) -> None:
    """Crea la entidad SERMAR (organización propia). NO la asocia a ninguna licencia."""
    if db.scalar(select(Entidad).where(Entidad.es_propia.is_(True))) is None:
        db.add(Entidad(tipo=TipoEntidad.ORGANIZACION, nombre="SERMAR", es_propia=True,
                       observaciones="Entidad propia del taller (compras, ventas, equipos y servicios)."))


def limpiar_tmp(dias: int = 2) -> None:
    limite = time.time() - dias * 86400
    for item in get_rutas().tmp.glob("*"):
        try:
            if item.stat().st_mtime < limite:
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        except OSError:
            pass


def inicializar_sistema() -> None:
    from app.services.backup import create_backup  # import tardío: evita ciclos

    rutas = get_rutas()
    rutas.asegurar()
    limpiar_tmp()
    if rutas.db_file.exists() and revision_actual() is not None and hay_pendientes():
        log.info("Hay migraciones pendientes: backup de seguridad previo")
        create_backup("premigracion")
    upgrade_to_head()
    with session_scope() as db:
        sembrar_datos_base(db)
