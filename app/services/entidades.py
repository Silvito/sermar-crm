from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import Entidad, LicenciaTitular, PropiedadEquipo, Usuario
from app.models.constantes import EstadoEntidad, TipoEntidad
from app.services import auditoria
from app.services.comun import Pagina, aplicar_cambios, filtro_palabras, limpiar, paginar, texto_libre


def _validar(datos: dict) -> dict:
    limpio = {
        "tipo": datos.get("tipo") or TipoEntidad.PERSONA,
        "nombre": limpiar(datos.get("nombre")),
        "apellido": limpiar(datos.get("apellido")),
        "telefono": limpiar(datos.get("telefono")),
        "whatsapp": limpiar(datos.get("whatsapp")),
        "direccion": limpiar(datos.get("direccion")),
        "email": limpiar(datos.get("email")),
        "observaciones": texto_libre(datos.get("observaciones")),
    }
    if limpio["tipo"] not in TipoEntidad.TODOS:
        raise ErrorValidacion("Tipo inválido")
    if not limpio["nombre"]:
        raise ErrorValidacion("El nombre es obligatorio")
    if limpio["email"] and ("@" not in limpio["email"] or " " in limpio["email"]):
        raise ErrorValidacion("El email no es válido")
    return limpio


def crear(db: Session, datos: dict, actor: Usuario | None = None) -> Entidad:
    entidad = Entidad(**_validar(datos))
    db.add(entidad)
    db.flush()
    auditoria.registrar(db, accion="entidad.crear", usuario=actor, entidad_tipo="entidad",
                        entidad_id=entidad.id, detalle={"nombre": entidad.nombre_completo})
    return entidad


def actualizar(db: Session, entidad: Entidad, datos: dict, actor: Usuario | None = None) -> Entidad:
    nuevos = _validar(datos)
    if entidad.es_propia:
        nuevos["tipo"] = TipoEntidad.ORGANIZACION
    estado = datos.get("estado")
    if estado:
        if estado not in EstadoEntidad.TODOS:
            raise ErrorValidacion("Estado inválido")
        nuevos["estado"] = estado
    diff = aplicar_cambios(entidad, nuevos)
    if diff:
        auditoria.registrar(db, accion="entidad.editar", usuario=actor, entidad_tipo="entidad",
                            entidad_id=entidad.id, detalle=diff)
    return entidad


def listar(db: Session, q: str | None = None, estado: str | None = None, pagina: int = 1) -> Pagina:
    stmt = select(Entidad).order_by(Entidad.nombre_normalizado)
    if (f := filtro_palabras(Entidad.nombre_normalizado, q)) is not None:
        stmt = stmt.where(f)
    if estado:
        stmt = stmt.where(Entidad.estado == estado)
    return paginar(db, stmt, pagina)


def licencias_de(db: Session, entidad_id: int) -> list[LicenciaTitular]:
    return list(db.scalars(select(LicenciaTitular).where(LicenciaTitular.entidad_id == entidad_id)
                           .order_by(LicenciaTitular.fecha_fin.is_(None).desc(), LicenciaTitular.id.desc())))


def equipos_de(db: Session, entidad_id: int) -> list[PropiedadEquipo]:
    return list(db.scalars(select(PropiedadEquipo).where(PropiedadEquipo.entidad_id == entidad_id)
                           .order_by(PropiedadEquipo.fecha_fin.is_(None).desc(), PropiedadEquipo.id.desc())))


def unidades_de(db: Session, entidad_id: int):
    """Vehículos y taxímetros en servicio en las licencias que hoy titulariza el cliente.
    Filas: (Licencia, Asignacion)."""
    from app.models import Asignacion, Licencia
    stmt = (select(Licencia, Asignacion)
            .join(LicenciaTitular, (LicenciaTitular.licencia_id == Licencia.id) & LicenciaTitular.fecha_fin.is_(None))
            .join(Asignacion, (Asignacion.licencia_id == Licencia.id) & Asignacion.fecha_fin.is_(None))
            .where(LicenciaTitular.entidad_id == entidad_id).order_by(Licencia.numero, Asignacion.id))
    return [tuple(r) for r in db.execute(stmt)]


def licencias_vigentes_de(db: Session, entidad_id: int):
    """Licencias que hoy titulariza el cliente."""
    from app.models import Licencia
    return list(db.scalars(select(Licencia).join(LicenciaTitular, (LicenciaTitular.licencia_id == Licencia.id)
                                                 & LicenciaTitular.fecha_fin.is_(None))
                           .where(LicenciaTitular.entidad_id == entidad_id).order_by(Licencia.numero)))


def opciones_de_trabajo(db: Session, entidad_id: int) -> dict:
    """Lo que el cliente tiene vinculado, para elegir sobre qué trabajar: unidades (vehículo/taxímetro) y
    licencias que todavía no tienen ninguna."""
    unidades = unidades_de(db, entidad_id)
    con_unidad = {lic.id for lic, _ in unidades}
    return {"unidades": unidades, "licencias_sin_unidad": [l for l in licencias_vigentes_de(db, entidad_id) if l.id not in con_unidad]}
