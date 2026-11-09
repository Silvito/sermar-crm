"""Calcula automáticamente las claves normalizadas de búsqueda y duplicados."""
from sqlalchemy import event

from app.core.texto import normalizar_codigo, normalizar_texto
from app.models.entidad import Entidad
from app.models.equipo import Equipo, Precinto
from app.models.vehiculo import Vehiculo


def _entidad(_mapper, _conn, e: Entidad) -> None:
    e.nombre_normalizado = normalizar_texto(f"{e.apellido or ''} {e.nombre or ''}")


def _vehiculo(_mapper, _conn, v: Vehiculo) -> None:
    v.patente_normalizada = normalizar_codigo(v.patente)


def _equipo(_mapper, _conn, q: Equipo) -> None:
    q.id_reloj_normalizado = normalizar_codigo(q.id_reloj)


def _precinto(_mapper, _conn, p: Precinto) -> None:
    p.numero_normalizado = normalizar_codigo(p.numero)


for _modelo, _fn in ((Entidad, _entidad), (Vehiculo, _vehiculo), (Equipo, _equipo), (Precinto, _precinto)):
    event.listen(_modelo, "before_insert", _fn)
    event.listen(_modelo, "before_update", _fn)
