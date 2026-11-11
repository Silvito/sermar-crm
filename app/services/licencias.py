from __future__ import annotations

from datetime import date

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import Asignacion, Entidad, Equipo, Licencia, LicenciaTitular, Usuario, Vehiculo
from app.models.constantes import EstadoLicencia
from app.services import auditoria
from app.services.comun import (Pagina, aplicar_cambios, contiene, fecha_o_none, filtro_palabras, limpiar,
                                paginar, texto_libre)


def _titular_valido(db: Session, titular_id: int) -> Entidad:
    titular = db.get(Entidad, titular_id)
    if titular is None:
        raise ErrorValidacion("El titular elegido no existe")
    if titular.es_propia:
        raise ErrorValidacion("SERMAR no puede figurar como titular de una licencia de taxi")
    return titular


def crear(db: Session, datos: dict, actor: Usuario | None = None) -> Licencia:
    numero = limpiar(datos.get("numero"))
    if not numero:
        raise ErrorValidacion("El número de licencia es obligatorio")
    if db.scalar(select(Licencia.id).where(Licencia.numero == numero)):
        raise ErrorValidacion(f"Ya existe la licencia {numero}")
    estado = datos.get("estado") or EstadoLicencia.ACTIVA
    if estado not in EstadoLicencia.TODOS:
        raise ErrorValidacion("Estado inválido")
    desde = fecha_o_none(datos.get("fecha_alta")) or date.today()
    licencia = Licencia(numero=numero, estado=estado, fecha_alta=desde,
                        observaciones=texto_libre(datos.get("observaciones")))
    db.add(licencia)
    db.flush()
    if datos.get("titular_id"):
        titular = _titular_valido(db, int(datos["titular_id"]))
        db.add(LicenciaTitular(licencia_id=licencia.id, entidad_id=titular.id, fecha_inicio=desde))
    auditoria.registrar(db, accion="licencia.crear", usuario=actor, entidad_tipo="licencia",
                        entidad_id=licencia.id, detalle={"numero": numero})
    return licencia


def actualizar(db: Session, licencia: Licencia, datos: dict, actor: Usuario | None = None) -> Licencia:
    estado = datos.get("estado") or licencia.estado
    if estado not in EstadoLicencia.TODOS:
        raise ErrorValidacion("Estado inválido")
    diff = aplicar_cambios(licencia, {"estado": estado,
                                      "observaciones": texto_libre(datos.get("observaciones")),
                                      "fecha_alta": fecha_o_none(datos.get("fecha_alta"))})
    if diff:
        auditoria.registrar(db, accion="licencia.editar", usuario=actor, entidad_tipo="licencia",
                            entidad_id=licencia.id, detalle=diff)
    return licencia


def titular_vigente(db: Session, licencia_id: int) -> LicenciaTitular | None:
    return db.scalar(select(LicenciaTitular).where(LicenciaTitular.licencia_id == licencia_id,
                                                   LicenciaTitular.fecha_fin.is_(None)))


def cambiar_titular(db: Session, licencia: Licencia, nuevo_titular_id: int, fecha, motivo: str | None,
                    actor: Usuario | None = None, transferir_equipo: bool = True) -> LicenciaTitular:
    """Cierra la titularidad vigente y abre otra. El historial no se borra ni se sobrescribe.
    Regla del taller: el taxímetro instalado acompaña al titular (si era suyo, pasa al nuevo titular)."""
    nuevo = _titular_valido(db, nuevo_titular_id)
    fecha = fecha_o_none(fecha) or date.today()
    actual = titular_vigente(db, licencia.id)
    if actual:
        if actual.entidad_id == nuevo.id:
            raise ErrorValidacion("Esa persona ya es el titular actual")
        if actual.fecha_inicio and fecha < actual.fecha_inicio:
            raise ErrorValidacion("La fecha del cambio es anterior al inicio de la titularidad actual")
        actual.fecha_fin = fecha
        db.flush()
    nueva = LicenciaTitular(licencia_id=licencia.id, entidad_id=nuevo.id, fecha_inicio=fecha,
                            motivo=limpiar(motivo))
    db.add(nueva)
    db.flush()
    if transferir_equipo and actual:
        from app.services import asignaciones, propiedad
        for inst in asignaciones.unidades_vigentes(db, licencia.id):      # todos los taxímetros en servicio
            if not inst.equipo_id:
                continue
            dueno = propiedad.vigente(db, inst.equipo_id)
            if dueno and dueno.entidad_id == actual.entidad_id:
                propiedad.transferir(db, inst.equipo, nuevo.id, fecha, "Cambio de titular de la licencia", actor)
            elif dueno and dueno.entidad_id != nuevo.id:
                propiedad.alertar_propietario_distinto(db, inst.equipo, licencia, dueno.entidad_id, nuevo.id)
    auditoria.registrar(db, accion="licencia.cambiar_titular", usuario=actor, entidad_tipo="licencia",
                        entidad_id=licencia.id, detalle={"nuevo_titular_id": nuevo.id, "fecha": fecha.isoformat()})
    return nueva


def listar(db: Session, q: str | None = None, estado: str | None = None, pagina: int = 1) -> Pagina:
    """Una fila por licencia: (Licencia, titular vigente, vehículo, taxímetro, cantidad de unidades).
    Se muestra la primera unidad; la búsqueda por patente o ID_RELOJ mira TODAS las unidades."""
    from sqlalchemy import exists, func
    lt, ent, asig = aliased(LicenciaTitular), aliased(Entidad), aliased(Asignacion)
    veh, eq = aliased(Vehiculo), aliased(Equipo)
    primera = (select(func.min(Asignacion.id)).where(Asignacion.licencia_id == Licencia.id,
                                                     Asignacion.fecha_fin.is_(None)).scalar_subquery())
    cuantas = (select(func.count()).where(Asignacion.licencia_id == Licencia.id, Asignacion.fecha_fin.is_(None))
               .select_from(Asignacion).scalar_subquery())
    stmt = (select(Licencia, ent, veh, eq, cuantas)
            .outerjoin(lt, and_(lt.licencia_id == Licencia.id, lt.fecha_fin.is_(None)))
            .outerjoin(ent, ent.id == lt.entidad_id)
            .outerjoin(asig, asig.id == primera)
            .outerjoin(veh, veh.id == asig.vehiculo_id)
            .outerjoin(eq, eq.id == asig.equipo_id)
            .order_by(Licencia.numero))
    if q and q.strip():
        condiciones = [contiene(Licencia.numero, q.strip())]
        if (f := filtro_palabras(ent.nombre_normalizado, q)) is not None:
            condiciones.append(f)
        if cod := normalizar_codigo(q):
            a2, v2, e2 = aliased(Asignacion), aliased(Vehiculo), aliased(Equipo)
            condiciones.append(exists().where(a2.licencia_id == Licencia.id, a2.fecha_fin.is_(None),
                                              a2.vehiculo_id == v2.id, contiene(v2.patente_normalizada, cod)))
            condiciones.append(exists().where(a2.licencia_id == Licencia.id, a2.fecha_fin.is_(None),
                                              a2.equipo_id == e2.id, contiene(e2.id_reloj_normalizado, cod)))
        stmt = stmt.where(or_(*condiciones))
    if estado:
        stmt = stmt.where(Licencia.estado == estado)
    return paginar(db, stmt, pagina)


def historial_titulares(db: Session, licencia_id: int) -> list[LicenciaTitular]:
    return list(db.scalars(select(LicenciaTitular).where(LicenciaTitular.licencia_id == licencia_id)
                           .order_by(LicenciaTitular.fecha_fin.is_(None).desc(), LicenciaTitular.id.desc())))


def historial_asignaciones(db: Session, licencia_id: int) -> list[Asignacion]:
    return list(db.scalars(select(Asignacion).where(Asignacion.licencia_id == licencia_id)
                           .order_by(Asignacion.fecha_fin.is_(None).desc(), Asignacion.id.desc())))


def buscar_por_numero(db: Session, texto: str | None) -> Licencia | None:
    numero = limpiar(texto)
    return db.scalar(select(Licencia).where(Licencia.numero == numero)) if numero else None


def numeros_parecidos(db: Session, texto: str | None, limite: int = 6) -> list[str]:
    """Números que contienen lo tipeado (para ayudar cuando la licencia exacta no existe)."""
    numero = limpiar(texto)
    if not numero:
        return []
    return list(db.scalars(select(Licencia.numero).where(contiene(Licencia.numero, numero))
                           .order_by(Licencia.numero).limit(limite)))
