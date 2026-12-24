"""Etapa 5: servicios, inventario, órdenes, presupuestos, pagos y adjuntos."""
import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core import db as dbmod
from app.core.dinero import calcular_iva_desde_neto
from app.core.errores import ErrorValidacion
from app.models import (Adjunto, MovimientoInventario, OrdenItem, Pago, Precinto)
from app.models.constantes import TipoOrden
from app.services import (adjuntos, asignaciones, entidades, equipos, inventario, licencias, ordenes, pagos,
                          presupuestos, servicios, vehiculos)

HOY = date.today()
AYER = HOY - timedelta(days=1)


def cliente(db, n="Ana"):
    return entidades.crear(db, {"nombre": n, "apellido": "Test"})


def servicio(db, admin, nombre="Cambio de tarifa", precio="20.000"):
    return servicios.crear(db, {"nombre": nombre, "precio": precio, "vigente_desde": (HOY - timedelta(days=30)).isoformat()}, admin)


def producto(db, admin, codigo="CAB-1", stock="10", costo="1.000", precio="2.500", minimo="2"):
    return inventario.crear(db, {"codigo": codigo, "nombre": f"Cable {codigo}", "costo": costo, "precio_venta": precio,
                                 "stock_inicial": stock, "stock_minimo": minimo}, admin)


def orden(db, admin, cli=None, tipo="reparacion", **extra):
    cli = cli or cliente(db)
    return ordenes.crear(db, {"entidad_id": cli.id, "tipo": tipo, **extra}, admin)


def item_serv(s, **extra):
    return {"tipo": "servicio", "servicio_id": s.id, "cantidad": "1", **extra}


def item_prod(p, cantidad="1", **extra):
    return {"tipo": "producto", "producto_id": p.id, "cantidad": cantidad, **extra}


# ---------------------------------------------------------------- servicios y tarifario
def test_cambiar_precio_conserva_historial_y_no_altera_ordenes_cargadas(db, admin):
    s = servicio(db, admin)
    o = orden(db, admin)
    ordenes.agregar_item(db, o, item_serv(s), admin)
    servicios.cambiar_precio(db, s, "25.000", HOY, admin)
    assert servicios.precio_vigente(db, s.id).precio_centavos == 2500000
    assert o.items[0].precio_unitario_centavos == 2000000 and o.total_centavos == 2000000      # la orden NO cambió
    o2 = orden(db, admin)
    ordenes.agregar_item(db, o2, item_serv(s), admin)
    assert o2.total_centavos == 2500000
    assert len(s.precios) == 2 and s.precios[1].vigente_hasta == HOY                          # historial de precios


def test_precio_a_una_fecha_pasada_y_validaciones(db, admin):
    s = servicio(db, admin)
    servicios.cambiar_precio(db, s, "30.000", HOY, admin)
    assert servicios.precio_vigente(db, s.id, AYER).precio_centavos == 2000000
    assert servicios.precio_vigente(db, s.id, HOY - timedelta(days=60)) is None          # antes de existir el servicio
    with pytest.raises(ErrorValidacion, match="igual al vigente"):
        servicios.cambiar_precio(db, s, "30.000", HOY, admin)
    with pytest.raises(ErrorValidacion, match="anterior"):
        servicios.cambiar_precio(db, s, "40.000", AYER - timedelta(days=5), admin)
    with pytest.raises(ErrorValidacion, match="Ya existe"):
        servicio(db, admin)
    with pytest.raises(ErrorValidacion):
        servicios.crear(db, {"nombre": "X", "precio": "-1"}, admin)


# ---------------------------------------------------------------- inventario
def test_stock_inicial_entradas_y_ajustes_forman_el_libro(db, admin):
    p = producto(db, admin)
    assert p.stock == 10 and inventario.stock_segun_movimientos(db, p.id) == 10
    inventario.registrar_movimiento(db, p, {"tipo": "entrada", "cantidad": "5", "costo": "1.200"}, admin)
    assert p.stock == 15 and p.costo_centavos == 120000
    inventario.registrar_movimiento(db, p, {"tipo": "ajuste_negativo", "cantidad": "3", "motivo": "rotura"}, admin)
    assert p.stock == 12 and inventario.stock_segun_movimientos(db, p.id) == 12
    assert [m.stock_resultante for m in reversed(inventario.movimientos(db, p.id))] == [10, 15, 12]


def test_stock_nunca_negativo_y_ajuste_exige_motivo(db, admin):
    p = producto(db, admin, stock="2")
    with pytest.raises(ErrorValidacion, match="Stock insuficiente"):
        inventario.registrar_movimiento(db, p, {"tipo": "ajuste_negativo", "cantidad": "3", "motivo": "x"}, admin)
    with pytest.raises(ErrorValidacion, match="motivo"):
        inventario.registrar_movimiento(db, p, {"tipo": "ajuste_positivo", "cantidad": "1"}, admin)
    assert p.stock == 2 and inventario.stock_segun_movimientos(db, p.id) == 2


def test_codigo_unico_y_bajo_stock(db, admin):
    producto(db, admin, "A-1", stock="1", minimo="2")
    producto(db, admin, "B-2", stock="9", minimo="2")
    with pytest.raises(ErrorValidacion, match="Ya existe"):
        producto(db, admin, "a-1")
    assert inventario.cuantos_bajo_minimo(db) == 1
    assert [p.codigo for p in inventario.listar(db, bajo_stock=True).items] == ["A-1"]


def test_consumo_concurrente_no_deja_stock_negativo(sistema, admin):
    with dbmod.session_scope() as s:
        pid = producto(s, admin, stock="5").id
    fabrica = dbmod.get_sessionmaker()
    exitos, fallos = [], []

    def consumir():
        with fabrica() as s:
            try:
                inventario.mover(s, pid, "consumo_orden", 1, None)
                s.commit()
                exitos.append(1)
            except ErrorValidacion:
                s.rollback()
                fallos.append(1)

    hilos = [threading.Thread(target=consumir) for _ in range(9)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    with fabrica() as s:
        from app.models import Producto
        assert s.get(Producto, pid).stock == 0 and len(exitos) == 5 and len(fallos) == 4
        assert inventario.stock_segun_movimientos(s, pid) == 0


# ---------------------------------------------------------------- órdenes
def test_numeracion_y_estado_inicial(db, admin):
    o1, o2 = orden(db, admin), orden(db, admin)
    assert o1.numero == f"OT-{HOY.year}-0001" and o2.numero == f"OT-{HOY.year}-0002"
    assert o1.estado == "ingresado" and o1.fecha_ingreso == HOY and o1.tecnico_id == admin.id


def test_orden_toma_cliente_y_equipos_de_la_licencia(db, admin):
    t = cliente(db)
    l = licencias.crear(db, {"numero": "10", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v, e = vehiculos.crear(db, {"patente": "AA111AA"}), equipos.crear(db, {"id_reloj": "1"})
    asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=AYER, actor=admin, precinto_numero="1")
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "diagnostico"}, admin)
    assert (o.entidad_id, o.vehiculo_id, o.equipo_id) == (t.id, v.id, e.id)
    with pytest.raises(ErrorValidacion, match="tipo de trabajo"):
        ordenes.crear(db, {"entidad_id": t.id, "tipo": "x"}, admin)
    with pytest.raises(ErrorValidacion, match="cliente"):
        ordenes.crear(db, {"tipo": "diagnostico"}, admin)


def test_repuestos_descuentan_stock_y_se_devuelven_al_quitarlos(db, admin):
    p, o = producto(db, admin), orden(db, admin)
    it = ordenes.agregar_item(db, o, item_prod(p, "3"), admin)
    assert p.stock == 7 and o.total_centavos == 3 * 250000 and it.costo_unitario_centavos == 100000
    mov = db.scalars(select(MovimientoInventario).where(MovimientoInventario.orden_id == o.id)).one()
    assert mov.cantidad == -3 and mov.tipo == "consumo_orden"
    ordenes.quitar_item(db, o, it.id, admin)
    assert p.stock == 10 and o.total_centavos == 0 and inventario.stock_segun_movimientos(db, p.id) == 10


def test_sin_stock_no_se_agrega_el_renglon(db, admin):
    p, o = producto(db, admin, stock="1"), orden(db, admin)
    with pytest.raises(ErrorValidacion, match="Stock insuficiente"):
        ordenes.agregar_item(db, o, item_prod(p, "2"), admin)
    db.rollback()


def test_mano_de_obra_y_validaciones_de_renglones(db, admin):
    o = orden(db, admin)
    ordenes.agregar_item(db, o, {"tipo": "mano_obra", "descripcion": "Revisión de cableado", "cantidad": "2", "precio": "7.500,50"}, admin)
    assert o.total_centavos == 2 * 750050
    for malo, msg in (({"tipo": "mano_obra", "descripcion": "", "precio": "1"}, "descripción"),
                      ({"tipo": "mano_obra", "descripcion": "x"}, "importe"),
                      ({"tipo": "mano_obra", "descripcion": "x", "precio": "1", "cantidad": "0"}, "mayor que cero"),
                      ({"tipo": "mano_obra", "descripcion": "x", "precio": "1", "cantidad": "a"}, "entero"),
                      ({"tipo": "servicio", "servicio_id": 999}, "catálogo"), ({"tipo": "zzz"}, "tipo de renglón")):
        with pytest.raises(ErrorValidacion, match=msg):
            ordenes.agregar_item(db, o, malo, admin)


def test_orden_cerrada_queda_bloqueada_y_conserva_importes(db, admin, operador):
    s, p = servicio(db, admin), producto(db, admin)
    o = orden(db, admin)
    ordenes.agregar_item(db, o, item_serv(s), admin)
    ordenes.agregar_item(db, o, item_prod(p, "2"), admin)
    total = o.total_centavos
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.cerrada and o.cerrada_en and o.fecha_fin == HOY
    for accion in (lambda: ordenes.agregar_item(db, o, item_serv(s), admin),
                   lambda: ordenes.quitar_item(db, o, o.items[0].id, admin),
                   lambda: ordenes.actualizar(db, o, {}, admin)):
        with pytest.raises(ErrorValidacion, match="no se puede modificar"):
            accion()
    servicios.cambiar_precio(db, s, "99.999", HOY, admin)
    productos = db.get(type(p), p.id)
    productos.precio_venta_centavos = 9999999
    assert o.total_centavos == total == sum(i.subtotal_centavos for i in o.items)           # importes originales
    with pytest.raises(ErrorValidacion, match="administrador"):
        ordenes.cambiar_estado(db, o, "en_reparacion", operador)
    ordenes.cambiar_estado(db, o, "en_reparacion", admin)                                    # el admin puede reabrir
    assert not o.cerrada and o.cerrada_en is None


def test_cancelar_exige_sin_pagos(db, admin):
    o = orden(db, admin)
    ordenes.agregar_item(db, o, {"tipo": "otro", "descripcion": "x", "precio": "100"}, admin)
    pago = pagos.registrar(db, orden_id=o.id, monto="50", actor=admin)
    with pytest.raises(ErrorValidacion, match="pagos registrados"):
        ordenes.cambiar_estado(db, o, "cancelado", admin)
    pagos.anular(db, pago, "devuelto al cliente", admin)
    ordenes.cambiar_estado(db, o, "cancelado", admin)
    assert o.estado == "cancelado"
    with pytest.raises(ErrorValidacion, match="cancelada"):
        pagos.registrar(db, orden_id=o.id, monto="10", actor=admin)


@pytest.mark.parametrize("tipo", ["reparacion", "diagnostico", "instalacion"])
def test_se_entrega_sin_precinto_ni_asignacion_ni_otros_datos(db, admin, tipo):
    o = ordenes.crear(db, {"entidad_id": cliente(db).id, "tipo": tipo}, admin)        # alta mínima: cliente y tipo
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (None, None, None)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.cerrada and o.fecha_fin == HOY


def test_solo_hay_tres_tipos_de_orden(db, admin):
    c = cliente(db)
    assert set(TipoOrden.TODOS) == {"reparacion", "diagnostico", "instalacion"} == set(TipoOrden.NOMBRES)
    for viejo in (*TipoOrden.HISTORICOS, "", None, "x"):
        with pytest.raises(ErrorValidacion, match="tipo de trabajo"):
            ordenes.crear(db, {"entidad_id": c.id, "tipo": viejo}, admin)


def test_las_ordenes_viejas_conservan_su_tipo(db, admin):
    o = orden(db, admin)
    assert set(ordenes.tipos_para_filtrar(db)) == set(TipoOrden.TODOS)
    for viejo in TipoOrden.HISTORICOS:                                               # la base los sigue aceptando
        o.tipo = viejo
        db.flush()
    o.tipo = "cambio_tarifa"
    ordenes.actualizar(db, o, {"observaciones": "x"}, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.tipo == "cambio_tarifa" and o.tipo_legible == "Cambio tarifa"
    assert ordenes.tipos_para_filtrar(db)["cambio_tarifa"] == "Cambio tarifa"
    assert ordenes.listar(db, tipo="cambio_tarifa").items == [o]


def test_la_orden_exige_cliente(db, admin):
    with pytest.raises(ErrorValidacion, match="Elija el cliente"):
        ordenes.crear(db, {"tipo": "reparacion"}, admin)


def test_precinto_y_asignacion_opcionales_desde_la_orden(db, admin):
    t = cliente(db)
    l = licencias.crear(db, {"numero": "7", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v, e = vehiculos.crear(db, {"patente": "BB222BB"}), equipos.crear(db, {"id_reloj": "2"})
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "instalacion"}, admin)
    nueva = ordenes.registrar_cambio_asignacion(db, o, vehiculo_id=v.id, equipo_id=e.id, fecha=None, actor=admin)
    assert nueva.orden_id == o.id and o.equipo_id == e.id
    assert db.scalar(select(Precinto).where(Precinto.equipo_id == e.id)) is None
    p = ordenes.registrar_cambio_precinto(db, o, "900", admin)
    assert p.orden_id == o.id and p.motivo == f"Orden {o.numero}"
    ordenes.registrar_cambio_asignacion(db, o, vehiculo_id=None, equipo_id=None, fecha=None, actor=admin)   # desinstalar
    assert asignaciones.unidades_vigentes(db, l.id) == []
    ordenes.cambiar_estado(db, o, "entregado", admin)


def test_listado_de_ordenes_filtra(db, admin):
    a, b = cliente(db, "Ana"), cliente(db, "Beto")
    o1, o2 = orden(db, admin, a), orden(db, admin, b, "diagnostico")
    ordenes.cambiar_estado(db, o2, "cancelado", admin)
    assert ordenes.listar(db, abiertas=True).items == [o1]
    assert ordenes.listar(db, "beto").items == [o2] and ordenes.listar(db, o1.numero).items == [o1]
    assert ordenes.listar(db, tipo="diagnostico").total == 1 and ordenes.listar(db, entidad_id=a.id).total == 1


# ---------------------------------------------------------------- presupuestos
def test_totales_en_los_tres_modos():
    from app.services.presupuestos import calcular_totales
    assert calcular_totales(100000, "final", 2100, 0, 0) == {"subtotal": 100000, "neto": None, "iva": None, "total": 100000}
    assert calcular_totales(100000, "neto_mas_iva", 2100, 0, 0) == {"subtotal": 100000, "neto": 100000, "iva": 21000, "total": 121000}
    d = calcular_totales(121000, "final_discriminado", 2100, 0, 0)
    assert (d["neto"], d["iva"], d["total"]) == (100000, 21000, 121000)
    # descuentos y bonificaciones se restan ANTES del IVA
    t = calcular_totales(100000, "neto_mas_iva", 2100, 10000, 5000)
    assert (t["neto"], t["iva"], t["total"]) == (85000, 17850, 102850)
    assert calcular_totales(100000, "neto_mas_iva", 0, 0, 0)["iva"] == 0           # exento / alícuota configurable
    with pytest.raises(ErrorValidacion, match="superan"):
        calcular_totales(1000, "final", 2100, 800, 300)
    assert calcular_totales(1000, "final", 2100, 800, 300, estricto=False)["total"] == 0


def test_presupuesto_con_renglones_iva_y_numeracion(db, admin):
    s, p, c = servicio(db, admin), producto(db, admin), cliente(db)
    pr = presupuestos.crear(db, {"entidad_id": c.id, "modo_precio": "neto_mas_iva", "alicuota": "21", "descuento": "1.000"}, admin)
    assert pr.numero == f"PR-{HOY.year}-0001" and pr.estado == "borrador" and pr.validez_hasta == HOY + timedelta(days=15)
    presupuestos.agregar_item(db, pr, item_serv(s), admin)                       # 20.000
    presupuestos.agregar_item(db, pr, item_prod(p, "2"), admin)                  # 2 x 2.500
    assert p.stock == 10                                                         # un presupuesto NO consume stock
    assert pr.subtotal_centavos == 2500000 and pr.neto_centavos == 2400000
    assert pr.iva_centavos == calcular_iva_desde_neto(2400000, 2100).iva and pr.total_centavos == 2400000 + 504000
    presupuestos.actualizar(db, pr, {"modo_precio": "final", "descuento": "0"}, admin)
    assert pr.total_centavos == 2500000 and pr.neto_centavos is None and pr.iva_centavos is None   # precio final sin desglose
    assert presupuestos.crear(db, {"entidad_id": c.id}, admin).numero == f"PR-{HOY.year}-0002"


def test_ciclo_de_estados_del_presupuesto(db, admin, operador):
    s, c = servicio(db, admin), cliente(db)
    pr = presupuestos.crear(db, {"entidad_id": c.id}, admin)
    with pytest.raises(ErrorValidacion, match="sin renglones|no tiene renglones"):
        presupuestos.cambiar_estado(db, pr, "enviado", admin)
    presupuestos.actualizar(db, pr, {"descuento": "999.999"}, admin)
    presupuestos.agregar_item(db, pr, item_serv(s), admin)
    with pytest.raises(ErrorValidacion, match="superan el subtotal"):
        presupuestos.cambiar_estado(db, pr, "enviado", admin)
    presupuestos.actualizar(db, pr, {"descuento": "0"}, admin)
    presupuestos.cambiar_estado(db, pr, "enviado", admin)
    presupuestos.cambiar_estado(db, pr, "aprobado", admin)
    with pytest.raises(ErrorValidacion, match="ya no se puede modificar"):
        presupuestos.agregar_item(db, pr, item_serv(s), admin)
    with pytest.raises(ErrorValidacion, match="administrador"):
        presupuestos.cambiar_estado(db, pr, "borrador", operador)
    presupuestos.cambiar_estado(db, pr, "borrador", admin)


def test_presupuesto_aprobado_se_carga_en_la_orden_con_sus_precios(db, admin):
    s, p, c = servicio(db, admin), producto(db, admin), cliente(db)
    pr = presupuestos.crear(db, {"entidad_id": c.id}, admin)
    presupuestos.agregar_item(db, pr, item_serv(s, precio="18.000"), admin)       # precio negociado
    presupuestos.agregar_item(db, pr, item_prod(p, "2"), admin)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    with pytest.raises(ErrorValidacion, match="aprobados"):
        ordenes.copiar_desde_presupuesto(db, o, pr, admin)
    presupuestos.cambiar_estado(db, pr, "aprobado", admin)
    assert ordenes.copiar_desde_presupuesto(db, o, pr, admin) == 2
    assert o.total_centavos == 1800000 + 500000 and p.stock == 8 and pr.orden_id == o.id
    otra = ordenes.crear(db, {"entidad_id": cliente(db, "Otro").id, "tipo": "reparacion"}, admin)
    with pytest.raises(ErrorValidacion, match="otro cliente|ya está vinculado"):
        ordenes.copiar_desde_presupuesto(db, otra, pr, admin)


# ---------------------------------------------------------------- pagos y saldos
def orden_con_total(db, admin, total="100.000"):
    o = orden(db, admin)
    ordenes.agregar_item(db, o, {"tipo": "otro", "descripcion": "Trabajo", "precio": total}, admin)
    return o


def test_pagos_parciales_senas_y_saldo(db, admin):
    o = orden_con_total(db, admin)
    p1 = pagos.registrar(db, orden_id=o.id, monto="30.000", tipo="sena", actor=admin)
    pagos.registrar(db, orden_id=o.id, monto="20.000,50", forma_pago="transferencia", actor=admin)
    s = pagos.saldo_orden(db, o)
    assert s == {"total": 10000000, "pagado": 5000050, "saldo": 4999950} and p1.tipo == "sena"
    final = pagos.registrar(db, orden_id=o.id, monto="49.999,50", actor=admin)
    assert final.tipo == "saldo" and pagos.saldo_orden(db, o)["saldo"] == 0
    assert pagos.pendientes(db) == []


def test_pago_no_puede_superar_el_saldo_ni_ser_invalido(db, admin):
    o = orden_con_total(db, admin, "1.000")
    with pytest.raises(ErrorValidacion, match="supera el saldo"):
        pagos.registrar(db, orden_id=o.id, monto="1.000,01", actor=admin)
    with pytest.raises(ErrorValidacion, match="saldo exacto"):
        pagos.registrar(db, orden_id=o.id, monto="500", tipo="saldo", actor=admin)
    for monto in ("0", "", "-5"):
        with pytest.raises(ErrorValidacion):
            pagos.registrar(db, orden_id=o.id, monto=monto, actor=admin)
    with pytest.raises(ErrorValidacion, match="futura"):
        pagos.registrar(db, orden_id=o.id, monto="1", fecha=HOY + timedelta(days=1), actor=admin)
    with pytest.raises(ErrorValidacion, match="orden o a un presupuesto"):
        pagos.registrar(db, monto="1", actor=admin)


def test_anular_pago_conserva_el_rastro_y_recalcula_saldo(db, admin, operador):
    o = orden_con_total(db, admin)
    pg = pagos.registrar(db, orden_id=o.id, monto="40.000", actor=admin)
    with pytest.raises(ErrorValidacion, match="administrador"):
        pagos.anular(db, pg, "error", operador)
    with pytest.raises(ErrorValidacion, match="motivo"):
        pagos.anular(db, pg, " ", admin)
    pagos.anular(db, pg, "se cargó dos veces", admin)
    assert pagos.saldo_orden(db, o)["saldo"] == 10000000
    assert db.get(Pago, pg.id).anulado and db.get(Pago, pg.id).motivo_anulacion == "se cargó dos veces"   # no se borra
    with pytest.raises(ErrorValidacion, match="ya está anulado"):
        pagos.anular(db, pg, "x", admin)


def test_sena_en_presupuesto_cuenta_para_la_orden_vinculada_sin_duplicarse(db, admin):
    s, c = servicio(db, admin, precio="100.000"), cliente(db)
    pr = presupuestos.crear(db, {"entidad_id": c.id}, admin)
    presupuestos.agregar_item(db, pr, item_serv(s), admin)
    pagos.registrar(db, presupuesto_id=pr.id, monto="25.000", tipo="sena", actor=admin)
    assert pagos.saldo_presupuesto(db, pr)["saldo"] == 7500000
    presupuestos.cambiar_estado(db, pr, "aprobado", admin)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.copiar_desde_presupuesto(db, o, pr, admin)
    assert pagos.saldo_orden(db, o) == {"total": 10000000, "pagado": 2500000, "saldo": 7500000}
    with pytest.raises(ErrorValidacion, match="vinculado a una orden"):
        pagos.registrar(db, presupuesto_id=pr.id, monto="1", actor=admin)
    pagos.registrar(db, orden_id=o.id, monto="75.000", actor=admin)
    assert pagos.saldo_orden(db, o)["saldo"] == 0 and len(pagos.pagos_de_orden(db, o.id)) == 2


def test_saldos_pendientes_por_cliente(db, admin):
    a, b = cliente(db, "Ana"), cliente(db, "Beto")
    o1 = ordenes.crear(db, {"entidad_id": a.id, "tipo": "reparacion"}, admin)
    o2 = ordenes.crear(db, {"entidad_id": a.id, "tipo": "reparacion"}, admin)
    o3 = ordenes.crear(db, {"entidad_id": b.id, "tipo": "reparacion"}, admin)
    for o, total in ((o1, "10.000"), (o2, "5.000"), (o3, "8.000")):
        ordenes.agregar_item(db, o, {"tipo": "otro", "descripcion": "x", "precio": total}, admin)
    pagos.registrar(db, orden_id=o1.id, monto="4.000", actor=admin)
    deuda = {d["entidad"].id: d["saldo"] for d in pagos.deuda_por_cliente(db)}
    assert deuda == {a.id: 600000 + 500000, b.id: 800000}
    assert [f["orden"].id for f in pagos.pendientes(db, a.id)] == [o1.id, o2.id]


# ---------------------------------------------------------------- adjuntos
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def test_adjuntar_foto_guardar_y_eliminar(db, admin, sistema):
    o = orden(db, admin)
    adj = adjuntos.guardar(db, "orden", o.id, "../../foto cliente.PNG", PNG, admin)
    ruta = adjuntos.ruta_absoluta(adj)
    assert ruta.read_bytes() == PNG and adj.categoria == "foto" and adj.nombre_original == "foto cliente.PNG"
    assert sistema.uploads in ruta.parents and adj.ruta_relativa.startswith(f"orden/{o.id}/")
    assert len(adj.sha256) == 64 and adjuntos.listar(db, "orden", o.id) == [adj]
    adjuntos.eliminar(db, adj, admin)
    assert not ruta.exists() and adjuntos.listar(db, "orden", o.id) == []


def test_adjuntos_validaciones(db, admin):
    o = orden(db, admin)
    for nombre, contenido, msg in (("virus.exe", b"MZ", "no permitido"), ("a.png", b"no es png", "no corresponde"),
                                   ("a.png", b"", "vacío"), ("a.pdf", b"x" * 10, "no corresponde")):
        with pytest.raises(ErrorValidacion, match=msg):
            adjuntos.guardar(db, "orden", o.id, nombre, contenido, admin)
    with pytest.raises(ErrorValidacion, match="no existe"):
        adjuntos.guardar(db, "orden", 9999, "a.png", PNG, admin)
    with pytest.raises(ErrorValidacion, match="no existe"):
        adjuntos.guardar(db, "otra_cosa", o.id, "a.png", PNG, admin)
    assert adjuntos.guardar(db, "orden", o.id, "inf.pdf", b"%PDF-1.4 x", admin).categoria == "documento"


def test_ruta_de_adjunto_no_sale_de_uploads(db, admin):
    adj = Adjunto(entidad_tipo="orden", entidad_id=1, nombre_original="x", ruta_relativa="../database/sermar.db")
    with pytest.raises(ErrorValidacion, match="inválida"):
        adjuntos.ruta_absoluta(adj)
