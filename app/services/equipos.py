from __future__ import annotations

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo
from app.models import (Asignacion, Entidad, Equipo, Licencia, Precinto, PropiedadEquipo, Usuario)
from app.models.constantes import EstadoEquipo, UbicacionEquipo
from app.services import alertas, auditoria
from app.services.comun import Pagina, aplicar_cambios, contiene, fecha_o_none, limpiar, paginar, texto_libre

MARCAS_CONOCIDAS = ("FUL-MAR", "DIGITAC")
# Variantes escritas a mano que se reconocen con seguridad. Cualquier otra se deja como vino y se revisa.
ALIAS_MARCA = {"FULMAR": "FUL-MAR", "FUL-MAR": "FUL-MAR", "FUL MAR": "FUL-MAR", "DIGITAC": "DIGITAC"}


def reconocer_marca(texto: str | None) -> tuple[str | None, bool]:
    """-> (marca a guardar, reconocida?). Vacío = sin dato (no es error)."""
    marca = limpiar(texto)
    if not marca:
        return None, True
    canonica = ALIAS_MARCA.get(marca.upper())
    return (canonica, True) if canonica else (marca.upper(), False)


def _validar(datos: dict, actual: Equipo | None) -> dict:
    estado = datos.get("estado") or (actual.estado if actual else EstadoEquipo.DESCONOCIDO)
    ubicacion = datos.get("ubicacion") or (actual.ubicacion if actual else UbicacionEquipo.DESCONOCIDA)
    if estado not in EstadoEquipo.TODOS:
        raise ErrorValidacion("Estado inválido")
    if ubicacion not in UbicacionEquipo.TODOS:
        raise ErrorValidacion("Ubicación inválida")
    id_reloj = limpiar(datos.get("id_reloj"))
    marca = limpiar(datos.get("marca"))
    if not id_reloj and not limpiar(datos.get("nro_serie")):
        raise ErrorValidacion("Ingrese el ID_RELOJ o el número de serie")
    return {"marca": marca.upper() if marca else None, "modelo": limpiar(datos.get("modelo")),
            "id_reloj": id_reloj.upper() if id_reloj else None, "nro_serie": limpiar(datos.get("nro_serie")),
            "estado": estado, "ubicacion": ubicacion,
            "fecha_adquisicion": fecha_o_none(datos.get("fecha_adquisicion")),
            "observaciones": texto_libre(datos.get("observaciones"))}


def detectar_id_reloj_repetido(db: Session, equipo: Equipo) -> list[Equipo]:
    """ID_RELOJ NO es único: si coincide con otro equipo se marca y se generan alertas para revisar."""
    db.flush()
    if not equipo.id_reloj_normalizado:
        return []
    otros = list(db.scalars(select(Equipo).where(Equipo.id_reloj_normalizado == equipo.id_reloj_normalizado,
                                                 Equipo.id != equipo.id)))
    if otros:
        for e in [equipo, *otros]:
            e.requiere_revision = True
            hermanos = [x.id for x in [equipo, *otros] if x.id != e.id]
            alertas.crear_alerta(db, tipo="id_reloj_repetido", entidad_tipo="equipo", entidad_id=e.id,
                                 descripcion=f"El ID_RELOJ {equipo.id_reloj} también figura en otro(s) equipo(s).",
                                 datos={"id_reloj": equipo.id_reloj, "otros_equipos": hermanos})
    return otros


def crear(db: Session, datos: dict, actor: Usuario | None = None) -> Equipo:
    equipo = Equipo(**_validar(datos, None))
    db.add(equipo)
    db.flush()
    detectar_id_reloj_repetido(db, equipo)
    auditoria.registrar(db, accion="equipo.crear", usuario=actor, entidad_tipo="equipo",
                        entidad_id=equipo.id, detalle={"id_reloj": equipo.id_reloj, "marca": equipo.marca})
    return equipo


def actualizar(db: Session, equipo: Equipo, datos: dict, actor: Usuario | None = None) -> Equipo:
    diff = aplicar_cambios(equipo, _validar(datos, equipo))
    if diff:
        detectar_id_reloj_repetido(db, equipo)
        auditoria.registrar(db, accion="equipo.editar", usuario=actor, entidad_tipo="equipo",
                            entidad_id=equipo.id, detalle=diff)
    return equipo


def listar(db: Session, q: str | None = None, estado: str | None = None, marca: str | None = None,
           solo_revision: bool = False, pagina: int = 1) -> Pagina:
    """Filas: (Equipo, propietario actual, licencia actual, precinto vigente)."""
    prop, due, asig, lic, pre = (aliased(PropiedadEquipo), aliased(Entidad), aliased(Asignacion),
                                 aliased(Licencia), aliased(Precinto))
    stmt = (select(Equipo, due, lic, pre)
            .outerjoin(prop, and_(prop.equipo_id == Equipo.id, prop.fecha_fin.is_(None)))
            .outerjoin(due, due.id == prop.entidad_id)
            .outerjoin(asig, and_(asig.equipo_id == Equipo.id, asig.fecha_fin.is_(None)))
            .outerjoin(lic, lic.id == asig.licencia_id)
            .outerjoin(pre, and_(pre.equipo_id == Equipo.id, pre.fecha_retiro.is_(None)))
            .order_by(Equipo.id_reloj_normalizado, Equipo.id))
    if q and q.strip():
        from app.services.comun import filtro_palabras
        cond = [contiene(Equipo.marca, q.strip()), contiene(Equipo.modelo, q.strip()),
                contiene(Equipo.nro_serie, q.strip()),
                exists().where(Precinto.equipo_id == Equipo.id,
                               contiene(Precinto.numero_normalizado, normalizar_codigo(q) or "\x00"))]
        if cod := normalizar_codigo(q):
            cond.append(contiene(Equipo.id_reloj_normalizado, cod))
        if (f := filtro_palabras(due.nombre_normalizado, q)) is not None:
            cond.append(f)
        stmt = stmt.where(or_(*cond))
    if estado:
        stmt = stmt.where(Equipo.estado == estado)
    if marca:
        stmt = stmt.where(Equipo.marca == marca)
    if solo_revision:
        stmt = stmt.where(Equipo.requiere_revision.is_(True))
    return paginar(db, stmt, pagina)


def historial_propiedad(db: Session, equipo_id: int) -> list[PropiedadEquipo]:
    return list(db.scalars(select(PropiedadEquipo).where(PropiedadEquipo.equipo_id == equipo_id)
                           .order_by(PropiedadEquipo.fecha_fin.is_(None).desc(), PropiedadEquipo.id.desc())))


def historial_asignaciones(db: Session, equipo_id: int) -> list[Asignacion]:
    return list(db.scalars(select(Asignacion).where(Asignacion.equipo_id == equipo_id)
                           .order_by(Asignacion.fecha_fin.is_(None).desc(), Asignacion.id.desc())))


def historial_precintos(db: Session, equipo_id: int) -> list[Precinto]:
    return list(db.scalars(select(Precinto).where(Precinto.equipo_id == equipo_id)
                           .order_by(Precinto.fecha_retiro.is_(None).desc(), Precinto.id.desc())))
