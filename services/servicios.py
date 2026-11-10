"""Catálogo de servicios y tarifario con vigencia. Cambiar un precio no altera lo ya cargado."""
from __future__ import annotations

from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.dinero import pesos_a_centavos
from app.core.errores import ErrorValidacion
from app.models import Servicio, ServicioPrecio, Usuario
from app.services import auditoria
from app.services.comun import aplicar_cambios, fecha_o_none, limpiar, texto_libre


def precio_vigente(db: Session, servicio_id: int, fecha: date | None = None) -> ServicioPrecio | None:
    fecha = fecha or date.today()
    return db.scalar(select(ServicioPrecio).where(
        ServicioPrecio.servicio_id == servicio_id, ServicioPrecio.vigente_desde <= fecha,
        (ServicioPrecio.vigente_hasta.is_(None)) | (ServicioPrecio.vigente_hasta > fecha))
        .order_by(ServicioPrecio.vigente_desde.desc()))


def _precio(valor) -> int:
    if valor in (None, ""):
        raise ErrorValidacion("Ingrese el precio")
    c = pesos_a_centavos(valor)
    if c < 0:
        raise ErrorValidacion("El precio no puede ser negativo")
    return c


def crear(db: Session, datos: dict, actor: Usuario) -> Servicio:
    nombre = limpiar(datos.get("nombre"))
    if not nombre:
        raise ErrorValidacion("El nombre del servicio es obligatorio")
    if db.scalar(select(Servicio.id).where(Servicio.nombre == nombre)):
        raise ErrorValidacion(f"Ya existe el servicio «{nombre}»")
    s = Servicio(nombre=nombre, descripcion=texto_libre(datos.get("descripcion")), categoria=limpiar(datos.get("categoria")))
    db.add(s)
    db.flush()
    db.add(ServicioPrecio(servicio_id=s.id, precio_centavos=_precio(datos.get("precio")),
                          vigente_desde=fecha_o_none(datos.get("vigente_desde")) or date.today(), creado_por_id=actor.id))
    auditoria.registrar(db, accion="servicio.crear", usuario=actor, entidad_tipo="servicio", entidad_id=s.id,
                        detalle={"nombre": nombre})
    return s


def actualizar(db: Session, servicio: Servicio, datos: dict, actor: Usuario) -> Servicio:
    nombre = limpiar(datos.get("nombre"))
    if not nombre:
        raise ErrorValidacion("El nombre del servicio es obligatorio")
    otro = db.scalar(select(Servicio).where(Servicio.nombre == nombre, Servicio.id != servicio.id))
    if otro:
        raise ErrorValidacion(f"Ya existe el servicio «{nombre}»")
    diff = aplicar_cambios(servicio, {"nombre": nombre, "descripcion": texto_libre(datos.get("descripcion")),
                                      "categoria": limpiar(datos.get("categoria")),
                                      "activo": datos.get("activo") in ("1", "on", True)})
    if diff:
        auditoria.registrar(db, accion="servicio.editar", usuario=actor, entidad_tipo="servicio",
                            entidad_id=servicio.id, detalle=diff)
    return servicio


def cambiar_precio(db: Session, servicio: Servicio, precio, desde, actor: Usuario) -> ServicioPrecio:
    """Cierra el precio vigente y abre el nuevo. Las órdenes y presupuestos ya cargados no cambian."""
    nuevo = _precio(precio)
    desde = fecha_o_none(desde) or date.today()
    actual = precio_vigente(db, servicio.id) or db.scalar(
        select(ServicioPrecio).where(ServicioPrecio.servicio_id == servicio.id, ServicioPrecio.vigente_hasta.is_(None)))
    if actual:
        if actual.precio_centavos == nuevo:
            raise ErrorValidacion("El precio nuevo es igual al vigente")
        if desde < actual.vigente_desde:
            raise ErrorValidacion("La fecha es anterior al inicio del precio vigente")
        actual.vigente_hasta = desde
        db.flush()
    fila = ServicioPrecio(servicio_id=servicio.id, precio_centavos=nuevo, vigente_desde=desde, creado_por_id=actor.id)
    db.add(fila)
    db.flush()
    auditoria.registrar(db, accion="servicio.cambiar_precio", usuario=actor, entidad_tipo="servicio", entidad_id=servicio.id,
                        detalle={"antes": actual.precio_centavos if actual else None, "despues": nuevo,
                                 "desde": desde.isoformat()})
    return fila


def listar(db: Session, q: str | None = None, solo_activos: bool = False):
    """Filas: (Servicio, precio vigente hoy o None)."""
    sp = ServicioPrecio
    stmt = (select(Servicio, sp).outerjoin(sp, and_(sp.servicio_id == Servicio.id, sp.vigente_hasta.is_(None)))
            .order_by(Servicio.categoria, Servicio.nombre))
    if q and q.strip():
        stmt = stmt.where(Servicio.nombre.like(f"%{q.strip()}%") | Servicio.categoria.like(f"%{q.strip()}%"))
    if solo_activos:
        stmt = stmt.where(Servicio.activo.is_(True))
    return [tuple(r) for r in db.execute(stmt)]
