"""Compraventa e intermediación de taxímetros.

Concretar una operación cambia la PROPIEDAD del equipo y registra el importe y la comisión de SERMAR.
No toca instalaciones, precintos ni reparaciones: el historial técnico del equipo no se altera."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dinero import pesos_a_centavos
from app.core.errores import ErrorValidacion
from app.models import Asignacion, Equipo, Entidad, TransaccionEquipo, Usuario
from app.models.constantes import EstadoTransaccion, FormaPago, TipoTransaccion
from app.services import auditoria, propiedad
from app.services.comun import Pagina, fecha_o_none, paginar, texto_libre


def _centavos(valor, nombre: str) -> int:
    if valor in (None, ""):
        return 0
    c = pesos_a_centavos(valor)
    if c < 0:
        raise ErrorValidacion(f"{nombre} no puede ser negativo")
    return c


def _validar_partes(db: Session, tipo: str, equipo: Equipo, vendedor: Entidad, comprador: Entidad) -> None:
    if vendedor.id == comprador.id:
        raise ErrorValidacion("El vendedor y el comprador no pueden ser la misma parte")
    sermar_v, sermar_c = vendedor.es_propia, comprador.es_propia
    if tipo == TipoTransaccion.VENTA_SERMAR and not (sermar_v and not sermar_c):
        raise ErrorValidacion("En una venta de SERMAR, el vendedor debe ser SERMAR y el comprador un cliente")
    if tipo == TipoTransaccion.COMPRA_SERMAR and not (sermar_c and not sermar_v):
        raise ErrorValidacion("En una compra de SERMAR, el comprador debe ser SERMAR y el vendedor un cliente")
    if tipo in (TipoTransaccion.ENTRE_TAXISTAS, TipoTransaccion.INTERMEDIACION) and (sermar_v or sermar_c):
        raise ErrorValidacion("En este tipo de operación ni el vendedor ni el comprador pueden ser SERMAR")
    dueno = propiedad.vigente(db, equipo.id)
    if dueno and dueno.entidad_id != vendedor.id:
        quien = dueno.entidad.nombre_completo
        raise ErrorValidacion(f"El propietario actual del taxímetro es {quien}: solo esa parte puede venderlo")


def crear(db: Session, datos: dict, actor: Usuario) -> TransaccionEquipo:
    tipo = datos.get("tipo")
    if tipo not in TipoTransaccion.TODOS:
        raise ErrorValidacion("Elija el tipo de operación")
    try:
        equipo = db.get(Equipo, int(datos.get("equipo_id") or 0))
        vendedor = db.get(Entidad, int(datos.get("vendedor_id") or 0))
        comprador = db.get(Entidad, int(datos.get("comprador_id") or 0))
    except ValueError as exc:
        raise ErrorValidacion("Datos incompletos") from exc
    if not (equipo and vendedor and comprador):
        raise ErrorValidacion("Elija el taxímetro, el vendedor y el comprador")
    _validar_partes(db, tipo, equipo, vendedor, comprador)
    forma = datos.get("forma_pago") or None
    if forma and forma not in FormaPago.TODOS:
        raise ErrorValidacion("Forma de pago inválida")
    fecha = fecha_o_none(datos.get("fecha")) or date.today()
    comision = _centavos(datos.get("comision"), "La comisión")
    if tipo == TipoTransaccion.ENTRE_TAXISTAS and comision:
        raise ErrorValidacion("Una venta entre taxistas sin intervención de SERMAR no lleva comisión")
    if tipo in (TipoTransaccion.VENTA_SERMAR, TipoTransaccion.COMPRA_SERMAR) and comision:
        raise ErrorValidacion("La comisión solo corresponde a una intermediación")
    tx = TransaccionEquipo(equipo_id=equipo.id, tipo=tipo, vendedor_id=vendedor.id, comprador_id=comprador.id,
                           fecha=fecha, precio_centavos=_centavos(datos.get("precio"), "El precio"), forma_pago=forma,
                           comision_centavos=comision, observaciones=texto_libre(datos.get("observaciones")),
                           creado_por_id=actor.id)
    db.add(tx)
    db.flush()
    auditoria.registrar(db, accion="transaccion.crear", usuario=actor, entidad_tipo="transaccion", entidad_id=tx.id,
                        detalle={"tipo": tipo, "equipo_id": equipo.id, "precio_centavos": tx.precio_centavos})
    if datos.get("concretar") in ("1", "on", True):
        concretar(db, tx, actor)
    return tx


def concretar(db: Session, tx: TransaccionEquipo, actor: Usuario) -> TransaccionEquipo:
    if tx.estado != EstadoTransaccion.PENDIENTE:
        raise ErrorValidacion("Solo se pueden concretar operaciones pendientes")
    _validar_partes(db, tx.tipo, tx.equipo, tx.vendedor, tx.comprador)     # el propietario pudo cambiar
    propiedad.transferir(db, tx.equipo, tx.comprador_id, tx.fecha,
                         f"{tx.tipo.replace('_', ' ').capitalize()} n.º {tx.id}", actor, transaccion_id=tx.id)
    tx.estado, tx.concretada_en = EstadoTransaccion.CONCRETADA, datetime.now()
    # Si el equipo sigue instalado en una licencia cuyo titular no es el nuevo dueño, se avisa.
    inst = db.scalar(select(Asignacion).where(Asignacion.equipo_id == tx.equipo_id, Asignacion.fecha_fin.is_(None)))
    if inst:
        titular = propiedad.titular_de(db, inst.licencia_id)
        if titular and titular.entidad_id != tx.comprador_id:
            propiedad.alertar_propietario_distinto(db, tx.equipo, inst.licencia, tx.comprador_id, titular.entidad_id)
    db.flush()
    auditoria.registrar(db, accion="transaccion.concretar", usuario=actor, entidad_tipo="transaccion", entidad_id=tx.id)
    return tx


def anular(db: Session, tx: TransaccionEquipo, actor: Usuario) -> TransaccionEquipo:
    if tx.estado != EstadoTransaccion.PENDIENTE:
        raise ErrorValidacion("Una operación concretada no se anula: para corregirla, registre una operación nueva "
                              "(el historial de propiedad se conserva).")
    tx.estado = EstadoTransaccion.ANULADA
    auditoria.registrar(db, accion="transaccion.anular", usuario=actor, entidad_tipo="transaccion", entidad_id=tx.id)
    return tx


def listar(db: Session, estado: str | None = None, tipo: str | None = None, equipo_id: int | None = None,
           pagina: int = 1) -> Pagina:
    stmt = select(TransaccionEquipo).order_by(TransaccionEquipo.fecha.desc(), TransaccionEquipo.id.desc())
    for col, val in ((TransaccionEquipo.estado, estado), (TransaccionEquipo.tipo, tipo),
                     (TransaccionEquipo.equipo_id, equipo_id)):
        if val:
            stmt = stmt.where(col == val)
    return paginar(db, stmt, pagina)


def transacciones_de_equipo(db: Session, equipo_id: int) -> list[TransaccionEquipo]:
    return list(db.scalars(select(TransaccionEquipo).where(TransaccionEquipo.equipo_id == equipo_id)
                           .order_by(TransaccionEquipo.fecha.desc(), TransaccionEquipo.id.desc())))
