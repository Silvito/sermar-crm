"""Conexión a SQLite: WAL, claves foráneas activas y sincronización completa (cortes de luz)."""
from __future__ import annotations

import threading
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_rutas

_lock = threading.Lock()
_engine: Engine | None = None
_factory: sessionmaker | None = None


def _pragmas(dbapi_conexion, _registro) -> None:
    cursor = dbapi_conexion.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=FULL")
    cursor.execute("PRAGMA busy_timeout=10000")
    cursor.close()


def get_engine() -> Engine:
    global _engine, _factory
    with _lock:
        if _engine is None:
            rutas = get_rutas()
            rutas.asegurar()
            url = URL.create("sqlite", database=str(rutas.db_file))
            _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 10})
            event.listen(_engine, "connect", _pragmas)
            _factory = sessionmaker(bind=_engine, expire_on_commit=False)
        return _engine


def get_sessionmaker() -> sessionmaker:
    get_engine()
    assert _factory is not None
    return _factory


def reset_engine() -> None:
    """Cierra todas las conexiones. Necesario antes de reemplazar el archivo de base (restauración)."""
    global _engine, _factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _factory = None


def get_db():
    """Dependencia de FastAPI: una sesión por request."""
    sesion = get_sessionmaker()()
    try:
        yield sesion
    finally:
        sesion.close()


@contextmanager
def session_scope():
    """Sesión transaccional para scripts y tareas: confirma al salir o revierte ante error."""
    sesion = get_sessionmaker()()
    try:
        yield sesion
        sesion.commit()
    except Exception:
        sesion.rollback()
        raise
    finally:
        sesion.close()
