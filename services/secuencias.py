"""Numeración correlativa transaccional.

La primera sentencia es siempre una escritura, de modo que SQLite toma el bloqueo de
escritura de inmediato: dos usuarios simultáneos se ordenan y nunca reciben el mismo número.
El número se consume al confirmar la transacción del llamador (sin huecos si se revierte).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

CLAVE_ORDEN = "orden_trabajo"


def siguiente_numero(db: Session, clave: str, anio: int) -> int:
    db.execute(text("INSERT OR IGNORE INTO secuencias (clave, anio, ultimo) VALUES (:c, :a, 0)"),
               {"c": clave, "a": anio})
    db.execute(text("UPDATE secuencias SET ultimo = ultimo + 1 WHERE clave = :c AND anio = :a"),
               {"c": clave, "a": anio})
    return db.execute(text("SELECT ultimo FROM secuencias WHERE clave = :c AND anio = :a"),
                      {"c": clave, "a": anio}).scalar_one()


def siguiente_numero_orden(db: Session, fecha: date | None = None) -> str:
    """'OT-2026-0001'. Reinicia en 0001 cada año."""
    anio = (fecha or date.today()).year
    return f"OT-{anio}-{siguiente_numero(db, CLAVE_ORDEN, anio):04d}"


CLAVE_PRESUPUESTO = "presupuesto"


def siguiente_numero_presupuesto(db: Session, fecha: date | None = None) -> str:
    """'PR-2026-0001'. Reinicia en 0001 cada año."""
    anio = (fecha or date.today()).year
    return f"PR-{anio}-{siguiente_numero(db, CLAVE_PRESUPUESTO, anio):04d}"
