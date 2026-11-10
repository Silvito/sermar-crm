from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import AlertaRevision, Equipo, Usuario
from app.models.constantes import EstadoAlerta
from app.services import auditoria
from app.services.comun import Pagina, paginar, texto_libre

ROTULOS = {
    "id_reloj_repetido": "ID_RELOJ repetido",
    "id_reloj_formato": "ID_RELOJ con formato inusual",
    "marca_dudosa": "Marca del reloj dudosa",
    "patente_formato": "Patente con formato inusual",
    "titular_similar": "Titular con nombre repetido",
    "sin_titular": "Licencia sin titular",
    "precinto_repetido": "Precinto repetido",
}


def crear_alerta(db: Session, *, tipo: str, entidad_tipo: str, entidad_id: int | None,
                 descripcion: str, datos: dict | None = None) -> AlertaRevision | None:
    """Crea una alerta abierta, salvo que ya haya una igual abierta para esa entidad."""
    existente = db.scalar(select(AlertaRevision).where(
        AlertaRevision.tipo == tipo, AlertaRevision.entidad_tipo == entidad_tipo,
        AlertaRevision.entidad_id == entidad_id, AlertaRevision.estado == EstadoAlerta.ABIERTA))
    if existente:
        return None
    alerta = AlertaRevision(tipo=tipo, entidad_tipo=entidad_tipo, entidad_id=entidad_id,
                            descripcion=descripcion, datos=datos)
    db.add(alerta)
    return alerta


def listar(db: Session, estado: str | None = EstadoAlerta.ABIERTA, tipo: str | None = None,
           pagina: int = 1) -> Pagina:
    stmt = select(AlertaRevision).order_by(AlertaRevision.creado_en.desc(), AlertaRevision.id.desc())
    if estado:
        stmt = stmt.where(AlertaRevision.estado == estado)
    if tipo:
        stmt = stmt.where(AlertaRevision.tipo == tipo)
    return paginar(db, stmt, pagina)


def contar_abiertas(db: Session) -> int:
    from sqlalchemy import func
    return db.scalar(select(func.count()).select_from(AlertaRevision)
                     .where(AlertaRevision.estado == EstadoAlerta.ABIERTA)) or 0


def resolver(db: Session, alerta_id: int, *, estado: str, nota: str | None, actor: Usuario) -> AlertaRevision:
    if estado not in (EstadoAlerta.RESUELTA, EstadoAlerta.DESCARTADA):
        raise ErrorValidacion("Estado inválido")
    alerta = db.get(AlertaRevision, alerta_id)
    if alerta is None:
        raise ErrorValidacion("No existe la alerta")
    alerta.estado, alerta.resuelto_en = estado, datetime.now()
    alerta.resuelto_por_id, alerta.nota_resolucion = actor.id, texto_libre(nota)
    db.flush()
    if alerta.entidad_tipo == "equipo" and alerta.entidad_id:
        quedan = db.scalar(select(AlertaRevision.id).where(
            AlertaRevision.entidad_tipo == "equipo", AlertaRevision.entidad_id == alerta.entidad_id,
            AlertaRevision.estado == EstadoAlerta.ABIERTA).limit(1))
        equipo = db.get(Equipo, alerta.entidad_id)
        if equipo and not quedan:
            equipo.requiere_revision = False
    auditoria.registrar(db, accion=f"alerta.{estado}", usuario=actor, entidad_tipo="alerta_revision",
                        entidad_id=alerta.id, detalle={"nota": alerta.nota_resolucion})
    return alerta
