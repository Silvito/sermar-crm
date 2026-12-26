"""Cobranzas con el trabajo y los días de deuda (0.10.0). Datos ficticios."""
import re
from datetime import date, timedelta

from app.services import entidades, ordenes, pagos
from tests.conftest import hacer_login

HOY = date.today()


def crear(db, admin, nombre, precio="10.000", hace=None, trabajo=None, entidad=None, ingreso=None):
    """hace = días desde que se terminó (None: sigue abierta)."""
    c = entidad or entidades.crear(db, {"nombre": nombre, "apellido": "Ficticia"})
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    if trabajo:
        ordenes.actualizar(db, o, {"trabajo_realizado": trabajo}, admin)
    ordenes.agregar_item(db, o, {"tipo": "mano_obra", "descripcion": f"Renglón {nombre}", "precio": precio}, admin)
    o.fecha_ingreso = HOY - timedelta(days=ingreso if ingreso is not None else (hace or 0) + 2)
    if hace is not None:
        ordenes.cambiar_estado(db, o, "entregado", admin)
        o.fecha_fin = HOY - timedelta(days=hace)
    db.flush()
    return o


def test_dias_desde_que_se_termino_y_lo_mas_viejo_primero(db, admin):
    nueva = crear(db, admin, "Nueva", hace=0)
    abierta = crear(db, admin, "Abierta", ingreso=300)
    vieja = crear(db, admin, "Vieja", hace=23)
    ordenes.cambiar_estado(db, crear(db, admin, "Cancelada"), "cancelado", admin)
    pagada = crear(db, admin, "Pagada", hace=50)
    pagos.registrar(db, orden_id=pagada.id, monto="10.000", forma_pago="efectivo", actor=admin)
    pagos.registrar(db, orden_id=vieja.id, monto="4.000", forma_pago="efectivo", actor=admin)
    filas = pagos.pendientes(db)
    assert [(f["orden"].id, f["dias"], f["saldo"]) for f in filas] == [
        (vieja.id, 23, 600000), (nueva.id, 0, 1000000), (abierta.id, None, 1000000)]       # abierta: todavía sin terminar
    ordenes.cambiar_estado(db, vieja, "en_reparacion", admin)                              # reabierta: deja de contar
    assert [f["orden"].id for f in pagos.pendientes(db)] == [nueva.id, abierta.id, vieja.id]
    assert all(f["dias"] is None for f in pagos.pendientes(db)[1:])


def test_que_trabajo_fue(db, admin):
    escrito = crear(db, admin, "A", hace=3, trabajo="Cambio de tarifa\n y precinto")
    sin_escribir = crear(db, admin, "B", hace=2)
    assert [f["trabajo"] for f in pagos.pendientes(db)] == ["Cambio de tarifa y precinto", "Renglón B"]
    assert escrito.trabajo_realizado == "Cambio de tarifa\n y precinto" and sin_escribir.trabajo_realizado is None


def test_total_por_cliente_con_la_deuda_mas_vieja(db, admin):
    primera = crear(db, admin, "Ana", hace=5)
    crear(db, admin, "Ana", hace=40, entidad=primera.entidad)
    crear(db, admin, "Ana", entidad=primera.entidad, ingreso=90)
    crear(db, admin, "Beto", precio="90.000")
    assert [(c["entidad"].nombre, c["ordenes"], c["saldo"], c["dias"]) for c in pagos.deuda_por_cliente(db)] == [
        ("Beto", 1, 9000000, None), ("Ana", 3, 3000000, 40)]


def test_pantalla(client, admin, db):
    hacer_login(client)
    assert "Todo cobrado" in client.get("/cobranzas").text
    o = crear(db, admin, "Vieja", hace=23, trabajo="Cambio de tarifa <b>x</b>")
    crear(db, admin, "Ayer", hace=1, trabajo="largo " * 60)
    crear(db, admin, "Hoy", hace=0)
    crear(db, admin, "Abierta")
    db.commit()
    html = client.get("/cobranzas").text
    tabla = re.search(r"Quién debe.*?</table>", html, re.S)[0]
    filas = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", f)) for f in tabla.split("<tr>")[2:]]
    assert "Vieja" in filas[0] and "hace 23 días" in filas[0] and f"{HOY - timedelta(days=23):%d/%m/%Y}" in filas[0]
    assert "pagó" not in filas[0] and "Cambio de tarifa &lt;b&gt;x&lt;/b&gt;" in filas[0] and "$ 10.000,00" in filas[0]
    assert "hace 1 día " in filas[1] and "largo..." in filas[1] and len(filas[1]) < 320
    assert " hoy " in filas[2] and "orden abierta" in filas[3] and "Ingresado" in filas[3]
    assert f'href="/ordenes/{o.id}#pago"' in tabla and 'id="pago"' in client.get(f"/ordenes/{o.id}").text
    pagos.registrar(db, orden_id=o.id, monto="4.000", forma_pago="efectivo", actor=admin)
    db.commit()
    assert re.search(r"<strong>\$ 6.000,00</strong>.*?pagó \$ 4.000,00.*?de \$ 10.000,00", client.get("/cobranzas").text, re.S)


def test_ordena_por_cuando_se_termino_y_no_por_el_ingreso(db, admin):
    tarde = crear(db, admin, "Tarde", hace=5, ingreso=200)          # ingresó antes, se terminó después
    antes = crear(db, admin, "Antes", hace=30, ingreso=31)
    assert [f["orden"].id for f in pagos.pendientes(db)] == [antes.id, tarde.id]


def test_casos_raros_de_fecha_y_trabajo(client, admin, db):
    futura = crear(db, admin, "Futura", hace=-3)                    # el reloj de la PC se atrasó
    crear(db, admin, "Abierta", ingreso=400)
    sin_fecha = crear(db, admin, "Sinfecha", hace=9)
    sin_fecha.fecha_fin = None                                      # no se inventa: no cuenta desde el ingreso
    sin_nada = crear(db, admin, "Tipo", hace=1)
    sin_nada.items[0].descripcion = ""
    db.commit()
    filas = pagos.pendientes(db)
    assert [f["orden"].entidad.nombre for f in filas] == ["Tipo", "Futura", "Sinfecha", "Abierta"]
    assert [f["dias"] for f in filas] == [1, 0, None, None] and filas[0]["trabajo"] == "Reparación" and futura.cerrada
    hacer_login(client)
    assert "sin fecha" in client.get("/cobranzas").text


def test_reabrir_conserva_la_primera_fecha_de_terminado(client, admin, db):
    o = crear(db, admin, "Vieja", hace=60)
    primera = o.fecha_fin
    ordenes.cambiar_estado(db, o, "en_reparacion", admin)
    db.commit()
    assert not o.cerrada and o.cerrada_en is None and pagos.pendientes(db)[0]["dias"] is None      # abierta: sin días
    hacer_login(client)
    assert f"reabierta; se había terminado el {primera:%d/%m/%Y}" in client.get(f"/ordenes/{o.id}").text
    ordenes.cambiar_estado(db, o, "entregado", admin)
    db.commit()
    assert o.fecha_fin == primera and o.cerrada_en.date() == HOY and pagos.pendientes(db)[0]["dias"] == 60
    assert f"cierre {primera:%d/%m/%Y}" in client.get(f"/ordenes/{o.id}").text


def test_la_fecha_de_una_cancelacion_no_cuenta_como_terminado(db, admin):
    o = crear(db, admin, "Cancelada")
    ordenes.cambiar_estado(db, o, "cancelado", admin)
    o.fecha_fin = HOY - timedelta(days=30)
    ordenes.cambiar_estado(db, o, "ingresado", admin)
    assert o.fecha_fin is None
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.fecha_fin == HOY and pagos.pendientes(db)[0]["dias"] == 0
