"""Búsqueda global: nombre, licencia, patente, ID_RELOJ o último precinto."""
from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import Entidad, Equipo, Licencia, Precinto, Vehiculo
from app.services.comun import contiene, filtro_palabras
from app.services.precintos import id_ultimo


def buscar(db: Session, q: str, limite: int = 8) -> dict:
    q = (q or "").strip()
    vacio = {"entidades": [], "licencias": [], "vehiculos": [], "equipos": [], "total": 0, "q": q}
    if len(q) < 2:
        return vacio
    codigo = normalizar_codigo(q)

    entidades = []
    if (f := filtro_palabras(Entidad.nombre_normalizado, q)) is not None:
        entidades = list(db.scalars(select(Entidad).where(f).order_by(Entidad.nombre_normalizado).limit(limite)))

    licencias = list(db.scalars(select(Licencia).where(contiene(Licencia.numero, q)).order_by(Licencia.numero)
                                .limit(limite)))

    vehiculos = []
    if codigo:
        vehiculos = list(db.scalars(select(Vehiculo).where(contiene(Vehiculo.patente_normalizada, codigo))
                                    .order_by(Vehiculo.patente_normalizada).limit(limite)))

    equipos: list[tuple[Equipo, str | None]] = []   # (equipo, por qué coincidió)
    if codigo:
        por_reloj = db.scalars(select(Equipo).where(contiene(Equipo.id_reloj_normalizado, codigo))
                               .order_by(Equipo.id_reloj_normalizado).limit(limite))
        equipos += [(e, None) for e in por_reloj]
        ids = {e.id for e, _ in equipos}
        por_precinto = db.execute(select(Equipo, Precinto.numero)
                                  .join(Precinto, Precinto.id == id_ultimo(Equipo.id))
                                  .where(contiene(Precinto.numero_normalizado, codigo)).limit(limite))
        equipos += [(e, f"precinto {n}") for e, n in por_precinto if e.id not in ids]
    total = len(entidades) + len(licencias) + len(vehiculos) + len(equipos)
    return {"entidades": entidades, "licencias": licencias, "vehiculos": vehiculos, "equipos": equipos,
            "total": total, "q": q}
