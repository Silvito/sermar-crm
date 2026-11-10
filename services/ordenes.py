"""Órdenes de trabajo.

- Numeración OT-AAAA-0001 transaccional.
- Los renglones guardan el precio y el costo del momento (las órdenes cerradas no cambian nunca).
- Los repuestos descuentan stock al cargarse y lo devuelven si se quitan (mientras la orden está abierta).
- Al ENTREGAR se exigen los registros técnicos que corresponden al tipo de trabajo (precinto, asignación).
- Una orden entregada o cancelada queda bloqueada; solo un administrador puede reabrirla."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo
from app.models import (Asignacion, Entidad, Equipo, Licencia, OrdenItem, OrdenTrabajo, Pago, Precinto, Presupuesto,
                        Usuario, Vehiculo)
from app.models.constantes import EstadoOrden, EstadoPresupuesto, TipoItem, TipoMovimiento, TipoOrden
from app.services import asignaciones, auditoria, inventario, items as svc_items, precintos
from app.services.comun import Pagina, contiene, fecha_o_none, filtro_palabras, limpiar, paginar, texto_libre
from app.services.secuencias import siguiente_numero_orden


def _id(valor) -> int | None:
    try:
        return int(valor) if str(valor or "").strip() else None
    except ValueError as exc:
        raise ErrorValidacion("Dato inválido en el formulario") from exc


def crear(db: Session, datos: dict, actor: Usuario) -> OrdenTrabajo:
    tipo = datos.get("tipo")
    if tipo not in TipoOrden.TODOS:
        raise ErrorValidacion("Elija el tipo de trabajo")
    licencia = db.get(Licencia, _id(datos.get("licencia_id")) or 0)
    entidad_id = _id(datos.get("entidad_id"))
    vehiculo_id, equipo_id = _id(datos.get("vehiculo_id")), _id(datos.get("equipo_id"))
    if licencia:
        actual = asignaciones.vigente(db, licencia.id)
        if actual and vehiculo_id is None and equipo_id is None:
            vehiculo_id, equipo_id = actual.vehiculo_id, actual.equipo_id
        if entidad_id is None:
            from app.services.propiedad import titular_de
            t = titular_de(db, licencia.id)
            entidad_id = t.entidad_id if t else None
    entidad = db.get(Entidad, entidad_id or 0)
    if entidad is None:
        raise ErrorValidacion("Elija el cliente")
    if vehiculo_id and db.get(Vehiculo, vehiculo_id) is None or equipo_id and db.get(Equipo, equipo_id) is None:
        raise ErrorValidacion("El vehículo o el taxímetro elegido no existe")
    tecnico_id = _id(datos.get("tecnico_id")) or actor.id
    ingreso = fecha_o_none(datos.get("fecha_ingreso")) or date.today()
    orden = OrdenTrabajo(numero=siguiente_numero_orden(db, ingreso), entidad_id=entidad.id,
                         licencia_id=licencia.id if licencia else None, vehiculo_id=vehiculo_id, equipo_id=equipo_id,
                         tipo=tipo, fecha_ingreso=ingreso, tecnico_id=tecnico_id, creado_por_id=actor.id,
                         diagnostico=texto_libre(datos.get("diagnostico")),
                         observaciones=texto_libre(datos.get("observaciones")))
    db.add(orden)
    db.flush()
    auditoria.registrar(db, accion="orden.crear", usuario=actor, entidad_tipo="orden", entidad_id=orden.id,
                        detalle={"numero": orden.numero, "tipo": tipo})
    return orden


def _abierta(orden: OrdenTrabajo) -> None:
    if orden.cerrada:
        raise ErrorValidacion(f"La orden {orden.numero} está {orden.estado}: no se puede modificar. "
                              "Un administrador puede reabrirla.")


def actualizar(db: Session, orden: OrdenTrabajo, datos: dict, actor: Usuario) -> OrdenTrabajo:
    _abierta(orden)
    orden.diagnostico = texto_libre(datos.get("diagnostico"))
    orden.trabajo_realizado = texto_libre(datos.get("trabajo_realizado"))
    orden.observaciones = texto_libre(datos.get("observaciones"))
    if _id(datos.get("tecnico_id")):
        orden.tecnico_id = _id(datos.get("tecnico_id"))
    auditoria.registrar(db, accion="orden.editar", usuario=actor, entidad_tipo="orden", entidad_id=orden.id)
    return orden


def recalcular_total(db: Session, orden: OrdenTrabajo) -> int:
    db.flush()
    db.refresh(orden)
    orden.total_centavos = sum(i.subtotal_centavos for i in orden.items)
    db.flush()
    return orden.total_centavos


def agregar_item(db: Session, orden: OrdenTrabajo, datos: dict, actor: Usuario) -> OrdenItem:
    _abierta(orden)
    campos = svc_items.resolver(db, datos)
    if campos["tipo"] == TipoItem.PRODUCTO:       # falla acá si no hay stock, antes de crear el renglón
        inventario.mover(db, campos["producto_id"], TipoMovimiento.CONSUMO_ORDEN, campos["cantidad"], actor,
                         orden_id=orden.id, motivo=f"Orden {orden.numero}",
                         costo_unitario_centavos=campos["costo_unitario_centavos"])
    item = OrdenItem(orden_id=orden.id, **campos)
    db.add(item)
    recalcular_total(db, orden)
    auditoria.registrar(db, accion="orden.agregar_item", usuario=actor, entidad_tipo="orden", entidad_id=orden.id,
                        detalle={"descripcion": item.descripcion, "cantidad": item.cantidad,
                                 "precio_centavos": item.precio_unitario_centavos})
    return item


def quitar_item(db: Session, orden: OrdenTrabajo, item_id: int, actor: Usuario) -> None:
    _abierta(orden)
    item = db.get(OrdenItem, item_id)
    if item is None or item.orden_id != orden.id:
        raise ErrorValidacion("El renglón no existe")
    if item.tipo == TipoItem.PRODUCTO and item.producto_id:
        inventario.mover(db, item.producto_id, TipoMovimiento.DEVOLUCION_ORDEN, item.cantidad, actor,
                         orden_id=orden.id, motivo=f"Se quitó de la orden {orden.numero}")
    auditoria.registrar(db, accion="orden.quitar_item", usuario=actor, entidad_tipo="orden", entidad_id=orden.id,
                        detalle={"descripcion": item.descripcion, "cantidad": item.cantidad})
    db.delete(item)
    recalcular_total(db, orden)


def copiar_desde_presupuesto(db: Session, orden: OrdenTrabajo, p: Presupuesto, actor: Usuario) -> int:
    """Carga en la orden los renglones de un presupuesto aprobado (con sus precios) y los vincula."""
    _abierta(orden)
    if p.estado != EstadoPresupuesto.APROBADO:
        raise ErrorValidacion("Solo se cargan presupuestos aprobados")
    if p.entidad_id != orden.entidad_id:
        raise ErrorValidacion("El presupuesto es de otro cliente")
    if p.orden_id and p.orden_id != orden.id:
        raise ErrorValidacion("El presupuesto ya está vinculado a otra orden")
    for it in p.items:
        agregar_item(db, orden, {"tipo": it.tipo, "servicio_id": it.servicio_id or "", "producto_id": it.producto_id or "",
                                 "descripcion": it.descripcion, "cantidad": it.cantidad,
                                 "precio": f"{it.precio_unitario_centavos // 100},{it.precio_unitario_centavos % 100:02d}"}, actor)
    p.orden_id = orden.id
    return len(p.items)


# ---------------------------------------------------------------- registros técnicos desde la orden
def registrar_cambio_precinto(db: Session, orden: OrdenTrabajo, numero, fecha, motivo, actor: Usuario) -> Precinto:
    _abierta(orden)
    if not orden.equipo_id:
        raise ErrorValidacion("La orden no tiene taxímetro: elija uno antes de registrar el precinto")
    motivo = limpiar(motivo) or ("Cambio de tarifa" if orden.tipo == TipoOrden.CAMBIO_TARIFA else "Cambio de precinto")
    return precintos.cambiar_precinto(db, orden.equipo, numero, fecha, motivo, actor, orden_id=orden.id)


def registrar_cambio_asignacion(db: Session, orden: OrdenTrabajo, *, vehiculo_id, equipo_id, fecha, actor: Usuario,
                                precinto_numero=None, motivo_excepcion=None) -> Asignacion | None:
    _abierta(orden)
    if not orden.licencia_id:
        raise ErrorValidacion("La orden no tiene licencia asociada")
    nueva = asignaciones.cambiar(db, orden.licencia, vehiculo_id=_id(vehiculo_id), equipo_id=_id(equipo_id), fecha=fecha,
                                 actor=actor, orden_id=orden.id, precinto_numero=precinto_numero,
                                 motivo_excepcion=motivo_excepcion)
    orden.vehiculo_id, orden.equipo_id = _id(vehiculo_id), _id(equipo_id) or orden.equipo_id
    return nueva


def faltantes_para_entregar(db: Session, orden: OrdenTrabajo) -> list[str]:
    """Registros técnicos que el taller exige antes de entregar, según el tipo de trabajo."""
    faltan = []
    if orden.tipo in TipoOrden.EXIGEN_PRECINTO and not db.scalar(select(Precinto.id).where(Precinto.orden_id == orden.id)):
        faltan.append("Falta registrar el número de precinto nuevo (cada cambio de tarifa o instalación lleva precinto nuevo).")
    if orden.tipo in TipoOrden.EXIGEN_ASIGNACION and not db.scalar(select(Asignacion.id).where(Asignacion.orden_id == orden.id)):
        faltan.append("Falta registrar el vehículo/taxímetro de la licencia desde esta orden.")
    if orden.tipo == TipoOrden.DESINSTALACION and not db.scalar(select(Asignacion.id).where(Asignacion.orden_fin_id == orden.id)):
        faltan.append("Falta registrar la desinstalación desde esta orden.")
    return faltan


def cambiar_estado(db: Session, orden: OrdenTrabajo, nuevo: str, actor: Usuario) -> OrdenTrabajo:
    if nuevo not in EstadoOrden.TODOS:
        raise ErrorValidacion("Estado inválido")
    if nuevo == orden.estado:
        raise ErrorValidacion("La orden ya está en ese estado")
    anterior = orden.estado
    if orden.cerrada:
        if nuevo in EstadoOrden.CERRADOS or not actor.es_admin:
            raise ErrorValidacion("Una orden cerrada solo puede reabrirla un administrador")
        orden.cerrada_en, orden.fecha_fin = None, None
    elif nuevo == EstadoOrden.ENTREGADO:
        faltan = faltantes_para_entregar(db, orden)
        if faltan:
            raise ErrorValidacion(" ".join(faltan))
        recalcular_total(db, orden)                       # importes definitivos
        orden.fecha_fin, orden.cerrada_en = date.today(), datetime.now()
    elif nuevo == EstadoOrden.CANCELADO:
        if db.scalar(select(Pago.id).where(Pago.orden_id == orden.id, Pago.anulado.is_(False)).limit(1)):
            raise ErrorValidacion("La orden tiene pagos registrados: un administrador debe anularlos (devolución) antes de cancelar.")
        orden.fecha_fin, orden.cerrada_en = date.today(), datetime.now()
    orden.estado = nuevo
    auditoria.registrar(db, accion="orden.estado", usuario=actor, entidad_tipo="orden", entidad_id=orden.id,
                        detalle={"antes": anterior, "despues": nuevo})
    return orden


def listar(db: Session, q: str | None = None, estado: str | None = None, tipo: str | None = None,
           abiertas: bool = False, entidad_id: int | None = None, equipo_id: int | None = None,
           licencia_id: int | None = None, pagina: int = 1) -> Pagina:
    stmt = (select(OrdenTrabajo).join(Entidad, Entidad.id == OrdenTrabajo.entidad_id)
            .outerjoin(Licencia, Licencia.id == OrdenTrabajo.licencia_id)
            .outerjoin(Vehiculo, Vehiculo.id == OrdenTrabajo.vehiculo_id)
            .outerjoin(Equipo, Equipo.id == OrdenTrabajo.equipo_id).order_by(OrdenTrabajo.id.desc()))
    if q and q.strip():
        cond = [OrdenTrabajo.numero.like(f"%{q.strip().upper()}%"), contiene(Licencia.numero, q.strip())]
        if (f := filtro_palabras(Entidad.nombre_normalizado, q)) is not None:
            cond.append(f)
        if cod := normalizar_codigo(q):
            cond += [contiene(Vehiculo.patente_normalizada, cod), contiene(Equipo.id_reloj_normalizado, cod)]
        from sqlalchemy import or_
        stmt = stmt.where(or_(*cond))
    if estado:
        stmt = stmt.where(OrdenTrabajo.estado == estado)
    if tipo:
        stmt = stmt.where(OrdenTrabajo.tipo == tipo)
    if abiertas:
        stmt = stmt.where(OrdenTrabajo.estado.not_in(EstadoOrden.CERRADOS))
    for col, val in ((OrdenTrabajo.entidad_id, entidad_id), (OrdenTrabajo.equipo_id, equipo_id),
                     (OrdenTrabajo.licencia_id, licencia_id)):
        if val:
            stmt = stmt.where(col == val)
    return paginar(db, stmt, pagina)
