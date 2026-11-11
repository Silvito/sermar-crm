"""Crear y corregir una orden eligiendo primero la LICENCIA: trae titular, vehículos y taxímetros."""
from datetime import date, timedelta

import pytest

from app.core.errores import ErrorValidacion
from app.models import OrdenTrabajo
from app.services import asignaciones, entidades, equipos, licencias, ordenes, pagos, vehiculos
from tests.conftest import hacer_login, token_csrf

ANTES = date.today() - timedelta(days=60)


def cliente(db, n="Carlos", a="Gomez"):
    return entidades.crear(db, {"nombre": n, "apellido": a, "telefono": "297-555"})


def lic(db, admin, cli, numero, unidades=1):
    l = licencias.crear(db, {"numero": numero, "titular_id": cli.id, "fecha_alta": "2020-01-01"})
    out = []
    for i in range(unidades):
        v = vehiculos.crear(db, {"patente": f"A{numero}{i}", "marca": "Toyota"})
        e = equipos.crear(db, {"id_reloj": f"{numero}{i}", "marca": "FUL-MAR"})
        a = asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin, precinto_numero=f"P{numero}{i}", agregar=True)
        out.append((a, v, e))
    return l, out


def entrar(client):
    assert hacer_login(client).status_code == 303
    return token_csrf(client)


# ---------------------------------------------------------------- servicio
def test_solo_el_numero_de_licencia_trae_titular_vehiculo_y_taximetro(db, admin):
    c = cliente(db)
    l, [(a, v, e)] = lic(db, admin, c, "3000")
    o = ordenes.crear(db, {"licencia_numero": "3000", "tipo": "reparacion"}, admin)         # no se elige cliente
    assert (o.entidad_id, o.licencia_id, o.vehiculo_id, o.equipo_id) == (c.id, l.id, v.id, e.id)


def test_numero_con_espacios_y_licencia_inexistente(db, admin):
    c = cliente(db)
    l, _ = lic(db, admin, c, "3000")
    assert ordenes.crear(db, {"licencia_numero": "  3000 ", "tipo": "reparacion"}, admin).licencia_id == l.id
    with pytest.raises(ErrorValidacion, match="No existe la licencia 9999"):
        ordenes.crear(db, {"licencia_numero": "9999", "tipo": "reparacion"}, admin)


def test_con_varias_unidades_hay_que_elegir_y_la_elegida_manda(db, admin):
    c = cliente(db)
    l, unidades = lic(db, admin, c, "3000", 2)
    o = ordenes.crear(db, {"licencia_numero": "3000", "tipo": "reparacion"}, admin)
    assert o.licencia_id == l.id and o.equipo_id is None                                    # no se adivina
    a2, v2, e2 = unidades[1]
    o = ordenes.crear(db, {"licencia_numero": "3000", "licencia_id": l.id, "unidad": str(a2.id), "tipo": "reparacion"}, admin)
    assert (o.vehiculo_id, o.equipo_id) == (v2.id, e2.id)


def test_el_numero_tipeado_manda_sobre_datos_viejos_de_la_pantalla(db, admin):
    """Si se tipeó otra licencia y la pantalla no llegó a actualizarse, vale lo que se escribió."""
    c1, c2 = cliente(db, "Ana", "Uno"), cliente(db, "Beto", "Dos")
    l1, [(a1, v1, e1)] = lic(db, admin, c1, "100")
    l2, [(a2, v2, e2)] = lic(db, admin, c2, "200")
    o = ordenes.crear(db, {"licencia_numero": "200", "licencia_id": l1.id, "unidad": str(a1.id), "tipo": "reparacion"}, admin)
    assert (o.entidad_id, o.licencia_id, o.equipo_id) == (c2.id, l2.id, e2.id)


def test_cliente_manual_gana_sobre_el_titular(db, admin):
    c = cliente(db)
    otro = cliente(db, "Chofer", "Autorizado")
    lic(db, admin, c, "3000")
    o = ordenes.crear(db, {"licencia_numero": "3000", "entidad_id": otro.id, "tipo": "reparacion"}, admin)
    assert o.entidad_id == otro.id and o.licencia_id is not None


def test_licencia_sin_titular_pide_cliente(db, admin):
    l = licencias.crear(db, {"numero": "77"})
    with pytest.raises(ErrorValidacion, match="Elija el cliente"):
        ordenes.crear(db, {"licencia_numero": "77", "tipo": "diagnostico"}, admin)
    c = cliente(db)
    assert ordenes.crear(db, {"licencia_numero": "77", "entidad_id": c.id, "tipo": "diagnostico"}, admin).licencia_id == l.id


# ---------------------------------------------------------------- corregir después
def test_corregir_la_licencia_trae_el_nuevo_titular(db, admin):
    c1, c2 = cliente(db, "Ana", "Uno"), cliente(db, "Beto", "Dos")
    l1, [(a1, v1, e1)] = lic(db, admin, c1, "100")
    l2, [(a2, v2, e2)] = lic(db, admin, c2, "200")
    o = ordenes.crear(db, {"licencia_numero": "100", "tipo": "reparacion"}, admin)
    ordenes.vincular(db, o, {"licencia_numero": "200"}, admin)
    assert (o.entidad_id, o.licencia_id, o.vehiculo_id, o.equipo_id) == (c2.id, l2.id, v2.id, e2.id)


def test_cambiar_de_licencia_con_pagos_se_rechaza_si_cambia_el_titular(db, admin):
    c1, c2 = cliente(db, "Ana", "Uno"), cliente(db, "Beto", "Dos")
    lic(db, admin, c1, "100")
    lic(db, admin, c2, "200")
    o = ordenes.crear(db, {"licencia_numero": "100", "tipo": "reparacion"}, admin)
    ordenes.agregar_item(db, o, {"tipo": "otro", "descripcion": "x", "precio": "1.000"}, admin)
    pagos.registrar(db, orden_id=o.id, monto="100", actor=admin)
    with pytest.raises(ErrorValidacion, match="pertenece a otro titular"):
        ordenes.vincular(db, o, {"licencia_numero": "200"}, admin)
    assert o.licencia_id is not None and o.entidad_id == c1.id                               # no cambió nada


def test_guardar_sin_tocar_no_cambia_nada_ni_vuelve_a_completar(db, admin):
    c = cliente(db)
    l, [(a, v, e)] = lic(db, admin, c, "3000")
    o = ordenes.crear(db, {"licencia_numero": "3000", "tipo": "reparacion"}, admin)
    ordenes.vincular(db, o, {"licencia_numero": "3000", "licencia_id": l.id, "unidad": str(a.id)}, admin)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l.id, v.id, e.id)
    # se quita deliberadamente el taxímetro y se guarda con la licencia como estaba: queda quitado
    ordenes.vincular(db, o, {"licencia_numero": "3000", "licencia_id": l.id, "vehiculo_id": v.id, "equipo_id": ""}, admin)
    assert o.vehiculo_id == v.id and o.equipo_id is None


def test_vaciar_la_licencia_deja_la_orden_sin_licencia(db, admin):
    c = cliente(db)
    lic(db, admin, c, "3000")
    o = ordenes.crear(db, {"licencia_numero": "3000", "tipo": "reparacion"}, admin)
    ordenes.vincular(db, o, {"licencia_numero": "", "licencia_id": "", "vehiculo_id": "", "equipo_id": ""}, admin)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (None, None, None) and o.entidad_id == c.id   # el cliente se mantiene


def test_buscar_licencias_parecidas(db, admin):
    c = cliente(db)
    for n in ("3000", "3001", "4005"):
        licencias.crear(db, {"numero": n, "titular_id": c.id})
    assert licencias.buscar_por_numero(db, " 3001 ").numero == "3001" and licencias.buscar_por_numero(db, "30") is None
    assert licencias.numeros_parecidos(db, "300") == ["3000", "3001"] and licencias.numeros_parecidos(db, "") == []


# ---------------------------------------------------------------- pantallas
def test_endpoint_que_trae_titular_y_unidades(client, admin, db):
    c = cliente(db)
    l, [(a, v, e)] = lic(db, admin, c, "3000")
    l2, _ = lic(db, admin, cliente(db, "Ana", "Dos"), "3010", 2)
    licencias.crear(db, {"numero": "3020"})
    db.commit()
    entrar(client)
    h = client.get("/ordenes/por-licencia?licencia_numero=3000", headers={"HX-Request": "true"}).text
    assert "<html" not in h and "Carlos Gomez" in h and "297-555" in h and v.patente in h and "reloj 30000" in h
    assert f'<option value="{a.id}" selected>' in h and "Se completó solo" in h                # una unidad: preseleccionada
    h2 = client.get("/ordenes/por-licencia?licencia_numero=3010").text
    assert "Elegir cuál" in h2 and "2 unidades" in h2 and "selected" not in h2.split('name="unidad"')[1].split("</select>")[0]
    assert "No existe la licencia «9999»" in client.get("/ordenes/por-licencia?licencia_numero=9999").text
    assert "¿Quiso decir: 3000, 3010, 3020?" in client.get("/ordenes/por-licencia?licencia_numero=30").text.replace("«30»", "") or \
        "3000" in client.get("/ordenes/por-licencia?licencia_numero=30").text
    assert "sin titular" in client.get("/ordenes/por-licencia?licencia_numero=3020").text.lower() or "no tiene titular" in client.get("/ordenes/por-licencia?licencia_numero=3020").text
    assert client.get("/ordenes/por-licencia").status_code == 200                                # vacío: no falla


def test_el_formulario_arranca_por_la_licencia(client, admin, db):
    c = cliente(db)
    lic(db, admin, c, "3000")
    db.commit()
    entrar(client)
    h = client.get("/ordenes/nueva").text
    assert h.index("Número de licencia") < h.index("Tipo de trabajo") < h.index("Sin licencia, o buscar por el nombre")
    assert 'list="lista-licencias"' in h and '<option value="3000">' in h and "autofocus" in h
    desde_cliente = client.get(f"/ordenes/nueva?entidad_id={c.id}").text
    assert 'value="3000"' in desde_cliente and "Carlos Gomez" in desde_cliente                    # su licencia ya viene cargada


def test_crear_la_orden_escribiendo_solo_la_licencia_por_la_pantalla(client, admin, db):
    """El caso pedido: el padre escribe el número y listo."""
    c = cliente(db)
    l, [(a, v, e)] = lic(db, admin, c, "3000")
    db.commit()
    t = entrar(client)
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "licencia_numero": "3000", "tipo": "reparacion", "unidad": "",
                                           "entidad_id": "", "vehiculo_id": "", "equipo_id": ""}, follow_redirects=False)
    assert r.status_code == 303
    oid = int(r.headers["location"].rsplit("/", 1)[1])
    db.expire_all()
    o = db.get(OrdenTrabajo, oid)
    assert (o.entidad_id, o.licencia_id, o.vehiculo_id, o.equipo_id) == (c.id, l.id, v.id, e.id)
    pag = client.get(f"/ordenes/{oid}").text
    assert "Carlos Gomez" in pag and v.patente in pag
    # licencia inexistente: vuelve al formulario con el error y lo escrito
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "licencia_numero": "9999", "tipo": "reparacion"})
    assert r.status_code == 422 and "No existe la licencia 9999" in r.text and 'value="9999"' in r.text


def test_corregir_la_licencia_desde_la_pantalla_de_la_orden(client, admin, db):
    c1, c2 = cliente(db, "Ana", "SinLicencias"), cliente(db, "Beto", "Dos")           # c1 no tiene licencias cargadas
    l2, [(a2, v2, e2)] = lic(db, admin, c2, "200")
    o = ordenes.crear(db, {"entidad_id": c1.id, "tipo": "reparacion"}, admin)           # nació sin licencia
    assert o.licencia_id is None
    db.commit()
    t = entrar(client)
    h = client.get(f"/ordenes/{o.id}").text
    assert '<span class="etiqueta ambar">sin licencia</span>' in h and 'name="licencia_numero"' in h
    r = client.post(f"/ordenes/{o.id}/vinculos", data={"csrf_token": t, "licencia_numero": "200", "entidad_id": "", "unidad": ""},
                    follow_redirects=True)
    assert "Datos de la orden actualizados" in r.text
    db.expire_all()
    o = db.get(OrdenTrabajo, o.id)
    assert (o.entidad_id, o.licencia_id, o.equipo_id) == (c2.id, l2.id, e2.id)
    h = client.get(f"/ordenes/{o.id}").text
    assert 'value="200"' in h and '<span class="etiqueta ambar">sin licencia</span>' not in h
