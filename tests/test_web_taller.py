"""Bloque 1 por HTTP: cada flujo debe guardar de verdad en la base."""
import re
from datetime import date, timedelta

from sqlalchemy import select

from app.core import db as dbmod
from app.models import (Adjunto, Asignacion, Equipo, OrdenTrabajo, Pago, Precinto, Presupuesto, Producto, PropiedadEquipo,
                        Servicio, TransaccionEquipo)
from app.services import asignaciones, entidades, equipos, inventario, licencias, ordenes, pagos, propiedad, servicios, vehiculos
from tests.conftest import hacer_login, token_csrf

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 30
HOY = date.today()


def entrar(client, usuario="admin"):
    assert hacer_login(client, usuario).status_code == 303
    return token_csrf(client)


def post(client, url, t, **datos):
    return client.post(url, data={"csrf_token": t, **datos}, follow_redirects=True)


def sembrar(admin):
    with dbmod.session_scope() as db:
        cli = entidades.crear(db, {"nombre": "Carlos", "apellido": "Gomez", "telefono": "297-111"})
        lic = licencias.crear(db, {"numero": "3000", "titular_id": cli.id, "fecha_alta": "2020-01-01"})
        veh = vehiculos.crear(db, {"patente": "AA111AA", "marca": "Toyota"})
        eq = equipos.crear(db, {"id_reloj": "90001", "marca": "FUL-MAR"})
        eq2 = equipos.crear(db, {"id_reloj": "90002", "marca": "DIGITAC"})
        asignaciones.cambiar(db, lic, vehiculo_id=veh.id, equipo_id=eq.id, fecha=HOY - timedelta(days=30), actor=admin,
                             precinto_numero="1001")
        srv = servicios.crear(db, {"nombre": "Cambio de tarifa", "precio": "20.000"}, admin)
        prod = inventario.crear(db, {"codigo": "CAB-1", "nombre": "Cable de datos", "costo": "1.000", "precio_venta": "2.500",
                                     "stock_inicial": "10", "stock_minimo": "2"}, admin)
        return dict(cli=cli.id, lic=lic.id, veh=veh.id, eq=eq.id, eq2=eq2.id, srv=srv.id, prod=prod.id)


def test_todas_las_pantallas_nuevas_responden(client, admin):
    ids = sembrar(admin)
    t = entrar(client)
    with dbmod.session_scope() as db:
        o = ordenes.crear(db, {"entidad_id": ids["cli"], "tipo": "reparacion"}, admin)
        oid = o.id
    for url in ("/ordenes", "/ordenes/nueva", f"/ordenes/nueva?licencia_id={ids['lic']}", f"/ordenes/{oid}",
                f"/ordenes/{oid}/imprimir", "/presupuestos", f"/presupuestos/nuevo?entidad_id={ids['cli']}",
                "/inventario", "/inventario/nuevo", f"/inventario/{ids['prod']}", f"/inventario/{ids['prod']}/editar",
                "/servicios", "/servicios/nuevo", f"/servicios/{ids['srv']}", "/compraventas", "/compraventas/nueva",
                f"/compraventas/nueva?equipo_id={ids['eq']}", "/cobranzas", "/", f"/clientes/{ids['cli']}",
                f"/licencias/{ids['lic']}", f"/equipos/{ids['eq']}", "/ordenes?abiertas=1&q=gomez",
                "/inventario?bajo=1", "/presupuestos?estado=borrador"):
        r = client.get(url)
        assert r.status_code == 200, url


def test_nueva_orden_precarga_los_datos_de_la_licencia(client, admin):
    ids = sembrar(admin)
    entrar(client)
    html = client.get(f"/ordenes/nueva?licencia_id={ids['lic']}").text
    assert f'<option value="{ids["lic"]}" selected>' in html


def test_flujo_orden_completo_guarda_renglones_stock_y_pagos(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "tipo": "reparacion", "licencia_id": ids["lic"],
                                           "diagnostico": "No enciende"}, follow_redirects=False)
    assert r.status_code == 303
    base = r.headers["location"]
    oid = int(base.rsplit("/", 1)[1])
    pag = client.get(base).text
    assert "OT-" in pag and "Gomez" in pag and "90001" in pag                      # cliente y equipo salieron de la licencia
    post(client, f"{base}/items", t, tipo="servicio", servicio_id=ids["srv"], cantidad="1")
    post(client, f"{base}/items", t, tipo="producto", producto_id=ids["prod"], cantidad="3")
    post(client, f"{base}/items", t, tipo="mano_obra", descripcion="Revisión", cantidad="2", precio="1.500")
    db.expire_all()
    o = db.get(OrdenTrabajo, oid)
    assert o.total_centavos == 2000000 + 3 * 250000 + 2 * 150000 and len(o.items) == 3
    assert db.get(Producto, ids["prod"]).stock == 7                                  # descontó stock de verdad
    # sin stock suficiente: avisa y no guarda nada
    r = post(client, f"{base}/items", t, tipo="producto", producto_id=ids["prod"], cantidad="50")
    assert "Stock insuficiente" in r.text
    db.expire_all()
    assert len(db.get(OrdenTrabajo, oid).items) == 3 and db.get(Producto, ids["prod"]).stock == 7
    # quitar devuelve el repuesto
    item_prod = next(i for i in o.items if i.tipo == "producto")
    post(client, f"{base}/items/{item_prod.id}/quitar", t)
    db.expire_all()
    assert db.get(Producto, ids["prod"]).stock == 10 and db.get(OrdenTrabajo, oid).total_centavos == 2000000 + 300000
    # pagos
    post(client, "/pagos", t, orden_id=oid, monto="10.000", tipo="sena", forma_pago="efectivo")
    r = post(client, "/pagos", t, orden_id=oid, monto="999.999")
    assert "supera el saldo" in r.text
    db.expire_all()
    assert pagos.saldo_orden(db, db.get(OrdenTrabajo, oid))["saldo"] == 2300000 - 1000000
    assert "Saldo a cobrar" in client.get("/").text and "13.000,00" in client.get("/cobranzas").text
    # entregar y confirmar que queda bloqueada
    post(client, f"{base}/estado", t, estado="entregado")
    db.expire_all()
    assert db.get(OrdenTrabajo, oid).cerrada
    r = post(client, f"{base}/items", t, tipo="mano_obra", descripcion="x", precio="1")
    assert "no se puede modificar" in r.text


def test_orden_nueva_ofrece_tres_tipos_con_reparacion_elegida(client, admin):
    ids = sembrar(admin)
    entrar(client)
    for url in ("/ordenes/nueva", f"/ordenes/nueva?licencia_id={ids['lic']}", "/ordenes/nueva?tipo=cambio_tarifa"):
        selector = re.search(r'<select name="tipo">(.*?)</select>', client.get(url).text, re.S).group(1)
        assert re.findall(r'value="(\w+)"', selector) == ["reparacion", "diagnostico", "instalacion"]
        assert re.findall(r'value="(\w+)" selected', selector) == ["reparacion"]
        assert "Nueva instalación" in selector


def test_orden_minima_se_crea_y_se_entrega_sin_mas_datos(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "tipo": "instalacion", "licencia_id": ids["lic"]},
                    follow_redirects=False)
    base = r.headers["location"]
    oid = int(base.rsplit("/", 1)[1])
    assert "Antes de entregar" not in client.get(base).text
    r = post(client, f"{base}/estado", t, estado="entregado")
    assert "Estado actualizado" in r.text and db.get(OrdenTrabajo, oid).cerrada


def test_precinto_desde_la_orden_es_opcional_y_admite_repetidos(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "tipo": "reparacion", "licencia_id": ids["lic"]},
                    follow_redirects=False)
    base = r.headers["location"]
    for numero in ("1001", "1002"):                                                         # 1001 ya estaba colocado
        assert "Precinto guardado" in post(client, f"{base}/precinto", t, numero=numero).text
    (p,) = db.scalars(select(Precinto).where(Precinto.equipo_id == ids["eq"])).all()         # solo el último
    assert p.numero == "1002" and p.orden_id == int(base.rsplit("/", 1)[1])
    pagina = client.get(base).text
    assert "1002" in pagina and "1001" not in pagina


def test_cambio_de_taximetro_desde_la_licencia_sin_precinto(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = post(client, f"/licencias/{ids['lic']}/asignacion", t, vehiculo_id=ids["veh"], equipo_id=ids["eq2"])
    assert "Cambio registrado" in r.text
    db.expire_all()
    assert asignaciones.vigente(db, ids["lic"]).equipo_id == ids["eq2"]
    assert len(licencias.historial_asignaciones(db, ids["lic"])) == 2                       # historial conservado
    assert propiedad.vigente(db, ids["eq2"]).entidad_id == ids["cli"]                       # el titular es el dueño


def test_excepcion_de_vehiculo_solo_para_administradores(client, admin, operador, db):
    ids = sembrar(admin)
    with dbmod.session_scope() as s:
        otra = licencias.crear(s, {"numero": "3001", "fecha_alta": "2020-01-01"})
        otra_id = otra.id
    t = entrar(client, "operador")
    r = post(client, f"/licencias/{otra_id}/asignacion", t, vehiculo_id=ids["veh"], motivo_excepcion="x")
    assert "Solo un administrador" in r.text or "administrador" in r.text
    assert "Motivo de excepción" not in client.get(f"/licencias/{otra_id}").text           # el campo ni se muestra
    client.post("/logout", data={"csrf_token": t})
    t = entrar(client, "admin")
    r = post(client, f"/licencias/{otra_id}/asignacion", t, vehiculo_id=ids["veh"], motivo_excepcion="Comparten el auto")
    assert "Cambio registrado" in r.text and "excepción autorizada" in r.text


def test_precinto_desde_la_ficha_del_equipo(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = post(client, f"/equipos/{ids['eq']}/precinto", t, numero="1001", fecha=HOY.isoformat())
    assert "Precinto guardado" in r.text
    r = post(client, f"/equipos/{ids['eq']}/precinto", t, numero="7777")
    assert "Último precinto" in r.text and "7777" in r.text
    assert "1001" not in r.text and "Historial de precintos" not in r.text                  # solo el último


def test_presupuesto_por_web_con_iva_y_orden(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    r = client.post("/presupuestos/nuevo", data={"csrf_token": t, "entidad_id": ids["cli"], "modo_precio": "neto_mas_iva",
                                                "alicuota": "21"}, follow_redirects=False)
    base = r.headers["location"]
    pid = int(base.rsplit("/", 1)[1])
    post(client, f"{base}/items", t, tipo="servicio", servicio_id=ids["srv"], cantidad="1")
    db.expire_all()
    p = db.get(Presupuesto, pid)
    assert p.neto_centavos == 2000000 and p.iva_centavos == 420000 and p.total_centavos == 2420000
    html = client.get(f"{base}/imprimir").text
    assert "IVA 21 %" in html and "24.200,00" in html
    post(client, f"{base}/editar", t, modo_precio="final", descuento="1.000")
    db.expire_all()
    p = db.get(Presupuesto, pid)
    assert p.neto_centavos is None and p.total_centavos == 1900000
    post(client, f"{base}/estado", t, estado="aprobado")
    r = post(client, f"{base}/items", t, tipo="mano_obra", descripcion="x", precio="1")
    assert "ya no se puede modificar" in r.text
    post(client, "/pagos", t, presupuesto_id=pid, monto="5.000", tipo="sena")
    ro = client.post("/ordenes/nueva", data={"csrf_token": t, "entidad_id": ids["cli"], "tipo": "reparacion"}, follow_redirects=False)
    ob = ro.headers["location"]
    oid = int(ob.rsplit("/", 1)[1])
    r = post(client, f"{ob}/copiar-presupuesto", t, presupuesto_id=pid)
    assert "Renglones del presupuesto cargados" in r.text
    db.expire_all()
    assert pagos.saldo_orden(db, db.get(OrdenTrabajo, oid))["pagado"] == 500000            # la seña pasa a la orden


def test_compraventa_por_web_cambia_la_propiedad(client, admin, db):
    ids = sembrar(admin)
    with dbmod.session_scope() as s:
        comprador = entidades.crear(s, {"nombre": "Beto", "apellido": "Ruiz"}).id
    t = entrar(client)
    r = post(client, "/compraventas/nueva", t, tipo="entre_taxistas", equipo_id=ids["eq"], vendedor_id=ids["cli"],
             comprador_id=comprador, precio="800.000", forma_pago="transferencia", concretar="1")
    assert "Propiedad actualizada" in r.text and "800.000,00" in r.text
    db.expire_all()
    assert propiedad.vigente(db, ids["eq"]).entidad_id == comprador
    assert len(equipos.historial_propiedad(db, ids["eq"])) == 2
    tx = db.scalar(select(TransaccionEquipo))
    assert tx.precio_centavos == 80000000 and tx.estado == "concretada"
    r = post(client, "/compraventas/nueva", t, tipo="entre_taxistas", equipo_id=ids["eq"], vendedor_id=ids["cli"], comprador_id=comprador)
    assert "propietario actual" in r.text and r.status_code == 422 or "propietario actual" in r.text    # el vendedor ya no es el dueño
    assert "Compraventas" in client.get(f"/equipos/{ids['eq']}").text


def test_adjuntos_por_web(client, admin, db, sistema):
    ids = sembrar(admin)
    t = entrar(client)
    with dbmod.session_scope() as s:
        oid = ordenes.crear(s, {"entidad_id": ids["cli"], "tipo": "reparacion"}, admin).id
    r = client.post(f"/adjuntos/nuevo/orden/{oid}", data={"csrf_token": t, "descripcion": "Frente del equipo"},
                    files={"archivo": ("foto.png", PNG, "image/png")}, follow_redirects=True)
    assert "Archivo adjuntado" in r.text and "foto.png" in r.text and "Frente del equipo" in r.text
    adj = db.scalar(select(Adjunto))
    f = client.get(f"/adjuntos/{adj.id}/archivo")
    assert f.status_code == 200 and f.content == PNG and f.headers["content-type"] == "image/png"
    r = client.post(f"/adjuntos/nuevo/orden/{oid}", data={"csrf_token": t}, files={"archivo": ("x.exe", b"MZ")}, follow_redirects=True)
    assert "no permitido" in r.text
    assert (sistema.uploads / adj.ruta_relativa).exists()
    r = post(client, f"/adjuntos/{adj.id}/eliminar", t)
    assert "Archivo eliminado" in r.text and not (sistema.uploads / adj.ruta_relativa).exists()
    client.post("/logout", data={"csrf_token": t})
    assert client.get(f"/adjuntos/{adj.id}/archivo", follow_redirects=False).status_code == 303      # sin sesión no se ve


def test_servicios_y_tarifas_solo_administra_el_admin(client, admin, operador, db):
    ids = sembrar(admin)
    t = entrar(client, "operador")
    assert client.get("/servicios").status_code == 200 and client.get(f"/servicios/{ids['srv']}").status_code == 200
    assert client.get("/servicios/nuevo").status_code == 403
    assert client.post(f"/servicios/{ids['srv']}/precio", data={"csrf_token": t, "precio": "1"}).status_code == 403
    assert "Cambiar el precio" not in client.get(f"/servicios/{ids['srv']}").text
    client.post("/logout", data={"csrf_token": t})
    t = entrar(client, "admin")
    r = post(client, f"/servicios/{ids['srv']}/precio", t, precio="25.000")
    assert "Precio actualizado" in r.text and "25.000,00" in r.text and "20.000,00" in r.text      # el historial muestra ambos
    r = post(client, "/servicios/nuevo", t, nombre="Diagnóstico eléctrico", precio="8.000")
    assert "Servicio creado" in r.text and db.scalar(select(Servicio).where(Servicio.nombre == "Diagnóstico eléctrico"))


def test_anular_pago_solo_admin_y_deja_rastro(client, admin, operador, db):
    ids = sembrar(admin)
    with dbmod.session_scope() as s:
        o = ordenes.crear(s, {"entidad_id": ids["cli"], "tipo": "reparacion"}, admin)
        ordenes.agregar_item(s, o, {"tipo": "otro", "descripcion": "x", "precio": "1.000"}, admin)
        oid = o.id
        pid = pagos.registrar(s, orden_id=oid, monto="400", actor=admin).id
    t = entrar(client, "operador")
    assert client.post(f"/pagos/{pid}/anular", data={"csrf_token": t, "motivo": "x"}).status_code == 403
    client.post("/logout", data={"csrf_token": t})
    t = entrar(client, "admin")
    r = post(client, f"/pagos/{pid}/anular", t, motivo="Error de carga")
    assert "Pago anulado" in r.text and "Error de carga" in r.text
    db.expire_all()
    assert db.get(Pago, pid).anulado and pagos.saldo_orden(db, db.get(OrdenTrabajo, oid))["saldo"] == 100000


def test_formularios_nuevos_exigen_csrf_y_sesion(client, admin):
    ids = sembrar(admin)
    for url in ("/ordenes", "/presupuestos", "/inventario", "/servicios", "/compraventas", "/cobranzas", "/ordenes/nueva"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and "/login" in r.headers["location"], url
    entrar(client)
    for url, datos in (("/ordenes/nueva", {"tipo": "diagnostico", "entidad_id": ids["cli"]}), ("/pagos", {"orden_id": 1, "monto": "1"}),
                       ("/inventario/nuevo", {"codigo": "X", "nombre": "x"}), (f"/equipos/{ids['eq']}/precinto", {"numero": "9"}),
                       (f"/licencias/{ids['lic']}/asignacion", {"equipo_id": ids["eq2"]}), ("/compraventas/nueva", {"tipo": "x"})):
        assert client.post(url, data=datos).status_code == 403, url


def test_inventario_por_web_crea_y_ajusta(client, admin, db):
    t = entrar(client)
    r = post(client, "/inventario/nuevo", t, codigo="prec-1", nombre="Precinto plomo", costo="50", precio_venta="150", stock_inicial="20", stock_minimo="5")
    assert "Producto creado" in r.text and "PREC-1" in r.text
    p = db.scalar(select(Producto).where(Producto.codigo == "PREC-1"))
    r = post(client, f"/inventario/{p.id}/movimiento", t, tipo="ajuste_negativo", cantidad="3")
    assert "motivo" in r.text
    post(client, f"/inventario/{p.id}/movimiento", t, tipo="ajuste_negativo", cantidad="3", motivo="Rotos")
    db.expire_all()
    assert db.get(Producto, p.id).stock == 17 and inventario.stock_segun_movimientos(db, p.id) == 17
    r = post(client, "/inventario/nuevo", t, codigo="PREC-1", nombre="Otro")
    assert "Ya existe un producto" in r.text
    assert "Poco stock" in client.get("/inventario").text


def test_vista_imprimible_de_la_orden(client, admin, db):
    ids = sembrar(admin)
    t = entrar(client)
    with dbmod.session_scope() as s:
        o = ordenes.crear(s, {"licencia_id": ids["lic"], "tipo": "reparacion"}, admin)
        ordenes.agregar_item(s, o, {"tipo": "otro", "descripcion": "Cableado <script>", "precio": "5.000"}, admin)
        oid = o.id
    html = client.get(f"/ordenes/{oid}/imprimir").text
    assert "Firma del cliente" in html and "90001" in html and "5.000,00" in html and "&lt;script&gt;" in html and "<script>Cableado" not in html
    assert "lateral" not in html                                                                # sin menú: sale limpio al imprimir


def test_varios_avisos_en_una_misma_accion_se_muestran_todos(client, admin):
    """Regresión: el segundo aviso de una misma acción se perdía al no persistirse la sesión."""
    t = entrar(client)
    post(client, "/equipos/nuevo", t, id_reloj="777")
    r = post(client, "/equipos/nuevo", t, id_reloj="777")            # repetido: crea el equipo + avisa
    assert "Taxímetro creado" in r.text and "ya existe en otro equipo" in r.text
