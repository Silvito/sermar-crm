"""Utilidades compartidas por los servicios."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_texto


@dataclass
class Pagina:
    items: list
    total: int
    pagina: int
    por_pagina: int

    @property
    def paginas(self) -> int:
        return max(1, math.ceil(self.total / self.por_pagina))


def paginar(db: Session, stmt, pagina: int = 1, por_pagina: int = 25) -> Pagina:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    pagina = max(1, min(pagina, max(1, math.ceil(total / por_pagina))))
    filas = db.execute(stmt.limit(por_pagina).offset((pagina - 1) * por_pagina)).all()
    return Pagina([tuple(f) if len(f) > 1 else f[0] for f in filas], total, pagina, por_pagina)


def _escapar_like(texto: str) -> str:
    return texto.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contiene(columna, texto: str):
    """columna LIKE %texto% (texto ya normalizado)."""
    return columna.like(f"%{_escapar_like(texto)}%", escape="\\")


def filtro_palabras(columna, q: str | None):
    """Todas las palabras de q deben aparecer en la columna (normalizada)."""
    palabras = normalizar_texto(q).split()
    return and_(*[contiene(columna, p) for p in palabras]) if palabras else None


def limpiar(valor) -> str | None:
    if valor is None:
        return None
    valor = " ".join(str(valor).split())
    return valor or None


def texto_libre(valor) -> str | None:
    """Para observaciones: conserva saltos de línea."""
    if valor is None:
        return None
    valor = str(valor).strip()
    return valor or None


def fecha_o_none(valor) -> date | None:
    if valor in (None, ""):
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor).strip())
    except ValueError as exc:
        raise ErrorValidacion("Fecha inválida (use el formato AAAA-MM-DD)") from exc


def aplicar_cambios(obj, nuevos: dict) -> dict:
    """Asigna los valores y devuelve {campo: [antes, despues]} solo de los que cambiaron."""
    diff = {}
    for campo, valor in nuevos.items():
        antes = getattr(obj, campo)
        if antes != valor:
            diff[campo] = [str(antes) if antes is not None else None, str(valor) if valor is not None else None]
            setattr(obj, campo, valor)
    return diff
