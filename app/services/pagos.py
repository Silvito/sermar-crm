"""Cobros, señas, pagos parciales y saldos. Un pago nunca se borra: se anula con motivo."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dinero import formatear_pesos, pesos_a_centavos
from app.core.errores import ErrorValidacion
from app.models import Entidad, OrdenTrabajo, Pago, Presupuesto, Usuario
from app.models.constantes import EstadoOrden, EstadoPresupuesto, FormaPago, TipoPago
from app.services import auditoria
from app.services.comun import fecha_o_none, limpiar, texto_libre


def _pagado_orden(db: Session, orden_id: int) -> int:
    """Pagos de la orden + señas hechas sobre un presupuesto vinculado a ella (sin contarlos dos veces)."""
    directos = db.scalar(select(func.coalesce(func.sum(Pago.monto_centavos), 0))
                         .where(Pago.orden_id == orden_id, Pago.anulado.is_(False))) or 0
    ids = select(Presupuesto.id).where(Presupuesto.orden_id == orden_id)
    por_presupuesto = db.scalar(select(func.coalesce(func.sum(Pago.monto_centavos), 0))
                                .where(Pago.presupuesto_id.in_(ids), Pago.orden_id.is_(None),
                                       Pago.anulado.is_(False))) or 0
    return directos + por_presupuesto


def _pagado_presupuesto(db: Session, presupuesto_id: int) -> int:
    return db.scalar(select(func.coalesce(func.sum(Pago.monto_centavos), 0))
                     .where(Pago.presupuesto_id == presupuesto_id, Pago.orden_id.is_(None),
                            Pago.anulado.is_(False))) or 0


def saldo_orden(db: Session, orden: OrdenTrabajo) -> dict:
    pagado = _pagado_orden(db, orden.id)
    return {"total": orden.total_centavos, "pagado": pagado, "saldo": orden.total_centavos - pagado}


def saldo_presupuesto(db: Session, p: Presupuesto) -> dict:
    pagado = _pagado_presupuesto(db, p.id)
    return {"total": p.total_centavos, "pagado": pagado, "saldo": p.total_centavos - pagado}


def registrar(db: Session, *, orden_id: int | None = None, presupuesto_id: int | None = None, monto, fecha=None,
              forma_pago: str | None = None, tipo: str | None = None, observaciones: str | None = None,
              actor: Usuario) -> Pago:
    if bool(orden_id) == bool(presupuesto_id):
        raise ErrorValidacion("El pago debe corresponder a una orden o a un presupuesto")
    monto_c = pesos_a_centavos(monto) if limpiar(monto) else 0
    if monto_c <= 0:
        raise ErrorValidacion("El monto debe ser mayor que cero")
    forma = forma_pago or FormaPago.EFECTIVO
    if forma not in FormaPago.TODOS:
        raise ErrorValidacion("Forma de pago inválida")
    fecha = fecha_o_none(fecha) or date.today()
    if fecha > date.today():
        raise ErrorValidacion("La fecha del pago no puede ser futura")
    if orden_id:
        doc = db.get(OrdenTrabajo, orden_id)
        if doc is None:
            raise ErrorValidacion("La orden no existe")
        if doc.estado == EstadoOrden.CANCELADO:
            raise ErrorValidacion("La orden está cancelada: no admite pagos")
        datos = saldo_orden(db, doc)
    else:
        doc = db.get(Presupuesto, presupuesto_id)
        if doc is None:
            raise ErrorValidacion("El presupuesto no existe")
        if doc.estado == EstadoPresupuesto.RECHAZADO:
            raise ErrorValidacion("El presupuesto fue rechazado: no admite pagos")
        if doc.orden_id:
            raise ErrorValidacion("Este presupuesto ya está vinculado a una orden: registre el pago en la orden")
        datos = saldo_presupuesto(db, doc)
    saldo = datos["saldo"]
    if datos["total"] > 0 and monto_c > saldo:
        raise ErrorValidacion(f"El pago ({formatear_pesos(monto_c)}) supera el saldo pendiente ({formatear_pesos(max(saldo, 0))})")
    tipo = tipo or (TipoPago.SALDO if datos["total"] > 0 and monto_c == saldo else TipoPago.PARCIAL)
    if tipo not in TipoPago.TODOS:
        raise ErrorValidacion("Tipo de pago inválido")
    if tipo == TipoPago.SALDO and monto_c != saldo:
        raise ErrorValidacion(f"Un pago de «saldo» debe cancelar el saldo exacto ({formatear_pesos(max(saldo, 0))})")
    pago = Pago(fecha=fecha, monto_centavos=monto_c, forma_pago=forma, tipo=tipo, entidad_id=doc.entidad_id,
                orden_id=orden_id, presupuesto_id=presupuesto_id, observaciones=texto_libre(observaciones),
                creado_por_id=actor.id)
    db.add(pago)
    db.flush()
    auditoria.registrar(db, accion="pago.registrar", usuario=actor, entidad_tipo="pago", entidad_id=pago.id,
                        detalle={"monto_centavos": monto_c, "orden_id": orden_id, "presupuesto_id": presupuesto_id})
    return pago


def anular(db: Session, pago: Pago, motivo: str | None, actor: Usuario) -> Pago:
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede anular un pago")
    if pago.anulado:
        raise ErrorValidacion("El pago ya está anulado")
    if not limpiar(motivo):
        raise ErrorValidacion("Escriba el motivo de la anulación")
    pago.anulado, pago.anulado_en, pago.anulado_por_id = True, datetime.now(), actor.id
    pago.motivo_anulacion = limpiar(motivo)
    auditoria.registrar(db, accion="pago.anular", usuario=actor, entidad_tipo="pago", entidad_id=pago.id,
                        detalle={"motivo": pago.motivo_anulacion, "monto_centavos": pago.monto_centavos})
    return pago


def pagos_de_orden(db: Session, orden_id: int) -> list[Pago]:
    ids = select(Presupuesto.id).where(Presupuesto.orden_id == orden_id)
    return list(db.scalars(select(Pago).where((Pago.orden_id == orden_id) | (Pago.presupuesto_id.in_(ids)))
                           .order_by(Pago.fecha.desc(), Pago.id.desc())))


def pagos_de_presupuesto(db: Session, presupuesto_id: int) -> list[Pago]:
    return list(db.scalars(select(Pago).where(Pago.presupuesto_id == presupuesto_id)
                           .order_by(Pago.fecha.desc(), Pago.id.desc())))


def _resumen_trabajo(orden: OrdenTrabajo) -> str:
    """Qué se hizo, para reconocer la deuda sin abrir la orden: lo escrito, si no los renglones, si no el tipo."""
    texto = " ".join((orden.trabajo_realizado or "").split())
    return texto or ", ".join(i.descripcion for i in orden.items) or orden.tipo_legible


def pendientes(db: Session, entidad_id: int | None = None) -> list[dict]:
    """Órdenes (no canceladas) con saldo a cobrar. Primero las terminadas, de la deuda más vieja a la más nueva; después
    las que siguen abiertas. `dias` cuenta desde que se terminó el trabajo (fecha_fin); en una orden abierta es None, y
    también en una cerrada sin fecha: no se inventa."""
    stmt = select(OrdenTrabajo).where(OrdenTrabajo.estado != EstadoOrden.CANCELADO, OrdenTrabajo.total_centavos > 0)
    if entidad_id:
        stmt = stmt.where(OrdenTrabajo.entidad_id == entidad_id)
    hoy, filas = date.today(), []
    for o in db.scalars(stmt.order_by(OrdenTrabajo.fecha_ingreso, OrdenTrabajo.id)):
        s = saldo_orden(db, o)
        if s["saldo"] > 0:
            desde = o.fecha_fin if o.cerrada else None
            filas.append({"orden": o, **s, "trabajo": _resumen_trabajo(o), "desde": desde,
                          "dias": max((hoy - desde).days, 0) if desde else None})
    return sorted(filas, key=lambda f: (f["desde"] is None, not f["orden"].cerrada, f["desde"] or f["orden"].fecha_ingreso, f["orden"].id))


def deuda_por_cliente(db: Session) -> list[dict]:
    """Total por cliente, de mayor a menor. `dias`: los de su deuda terminada más vieja (None si no tiene)."""
    acum: dict[int, dict] = {}
    for f in pendientes(db):                     # la primera de cada cliente es la más vieja
        e = f["orden"].entidad
        fila = acum.setdefault(e.id, {"entidad": e, "saldo": 0, "ordenes": 0, "dias": f["dias"]})
        fila["saldo"] += f["saldo"]
        fila["ordenes"] += 1
    return sorted(acum.values(), key=lambda x: -x["saldo"])
