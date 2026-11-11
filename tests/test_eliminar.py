"""Eliminación definitiva de órdenes y presupuestos (solo administradores)."""
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, text

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import (Adjunto, Asignacion, MovimientoInventario, OrdenItem, OrdenTrabajo, Pago, Precinto, Presupuesto,
                        PresupuestoItem, Producto, RegistroActividad, TransaccionEquipo)
from app.services import (adjuntos, asignaciones, entidades, equipos, inventario, licencias, ordenes, pagos, presupuestos,
                          propiedad, servicios, transacciones, vehiculos)
from tests.conftest import hacer_login, token_csrf

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 30
ANTES = date.today() - timedelta(days=30)


def cliente(db, n="Carlos"):
    return entidades.crear(db, {"nombre": n, "apellido": "Test"})


def producto(db, admin, stock="10"):
    return inventario.crear(db, {"codigo": "CAB", "nombre": "Cable", "costo": "1.000", "precio_venta": "2.500",
                                 "stock_inicial": stock, "stock_minimo": "1"}, admin)


def orden_con_repuestos(db, admin, cant="3"):
    p, c = producto(db, admin), cliente(db)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.agregar_item(db, o, {"tipo": "producto", "producto_id": p.id, "cantidad": cant}, admin)
    ordenes.agregar_item(db, o, {"tipo": "mano_obra", "descripcion": "Revisión", "precio": "5.000"}, admin)
    return o, p, c


def sin_referencias_rotas(db):
    db.flush()
    assert db.execute(text("PRAGMA foreign_key_check")).fetchall() == []


# ---------------------------------------------------------------- órdenes
def test_eliminar_orden_borra_renglones_y_deja_la_base_consistente(db, admin):
    o, p, _ = orden_con_repuestos(db, admin)
    oid = o.id
    ordenes.eliminar(db, o, admin)
    assert db.get(OrdenTrabajo, oid) is None
    assert db.scalar(select(func.count()).select_from(OrdenItem).where(OrdenItem.orden_id == oid)) == 0
    sin_referencias_rotas(db)


def test_devolver_stock_cierra_con_el_libro_de_movimientos(db, admin):
    o, p, _ = orden_con_repuestos(db, admin, "3")
    assert p.stock == 7
    ordenes.eliminar(db, o, admin, devolver_stock=True)
    db.refresh(p)
    assert p.stock == 10 and inventario.stock_segun_movimientos(db, p.id) == 10               # el libro sigue cerrando
    huerfanos = db.scalars(select(MovimientoInventario).where(MovimientoInventario.producto_id == p.id)).all()
    assert len(huerfanos) == 3 and all(m.orden_id is None for m in huerfanos)                # se conservan, sin orden


def test_sin_devolver_el_stock_queda_consumido_y_el_libro_tambien_cierra(db, admin):
    o, p, _ = orden_con_repuestos(db, admin, "3")
    ordenes.eliminar(db, o, admin, devolver_stock=False)
    db.refresh(p)
    assert p.stock == 7 and inventario.stock_segun_movimientos(db, p.id) == 7


def test_orden_entregada_tambien_se_puede_eliminar(db, admin):
    o, _, _ = orden_con_repuestos(db, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    oid = o.id
    ordenes.eliminar(db, o, admin)
    assert db.get(OrdenTrabajo, oid) is None


def test_solo_administradores(db, admin, operador):
    o, _, _ = orden_con_repuestos(db, admin)
    with pytest.raises(ErrorValidacion, match="Solo un administrador"):
        ordenes.eliminar(db, o, operador)
    assert db.get(OrdenTrabajo, o.id) is not None


def test_pagos_vigentes_bloquean_y_anulados_se_borran_con_la_orden(db, admin):
    o, _, _ = orden_con_repuestos(db, admin)
    pg = pagos.registrar(db, orden_id=o.id, monto="1.000", actor=admin)
    r = ordenes.resumen_eliminacion(db, o)
    assert r["pagos_vigentes"] == 1 and r["bloqueos"]
    with pytest.raises(ErrorValidacion, match="pago.*vigente"):
        ordenes.eliminar(db, o, admin)
    assert db.get(OrdenTrabajo, o.id) is not None and db.get(Pago, pg.id) is not None        # no se tocó nada
    pagos.anular(db, pg, "devuelto al cliente", admin)
    oid, pid = o.id, pg.id
    ordenes.eliminar(db, o, admin)
    assert db.get(OrdenTrabajo, oid) is None and db.get(Pago, pid) is None
    log = db.scalars(select(RegistroActividad).where(RegistroActividad.accion == "orden.eliminar")).one()
    assert log.detalle["pagos_anulados"][0]["monto_centavos"] == 100000 and log.detalle["pagos_anulados"][0]["motivo"] == "devuelto al cliente"
    sin_referencias_rotas(db)


def test_se_conserva_el_historial_tecnico_pero_sin_orden(db, admin):
    c = cliente(db)
    l = licencias.crear(db, {"numero": "10", "titular_id": c.id, "fecha_alta": "2020-01-01"})
    v, e = vehiculos.crear(db, {"patente": "AA111AA"}), equipos.crear(db, {"id_reloj": "1"})
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "instalacion"}, admin)
    ordenes.registrar_cambio_asignacion(db, o, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin, precinto_numero="P1")
    o2 = ordenes.crear(db, {"licencia_id": l.id, "tipo": "cambio_tarifa"}, admin)
    ordenes.registrar_cambio_precinto(db, o2, "P2", None, None, admin)
    ordenes.eliminar(db, o, admin)
    ordenes.eliminar(db, o2, admin)
    precintos = db.scalars(select(Precinto).where(Precinto.equipo_id == e.id)).all()
    assert {p.numero for p in precintos} == {"P1", "P2"} and all(p.orden_id is None for p in precintos)   # el precinto sigue
    asig = db.scalars(select(Asignacion).where(Asignacion.licencia_id == l.id)).all()
    assert asig and all(a.orden_id is None and a.orden_fin_id is None for a in asig)
    assert precintos[-1].numero in ("P1", "P2") and precintos_vigente_ok(db, e.id)
    sin_referencias_rotas(db)


def precintos_vigente_ok(db, equipo_id):
    return len(db.scalars(select(Precinto).where(Precinto.equipo_id == equipo_id, Precinto.fecha_retiro.is_(None))).all()) == 1


def test_presupuestos_y_compraventas_vinculados_quedan_sin_orden(db, admin):
    c, otro = cliente(db), cliente(db, "Beto")
    e = equipos.crear(db, {"id_reloj": "5"})
    propiedad.transferir(db, e, c.id, None, None)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "instalacion"}, admin)
    pr = presupuestos.crear(db, {"entidad_id": c.id, "orden_id": o.id}, admin)
    tx = transacciones.crear(db, {"tipo": "entre_taxistas", "equipo_id": e.id, "vendedor_id": c.id, "comprador_id": otro.id}, admin)
    tx.orden_id = o.id
    db.flush()
    ordenes.eliminar(db, o, admin)
    db.refresh(pr), db.refresh(tx)
    assert pr.orden_id is None and tx.orden_id is None and db.get(Presupuesto, pr.id) is not None
    sin_referencias_rotas(db)


def test_adjuntos_de_la_orden_se_borran_de_la_base_y_del_disco(db, admin, sistema):
    o, _, _ = orden_con_repuestos(db, admin)
    adj = adjuntos.guardar(db, "orden", o.id, "foto.png", PNG, admin)
    ruta = adjuntos.ruta_absoluta(adj)
    assert ruta.exists()
    archivos = ordenes.eliminar(db, o, admin)
    assert ruta.exists()                                  # todavía no: se borra después de confirmar la transacción
    adjuntos.borrar_archivos(archivos)
    assert not ruta.exists() and db.scalar(select(func.count()).select_from(Adjunto)) == 0


def test_si_falla_no_se_pierde_ni_el_archivo(db, admin, sistema):
    o, _, _ = orden_con_repuestos(db, admin)
    pagos.registrar(db, orden_id=o.id, monto="500", actor=admin)
    adj = adjuntos.guardar(db, "orden", o.id, "foto.png", PNG, admin)
    with pytest.raises(ErrorValidacion):
        ordenes.eliminar(db, o, admin)                    # bloqueada por el pago vigente
    assert adjuntos.ruta_absoluta(adj).exists()


def test_queda_constancia_en_el_registro_de_actividad(db, admin):
    o, _, c = orden_con_repuestos(db, admin)
    numero = o.numero
    ordenes.eliminar(db, o, admin)
    log = db.scalars(select(RegistroActividad).where(RegistroActividad.accion == "orden.eliminar")).one()
    assert log.usuario_nombre == "admin" and log.detalle["numero"] == numero and log.detalle["cliente"] == c.nombre_completo
    assert {r["descripcion"] for r in log.detalle["renglones"]} == {"Cable", "Revisión"} and log.detalle["total_centavos"] == 1250000


def test_el_numero_de_una_orden_eliminada_no_se_reutiliza(db, admin):
    c = cliente(db)
    o1 = ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico"}, admin)
    o2 = ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico"}, admin)
    ordenes.eliminar(db, o2, admin)
    o3 = ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico"}, admin)
    assert o3.numero.endswith("0003") and o1.numero.endswith("0001")                          # queda el hueco: no se pisan números


# ---------------------------------------------------------------- presupuestos
def presupuesto(db, admin):
    c = cliente(db)
    s = servicios.crear(db, {"nombre": "Cambio de tarifa", "precio": "20.000"}, admin)
    p = presupuestos.crear(db, {"entidad_id": c.id}, admin)
    presupuestos.agregar_item(db, p, {"tipo": "servicio", "servicio_id": s.id}, admin)
    return p, c


def test_eliminar_presupuesto(db, admin, operador):
    p, _ = presupuesto(db, admin)
    with pytest.raises(ErrorValidacion, match="Solo un administrador"):
        presupuestos.eliminar(db, p, operador)
    pid = p.id
    presupuestos.eliminar(db, p, admin)
    assert db.get(Presupuesto, pid) is None
    assert db.scalar(select(func.count()).select_from(PresupuestoItem).where(PresupuestoItem.presupuesto_id == pid)) == 0
    assert db.scalars(select(RegistroActividad).where(RegistroActividad.accion == "presupuesto.eliminar")).one().detalle["total_centavos"] == 2000000
    sin_referencias_rotas(db)


def test_presupuesto_con_sena_vigente_no_se_elimina_hasta_anularla(db, admin):
    p, _ = presupuesto(db, admin)
    sena = pagos.registrar(db, presupuesto_id=p.id, monto="5.000", tipo="sena", actor=admin)
    with pytest.raises(ErrorValidacion, match="vigente"):
        presupuestos.eliminar(db, p, admin)
    pagos.anular(db, sena, "se devolvió", admin)
    sid = sena.id
    presupuestos.eliminar(db, p, admin)
    assert db.get(Pago, sid) is None
    sin_referencias_rotas(db)


def test_eliminar_presupuesto_aprobado_no_toca_la_orden_que_ya_lo_cargo(db, admin):
    p, c = presupuesto(db, admin)
    presupuestos.cambiar_estado(db, p, "aprobado", admin)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.copiar_desde_presupuesto(db, o, p, admin)
    total = o.total_centavos
    presupuestos.eliminar(db, p, admin)
    db.refresh(o)
    assert o.total_centavos == total == 2000000 and len(o.items) == 1
    sin_referencias_rotas(db)


def test_adjuntos_del_presupuesto(db, admin, sistema):
    p, _ = presupuesto(db, admin)
    ruta = adjuntos.ruta_absoluta(adjuntos.guardar(db, "presupuesto", p.id, "x.png", PNG, admin))
    adjuntos.borrar_archivos(presupuestos.eliminar(db, p, admin))
    assert not ruta.exists()


# ---------------------------------------------------------------- pantallas
def entrar(client, usuario="admin"):
    assert hacer_login(client, usuario).status_code == 303
    return token_csrf(client)


def test_flujo_completo_por_pantalla_orden(client, admin, db, sistema):
    o, p, _ = orden_con_repuestos(db, admin)
    adj = adjuntos.guardar(db, "orden", o.id, "foto.png", PNG, admin)
    ruta, oid, numero, pid = adjuntos.ruta_absoluta(adj), o.id, o.numero, p.id
    db.commit()
    t = entrar(client)
    assert "Eliminar orden" in client.get(f"/ordenes/{oid}").text
    assert f"/ordenes/{oid}/eliminar" in client.get("/ordenes").text                       # botón en el listado
    conf = client.get(f"/ordenes/{oid}/eliminar").text
    assert "¿Está seguro" in conf and "no se puede deshacer" in conf and numero in conf
    assert "Sí, eliminar definitivamente" in conf and "No, volver" in conf and "Devolver al stock los 3 repuesto" in conf
    db.expire_all()
    assert db.get(OrdenTrabajo, oid) is not None                                             # mirar la pantalla no borra
    r = client.post(f"/ordenes/{oid}/eliminar", data={"csrf_token": t, "devolver_stock": "1"}, follow_redirects=True)
    assert "se eliminó definitivamente" in r.text and f'href="/ordenes/{oid}"' not in r.text          # ya no figura en el listado
    db.expire_all()
    assert db.get(OrdenTrabajo, oid) is None and db.get(Producto, pid).stock == 10 and not ruta.exists()
    assert client.get(f"/ordenes/{oid}").status_code == 404


def test_pantalla_con_pagos_vigentes_no_ofrece_eliminar(client, admin, db):
    o, _, _ = orden_con_repuestos(db, admin)
    pagos.registrar(db, orden_id=o.id, monto="1.000", actor=admin)
    db.commit()
    t = entrar(client)
    conf = client.get(f"/ordenes/{o.id}/eliminar").text
    assert "No se puede eliminar todavía" in conf and "Sí, eliminar definitivamente" not in conf
    r = client.post(f"/ordenes/{o.id}/eliminar", data={"csrf_token": t}, follow_redirects=True)           # forzando el POST
    assert "pago" in r.text and "vigente" in r.text
    db.expire_all()
    assert db.get(OrdenTrabajo, o.id) is not None


def test_el_operador_no_ve_ni_puede_eliminar(client, admin, operador, db):
    o, _, _ = orden_con_repuestos(db, admin)
    p, _ = presupuesto(db, admin)
    db.commit()
    t = entrar(client, "operador")
    for url in ("/ordenes", f"/ordenes/{o.id}", "/presupuestos", f"/presupuestos/{p.id}"):
        assert "/eliminar" not in client.get(url).text and "Eliminar" not in client.get(url).text, url
    for url in (f"/ordenes/{o.id}/eliminar", f"/presupuestos/{p.id}/eliminar"):
        assert client.get(url).status_code == 403
        assert client.post(url, data={"csrf_token": t}).status_code == 403
    db.expire_all()
    assert db.get(OrdenTrabajo, o.id) is not None and db.get(Presupuesto, p.id) is not None


def test_eliminar_exige_csrf_y_sesion(client, admin, db):
    o, _, _ = orden_con_repuestos(db, admin)
    db.commit()
    assert client.get(f"/ordenes/{o.id}/eliminar", follow_redirects=False).status_code == 303          # sin sesión
    entrar(client)
    assert client.post(f"/ordenes/{o.id}/eliminar", data={}).status_code == 403                         # sin token
    assert client.post(f"/ordenes/{o.id}/eliminar", data={"csrf_token": "falso"}).status_code == 403
    db.expire_all()
    assert db.get(OrdenTrabajo, o.id) is not None


def test_flujo_completo_por_pantalla_presupuesto(client, admin, db):
    p, _ = presupuesto(db, admin)
    pid, numero = p.id, p.numero
    db.commit()
    t = entrar(client)
    assert f"/presupuestos/{pid}/eliminar" in client.get("/presupuestos").text
    conf = client.get(f"/presupuestos/{pid}/eliminar").text
    assert "¿Está seguro" in conf and "no se puede deshacer" in conf and numero in conf
    r = client.post(f"/presupuestos/{pid}/eliminar", data={"csrf_token": t}, follow_redirects=True)
    assert "se eliminó definitivamente" in r.text
    db.expire_all()
    assert db.get(Presupuesto, pid) is None and client.get(f"/presupuestos/{pid}").status_code == 404


def test_dashboard_y_cobranzas_se_actualizan_tras_eliminar(client, admin, db):
    o, _, _ = orden_con_repuestos(db, admin)
    db.commit()
    t = entrar(client)
    assert "12.500,00" in client.get("/cobranzas").text
    client.post(f"/ordenes/{o.id}/eliminar", data={"csrf_token": t})
    assert "12.500,00" not in client.get("/cobranzas").text and "Todo cobrado" in client.get("/cobranzas").text
