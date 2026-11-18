"""Órdenes de trabajo.

- Numeración OT-AAAA-0001 transaccional.
- Los renglones guardan el precio y el costo del momento (las órdenes cerradas no cambian nunca).
- Los repuestos descuentan stock al cargarse y lo devuelven si se quitan (mientras la orden está abierta).
- Al ENTREGAR se exigen los registros técnicos que corresponden al tipo de trabajo (precinto, asignación).
- Una orden entregada o cancelada queda bloqueada; solo un administrador puede reabrirla."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.dinero import formatear_pesos as _pesos
from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo
from app.models import (Asignacion, CampanaItem, Entidad, Equipo, Licencia, MovimientoInventario, OrdenItem, OrdenTrabajo, Pago, Precinto,
                        Presupuesto, Recepcion, TransaccionEquipo, Usuario, Vehiculo)
from app.models.constantes import EstadoOrden, EstadoPresupuesto, TipoItem, TipoMovimiento, TipoOrden
from app.services import adjuntos, asignaciones, auditoria, inventario, items as svc_items, pagos as svc_pagos, precintos
from app.services.comun import Pagina, contiene, fecha_o_none, filtro_palabras, limpiar, paginar, texto_libre
from app.services.secuencias import siguiente_numero_orden


def _id(valor) -> int | None:
    try:
        return int(valor) if str(valor or "").strip() else None
    except ValueError as exc:
        raise ErrorValidacion("Dato inválido en el formulario") from exc


def _desde_unidad(db: Session, unidad: str | None) -> dict | None:
    """'123' = unidad (asignación vigente) | 'lic-7' = licencia sin unidades."""
    unidad = (unidad or "").strip()
    if not unidad:
        return None
    if unidad.isdigit():
        a = db.get(Asignacion, int(unidad))
        if a is None or a.fecha_fin is not None:
            raise ErrorValidacion("La unidad elegida ya no está vigente")
        return {"licencia_id": a.licencia_id, "vehiculo_id": a.vehiculo_id, "equipo_id": a.equipo_id}
    if unidad.startswith("lic-") and unidad[4:].isdigit():
        return {"licencia_id": int(unidad[4:]), "vehiculo_id": None, "equipo_id": None}
    raise ErrorValidacion("Unidad inválida")


def _resolver_vinculos(db: Session, datos: dict, entidad_id: int | None, autocompletar: bool = True,
                       inferir_licencia: bool = True):
    """-> (licencia, vehiculo_id, equipo_id, entidad_id). Trae solo lo que ya está vinculado:
    el número de licencia tipeado manda (trae su titular y sus unidades); si hay una única unidad se completa sola
    y si hay varias hay que elegir. Sin licencia, se puede inferir de un cliente con una única licencia."""
    from app.services import entidades
    unidad = _desde_unidad(db, datos.get("unidad"))
    numero = (datos.get("licencia_numero") or "").strip()
    lic_tipeada = None
    if numero:                                  # funciona aunque la pantalla no haya alcanzado a actualizarse
        lic_tipeada = db.scalar(select(Licencia).where(Licencia.numero == numero))
        if lic_tipeada is None:
            raise ErrorValidacion(f"No existe la licencia {numero}")
        if unidad is not None and unidad["licencia_id"] != lic_tipeada.id:
            unidad = None                       # la unidad elegida era de otra licencia
    src = unidad if unidad is not None else {k: _id(datos.get(k)) for k in ("licencia_id", "vehiculo_id", "equipo_id")}
    if lic_tipeada is not None and unidad is None:
        src = {**src, "licencia_id": lic_tipeada.id}
    licencia_id, vehiculo_id, equipo_id = src["licencia_id"], src["vehiculo_id"], src["equipo_id"]
    licencia = db.get(Licencia, licencia_id) if licencia_id else None
    if licencia_id and licencia is None:
        raise ErrorValidacion("La licencia elegida no existe")
    if vehiculo_id and db.get(Vehiculo, vehiculo_id) is None or equipo_id and db.get(Equipo, equipo_id) is None:
        raise ErrorValidacion("El vehículo o el taxímetro elegido no existe")
    if inferir_licencia and autocompletar and unidad is None and licencia is None and entidad_id and vehiculo_id is None and equipo_id is None:
        lics = entidades.licencias_vigentes_de(db, entidad_id)
        if len(lics) == 1:
            licencia = lics[0]
        else:
            unidades = entidades.unidades_de(db, entidad_id)
            if len(unidades) == 1:
                licencia = unidades[0][0]
    if autocompletar and unidad is None and licencia and vehiculo_id is None and equipo_id is None:
        unidades = asignaciones.unidades_vigentes(db, licencia.id)
        if len(unidades) == 1:                       # con varias unidades se elige a mano
            vehiculo_id, equipo_id = unidades[0].vehiculo_id, unidades[0].equipo_id
    if entidad_id is None and licencia:
        from app.services.propiedad import titular_de
        t = titular_de(db, licencia.id)
        entidad_id = t.entidad_id if t else None
    return licencia, vehiculo_id, equipo_id, entidad_id


def crear(db: Session, datos: dict, actor: Usuario) -> OrdenTrabajo:
    tipo = datos.get("tipo")
    if tipo not in TipoOrden.TODOS:
        raise ErrorValidacion("Elija el tipo de trabajo")
    licencia, vehiculo_id, equipo_id, entidad_id = _resolver_vinculos(db, datos, _id(datos.get("entidad_id")))
    entidad = db.get(Entidad, entidad_id or 0)
    if entidad is None:
        raise ErrorValidacion("Elija el cliente")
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
                        detalle={"numero": orden.numero, "tipo": tipo, "licencia_id": orden.licencia_id,
                                 "equipo_id": equipo_id, "vehiculo_id": vehiculo_id})
    return orden


def vincular(db: Session, orden: OrdenTrabajo, datos: dict, actor: Usuario) -> OrdenTrabajo:
    """Cambia el cliente, la licencia, el vehículo y el taxímetro de una orden ABIERTA (por si se creó sin ellos
    o con otros). Elegir una licencia trae su titular; con 'unidad' se toman licencia, vehículo y taxímetro juntos."""
    _abierta(orden)
    explicito = _id(datos.get("entidad_id"))
    nueva_lic_tipeada = (datos.get("licencia_numero") or "").strip()
    actual_num = orden.licencia.numero if orden.licencia else ""
    cambio_licencia = bool(datos.get("unidad")) or (nueva_lic_tipeada != actual_num if "licencia_numero" in datos else
                                                    (_id(datos.get("licencia_id")) or None) != orden.licencia_id)
    licencia, vehiculo_id, equipo_id, derivado = _resolver_vinculos(
        db, datos, explicito, autocompletar=cambio_licencia, inferir_licencia=False)
    nueva_licencia_id = licencia.id if licencia else None
    nuevo_cliente = explicito or (derivado if licencia and licencia.id != orden.licencia_id else None) or orden.entidad_id
    if nuevo_cliente != orden.entidad_id:
        if tarifada_vinculada(db, orden) is not None:
            raise ErrorValidacion("No se puede cambiar el cliente: la orden respalda una tarifada (y su certificado).")
        if db.get(Entidad, nuevo_cliente) is None:
            raise ErrorValidacion("El cliente elegido no existe")
        if db.scalar(select(Pago.id).where(Pago.orden_id == orden.id).limit(1)) or \
                db.scalar(select(Presupuesto.id).where(Presupuesto.orden_id == orden.id).limit(1)):
            raise ErrorValidacion("No se puede cambiar el cliente: la orden ya tiene pagos o presupuestos vinculados. "
                                  "La licencia elegida pertenece a otro titular.")
    tiene_registros = db.scalar(select(Precinto.id).where(Precinto.orden_id == orden.id).limit(1)) or db.scalar(
        select(Asignacion.id).where((Asignacion.orden_id == orden.id) | (Asignacion.orden_fin_id == orden.id)).limit(1))
    if tiene_registros and (nueva_licencia_id, equipo_id) != (orden.licencia_id, orden.equipo_id):
        raise ErrorValidacion("No se puede cambiar la licencia ni el taxímetro: ya se registraron precintos o cambios "
                              "desde esta orden.")
    antes = {"entidad_id": orden.entidad_id, "licencia_id": orden.licencia_id, "vehiculo_id": orden.vehiculo_id,
             "equipo_id": orden.equipo_id}
    orden.entidad_id, orden.licencia_id, orden.vehiculo_id, orden.equipo_id = nuevo_cliente, nueva_licencia_id, vehiculo_id, equipo_id
    db.flush()
    auditoria.registrar(db, accion="orden.vincular", usuario=actor, entidad_tipo="orden", entidad_id=orden.id,
                        detalle={"antes": antes, "despues": {"entidad_id": nuevo_cliente, "licencia_id": nueva_licencia_id,
                                                             "vehiculo_id": vehiculo_id, "equipo_id": equipo_id}})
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
    if orden.items:
        raise ErrorValidacion("La orden ya tiene renglones: para no duplicar importes, el presupuesto solo se carga "
                              "en una orden vacía (quite los renglones o agregue lo que falte a mano).")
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
    historico = precinto_reemplazado_despues(db, orden)
    if historico is not None:
        # La orden respalda una tarifada y su precinto ya lo retiró un trabajo posterior (reparación, reinstalación):
        # se corrige el registro histórico de la orden, sin retirar ni reemplazar el precinto vigente del taxímetro.
        return precintos.corregir_historico(db, historico, numero, fecha, motivo, actor, orden_id=orden.id)
    motivo = limpiar(motivo) or ("Cambio de tarifa" if orden.tipo == TipoOrden.CAMBIO_TARIFA else "Cambio de precinto")
    return precintos.cambiar_precinto(db, orden.equipo, numero, fecha, motivo, actor, orden_id=orden.id)


def precinto_de_la_orden(db: Session, orden: OrdenTrabajo) -> Precinto | None:
    """Último precinto que esta orden registró en su taxímetro (si lo corrigió, el corregido)."""
    if not orden.equipo_id:
        return None
    return db.scalar(select(Precinto).where(Precinto.orden_id == orden.id, Precinto.equipo_id == orden.equipo_id)
                     .order_by(Precinto.id.desc()).limit(1))


def precinto_reemplazado_despues(db: Session, orden: OrdenTrabajo) -> Precinto | None:
    """Si la orden respalda una tarifada y su precinto ya no está vigente (lo retiró un trabajo posterior), ese
    precinto: registrar otro desde la orden es corregir el histórico. Las órdenes sin tarifada no cambian."""
    propio = precinto_de_la_orden(db, orden)
    if propio is None or propio.fecha_retiro is None:
        return None
    return propio if tarifada_vinculada(db, orden) is not None else None


def registrar_cambio_asignacion(db: Session, orden: OrdenTrabajo, *, vehiculo_id, equipo_id, fecha, actor: Usuario,
                                precinto_numero=None, motivo_excepcion=None, asignacion_id=None,
                                agregar: bool = False) -> Asignacion | None:
    _abierta(orden)
    if not orden.licencia_id:
        raise ErrorValidacion("La orden no tiene licencia asociada")
    asignacion_id = _id(asignacion_id)
    if not agregar and not asignacion_id:      # si la orden ya apunta a una unidad de la licencia, se opera sobre ella
        propias = [u for u in asignaciones.unidades_vigentes(db, orden.licencia_id)
                   if (orden.equipo_id and u.equipo_id == orden.equipo_id) or (orden.vehiculo_id and u.vehiculo_id == orden.vehiculo_id)]
        if len(propias) == 1:
            asignacion_id = propias[0].id
    nueva = asignaciones.cambiar(db, orden.licencia, vehiculo_id=_id(vehiculo_id), equipo_id=_id(equipo_id), fecha=fecha,
                                 actor=actor, orden_id=orden.id, precinto_numero=precinto_numero,
                                 motivo_excepcion=motivo_excepcion, asignacion_id=asignacion_id, agregar=agregar)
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
    if not orden.items:                      # orden vacía con un presupuesto aprobado: casi seguro falta cargarlo
        aprobado = db.scalar(select(Presupuesto).where(Presupuesto.orden_id == orden.id,
                                                       Presupuesto.estado == EstadoPresupuesto.APROBADO).limit(1))
        if aprobado:
            faltan.append(f"La orden no tiene renglones pero tiene el presupuesto aprobado {aprobado.numero} "
                          f"({_pesos(aprobado.total_centavos)}): cárguelo en la orden para que el importe sea el correcto.")
    return faltan


ESTADOS_CON_TARIFADA = (EstadoOrden.LISTO, EstadoOrden.ENTREGADO)   # únicos estados de una orden vinculada


def tarifada_vinculada(db: Session, orden: OrdenTrabajo) -> CampanaItem | None:
    """Renglón de campaña de tarifas que esta orden respalda (fuente de su precinto). Mientras exista, la orden no se
    cancela ni se elimina (también lo impide la base: triggers de la migración 0005) ni retrocede de «listo para
    entregar»."""
    return db.scalar(select(CampanaItem).where(CampanaItem.orden_id == orden.id))


def cambiar_estado(db: Session, orden: OrdenTrabajo, nuevo: str, actor: Usuario) -> OrdenTrabajo:
    if nuevo not in EstadoOrden.TODOS:
        raise ErrorValidacion("Estado inválido")
    if nuevo == orden.estado:
        raise ErrorValidacion("La orden ya está en ese estado")
    if (t := tarifada_vinculada(db, orden)) is not None:
        # Una orden que respalda una tarifada no se cancela ni retrocede: solo pasa entre «listo para entregar» y
        # «entregado». Para corregir el precinto, un administrador la reabre como «listo para entregar».
        if nuevo == EstadoOrden.CANCELADO:
            raise ErrorValidacion(f"La orden respalda la tarifada de «{t.campana.nombre}» (y su certificado): "
                                  "no se puede cancelar.")
        if nuevo not in ESTADOS_CON_TARIFADA:
            raise ErrorValidacion(f"La orden respalda la tarifada de «{t.campana.nombre}»: no puede volver a un estado "
                                  "anterior a «listo para entregar». Para corregir el precinto, un administrador la "
                                  "reabre como «listo para entregar».")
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


# ---------------------------------------------------------------- eliminación (solo administradores)
def _contar(db: Session, modelo, *condiciones) -> int:
    from sqlalchemy import func
    return db.scalar(select(func.count()).select_from(modelo).where(*condiciones)) or 0


def resumen_eliminacion(db: Session, orden: OrdenTrabajo) -> dict:
    """Qué pasaría al eliminar la orden (se muestra antes de confirmar) y qué lo impide."""
    activos = list(db.scalars(select(Pago).where(Pago.orden_id == orden.id, Pago.anulado.is_(False))))
    saldo = svc_pagos.saldo_orden(db, orden)
    r = {
        "renglones": len(orden.items), "total": orden.total_centavos,
        "repuestos": sum(i.cantidad for i in orden.items if i.tipo == TipoItem.PRODUCTO),
        "pagos_vigentes": len(activos), "monto_vigente": sum(p.monto_centavos for p in activos),
        "pagos_anulados": _contar(db, Pago, Pago.orden_id == orden.id, Pago.anulado.is_(True)),
        "adjuntos": len(adjuntos.listar(db, "orden", orden.id)),
        "precintos": _contar(db, Precinto, Precinto.orden_id == orden.id),
        "cambios": _contar(db, Asignacion, (Asignacion.orden_id == orden.id) | (Asignacion.orden_fin_id == orden.id)),
        "presupuestos": _contar(db, Presupuesto, Presupuesto.orden_id == orden.id),
        "compraventas": _contar(db, TransaccionEquipo, TransaccionEquipo.orden_id == orden.id),
        "movimientos": _contar(db, MovimientoInventario, MovimientoInventario.orden_id == orden.id),
        "saldo_pendiente": max(saldo["saldo"], 0), "cerrada": orden.cerrada, "bloqueos": [],
        "recepciones": _contar(db, Recepcion, Recepcion.orden_id == orden.id),
    }
    if t := tarifada_vinculada(db, orden):
        r["bloqueos"].append(f"La orden respalda la tarifada de «{t.campana.nombre}» y su certificado (es la fuente del "
                             "precinto): no se puede eliminar.")
    if activos:
        from app.core.dinero import formatear_pesos
        r["bloqueos"].append(f"La orden tiene {len(activos)} pago(s) vigente(s) por {formatear_pesos(r['monto_vigente'])}. "
                             "Eliminarla borraría plata cobrada: primero anule esos pagos desde la orden.")
    return r


def eliminar(db: Session, orden: OrdenTrabajo, actor: Usuario, devolver_stock: bool = False) -> list:
    """Elimina DEFINITIVAMENTE una orden (solo administradores). Devuelve los archivos a borrar del disco
    una vez confirmada la transacción (adjuntos.borrar_archivos).

    Se borra lo que es parte de la orden: renglones, pagos ya anulados y adjuntos.
    Se CONSERVA, sin orden asociada, lo que es historial real: precintos y cambios de licencia, movimientos de stock,
    compraventas y presupuestos. El registro de actividad guarda una copia de lo eliminado."""
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede eliminar órdenes de trabajo")
    resumen = resumen_eliminacion(db, orden)
    if resumen["bloqueos"]:
        raise ErrorValidacion(" ".join(resumen["bloqueos"]))
    oid, numero = orden.id, orden.numero
    anulados = [{"fecha": p.fecha.isoformat(), "monto_centavos": p.monto_centavos, "motivo": p.motivo_anulacion}
                for p in db.scalars(select(Pago).where(Pago.orden_id == oid, Pago.anulado.is_(True)))]
    copia = {"numero": numero, "estado": orden.estado, "tipo": orden.tipo, "cliente": orden.entidad.nombre_completo,
             "licencia": orden.licencia.numero if orden.licencia else None, "total_centavos": orden.total_centavos,
             "fecha_ingreso": orden.fecha_ingreso.isoformat(),
             "renglones": [{"descripcion": i.descripcion, "cantidad": i.cantidad, "precio_centavos": i.precio_unitario_centavos}
                           for i in orden.items], "pagos_anulados": anulados,
             "repuestos_devueltos_al_stock": bool(devolver_stock), "resumen": {k: v for k, v in resumen.items() if k != "bloqueos"}}
    if devolver_stock:
        for i in orden.items:
            if i.tipo == TipoItem.PRODUCTO and i.producto_id:
                inventario.mover(db, i.producto_id, TipoMovimiento.DEVOLUCION_ORDEN, i.cantidad, actor,
                                 motivo=f"Orden {numero} eliminada: repuestos devueltos")
    # el historial real se conserva, sin orden asociada
    from app.services.recepciones import desvincular_orden_eliminada
    desvincular_orden_eliminada(db, oid, numero, actor)        # la recepción vuelve a «lista para generar OT»
    db.execute(update(MovimientoInventario).where(MovimientoInventario.orden_id == oid).values(orden_id=None))
    db.execute(update(Precinto).where(Precinto.orden_id == oid).values(orden_id=None))
    db.execute(update(Asignacion).where(Asignacion.orden_id == oid).values(orden_id=None))
    db.execute(update(Asignacion).where(Asignacion.orden_fin_id == oid).values(orden_fin_id=None))
    db.execute(update(TransaccionEquipo).where(TransaccionEquipo.orden_id == oid).values(orden_id=None))
    db.execute(update(Presupuesto).where(Presupuesto.orden_id == oid).values(orden_id=None))
    # lo que es parte de la orden se borra
    db.execute(delete(Pago).where(Pago.orden_id == oid, Pago.anulado.is_(True)))
    archivos = adjuntos.eliminar_todos(db, "orden", oid)
    db.execute(delete(OrdenItem).where(OrdenItem.orden_id == oid))
    db.expire(orden)
    db.delete(orden)
    db.flush()
    auditoria.registrar(db, accion="orden.eliminar", usuario=actor, entidad_tipo="orden", entidad_id=oid, detalle=copia)
    return archivos
