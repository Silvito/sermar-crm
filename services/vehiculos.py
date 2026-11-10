from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import Asignacion, Licencia, Usuario, Vehiculo
from app.models.constantes import EstadoVehiculo
from app.services import auditoria
from app.services.comun import Pagina, aplicar_cambios, contiene, limpiar, paginar, texto_libre


def _validar(db: Session, datos: dict, actual: Vehiculo | None) -> dict:
    patente = limpiar(datos.get("patente"))
    anio = limpiar(datos.get("anio"))
    if anio is not None:
        if not anio.isdigit() or not 1950 <= int(anio) <= 2100:
            raise ErrorValidacion("El año no es válido")
        anio = int(anio)
    estado = datos.get("estado") or (actual.estado if actual else EstadoVehiculo.ACTIVO)
    if estado not in EstadoVehiculo.TODOS:
        raise ErrorValidacion("Estado inválido")
    if patente is None and not limpiar(datos.get("marca")):
        raise ErrorValidacion("Ingrese al menos la patente o la marca")
    if patente:
        patente = patente.upper()
        clave = normalizar_codigo(patente)
        otro = db.scalar(select(Vehiculo).where(Vehiculo.patente_normalizada == clave))
        if otro and (actual is None or otro.id != actual.id):
            raise ErrorValidacion(f"Ya existe un vehículo con la patente {otro.patente}")
    return {"patente": patente, "marca": limpiar(datos.get("marca")), "modelo": limpiar(datos.get("modelo")),
            "anio": anio, "estado": estado, "observaciones": texto_libre(datos.get("observaciones"))}


def crear(db: Session, datos: dict, actor: Usuario | None = None) -> Vehiculo:
    v = Vehiculo(**_validar(db, datos, None))
    db.add(v)
    db.flush()
    auditoria.registrar(db, accion="vehiculo.crear", usuario=actor, entidad_tipo="vehiculo",
                        entidad_id=v.id, detalle={"patente": v.patente})
    return v


def actualizar(db: Session, v: Vehiculo, datos: dict, actor: Usuario | None = None) -> Vehiculo:
    diff = aplicar_cambios(v, _validar(db, datos, v))
    if diff:
        auditoria.registrar(db, accion="vehiculo.editar", usuario=actor, entidad_tipo="vehiculo",
                            entidad_id=v.id, detalle=diff)
    return v


def listar(db: Session, q: str | None = None, estado: str | None = None, pagina: int = 1) -> Pagina:
    """Filas: (Vehiculo, licencia actual)."""
    asig, lic = aliased(Asignacion), aliased(Licencia)
    stmt = (select(Vehiculo, lic)
            .outerjoin(asig, and_(asig.vehiculo_id == Vehiculo.id, asig.fecha_fin.is_(None)))
            .outerjoin(lic, lic.id == asig.licencia_id)
            .order_by(Vehiculo.patente_normalizada, Vehiculo.id))
    if q and q.strip():
        cond = [contiene(Vehiculo.marca, q.strip().upper()), contiene(Vehiculo.modelo, q.strip().upper()),
                contiene(lic.numero, q.strip())]
        if cod := normalizar_codigo(q):
            cond.append(contiene(Vehiculo.patente_normalizada, cod))
        stmt = stmt.where(or_(*cond))
    if estado:
        stmt = stmt.where(Vehiculo.estado == estado)
    return paginar(db, stmt, pagina)


def historial_asignaciones(db: Session, vehiculo_id: int) -> list[Asignacion]:
    return list(db.scalars(select(Asignacion).where(Asignacion.vehiculo_id == vehiculo_id)
                           .order_by(Asignacion.fecha_fin.is_(None).desc(), Asignacion.id.desc())))
