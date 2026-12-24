"""Una orden para un cliente trae sola su licencia, vehículo y taxímetro; y todo se puede corregir después."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.errores import ErrorValidacion
from app.models import OrdenTrabajo
from app.services import asignaciones, entidades, equipos, licencias, ordenes, pagos, vehiculos
from tests.conftest import hacer_login, token_csrf

ANTES = date.today() - timedelta(days=60)


def cliente(db, n="Carlos"):
    return entidades.crear(db, {"nombre": n, "apellido": "Test"})


def licencia_con_unidad(db, admin, cli, numero, patente, reloj):
    l = licencias.crear(db, {"numero": numero, "titular_id": cli.id, "fecha_alta": "2020-01-01"})
    v, e = vehiculos.crear(db, {"patente": patente, "marca": "Toyota"}), equipos.crear(db, {"id_reloj": reloj, "marca": "FUL-MAR"})
    a = asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin, precinto_numero=f"P{reloj}", agregar=True)
    return l, v, e, a


# ---------------------------------------------------------------- al crear
def test_orden_para_un_cliente_trae_su_licencia_vehiculo_y_taximetro(db, admin):
    c = cliente(db)
    l, v, e, _ = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)          # solo cliente y tipo, como en la pantalla
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l.id, v.id, e.id)


def test_cliente_con_varias_licencias_no_se_adivina_pero_se_puede_elegir(db, admin):
    c = cliente(db)
    l1, v1, e1, a1 = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    l2, v2, e2, a2 = licencia_con_unidad(db, admin, c, "11", "BB222BB", "2")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (None, None, None)          # ambiguo: no se inventa
    o2 = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion", "unidad": str(a2.id)}, admin)
    assert (o2.licencia_id, o2.vehiculo_id, o2.equipo_id) == (l2.id, v2.id, e2.id)


def test_una_licencia_con_varias_unidades_se_completa_la_licencia_y_se_elige_la_unidad(db, admin):
    c = cliente(db)
    l, v1, e1, a1 = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    v2, e2 = vehiculos.crear(db, {"patente": "BB222BB"}), equipos.crear(db, {"id_reloj": "2"})
    a2 = asignaciones.cambiar(db, l, vehiculo_id=v2.id, equipo_id=e2.id, fecha=ANTES, actor=admin, precinto_numero="P2", agregar=True)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    assert o.licencia_id == l.id and o.equipo_id is None                               # licencia sí; unidad: a elegir
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion", "unidad": str(a2.id)}, admin)
    assert (o.vehiculo_id, o.equipo_id) == (v2.id, e2.id)


def test_licencia_sin_unidades_y_cliente_sin_nada(db, admin):
    c = cliente(db)
    l = licencias.crear(db, {"numero": "50", "titular_id": c.id})
    assert ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico"}, admin).licencia_id == l.id
    assert ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico", "unidad": f"lic-{l.id}"}, admin).licencia_id == l.id
    vacio = cliente(db, "Sin nada")
    o = ordenes.crear(db, {"entidad_id": vacio.id, "tipo": "diagnostico"}, admin)
    assert (o.licencia_id, o.equipo_id, o.vehiculo_id) == (None, None, None) and o.entidad_id == vacio.id


def test_unidad_invalida_o_ya_retirada(db, admin):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    asignaciones.retirar_unidad(db, l, a.id, date.today(), admin)
    with pytest.raises(ErrorValidacion, match="ya no está vigente"):
        ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion", "unidad": str(a.id)}, admin)
    with pytest.raises(ErrorValidacion, match="inválida"):
        ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion", "unidad": "xx"}, admin)


# ---------------------------------------------------------------- editar después de creada
def test_agregar_licencia_vehiculo_y_taximetro_despues_de_creada(db, admin):
    c = cliente(db)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)           # nació sin nada
    assert o.licencia_id is None
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    ordenes.vincular(db, o, {"entidad_id": c.id, "licencia_id": l.id}, admin)          # solo la licencia: trae el resto
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l.id, v.id, e.id)


def test_vincular_con_la_unidad_del_cliente(db, admin):
    c = cliente(db)
    l1, v1, e1, a1 = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    l2, v2, e2, a2 = licencia_con_unidad(db, admin, c, "11", "BB222BB", "2")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.vincular(db, o, {"unidad": str(a2.id)}, admin)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l2.id, v2.id, e2.id)
    ordenes.vincular(db, o, {"unidad": str(a1.id)}, admin)                              # y se puede cambiar de idea
    assert (o.licencia_id, o.equipo_id) == (l1.id, e1.id)


def test_quitar_el_taximetro_no_se_vuelve_a_completar_solo(db, admin):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.vincular(db, o, {"licencia_id": l.id, "vehiculo_id": v.id, "equipo_id": ""}, admin)
    assert o.licencia_id == l.id and o.vehiculo_id == v.id and o.equipo_id is None     # lo deliberado se respeta


def test_vincular_valida(db, admin):
    c = cliente(db)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    with pytest.raises(ErrorValidacion, match="licencia elegida no existe"):
        ordenes.vincular(db, o, {"licencia_id": 99999}, admin)
    with pytest.raises(ErrorValidacion, match="no existe"):
        ordenes.vincular(db, o, {"equipo_id": 99999}, admin)
    ordenes.cambiar_estado(db, o, "cancelado", admin)
    with pytest.raises(ErrorValidacion, match="no se puede modificar"):
        ordenes.vincular(db, o, {"licencia_id": ""}, admin)


def test_cambiar_el_cliente_solo_sin_pagos(db, admin):
    a, b = cliente(db, "Ana"), cliente(db, "Beto")
    o = ordenes.crear(db, {"entidad_id": a.id, "tipo": "reparacion"}, admin)
    ordenes.agregar_item(db, o, {"tipo": "otro", "descripcion": "x", "precio": "1.000"}, admin)
    ordenes.vincular(db, o, {"entidad_id": b.id}, admin)
    assert o.entidad_id == b.id
    pagos.registrar(db, orden_id=o.id, monto="100", actor=admin)
    with pytest.raises(ErrorValidacion, match="pagos o presupuestos"):
        ordenes.vincular(db, o, {"entidad_id": a.id}, admin)
    assert o.entidad_id == b.id


def test_con_registros_tecnicos_no_se_cambia_el_taximetro(db, admin):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "10", "AA111AA", "1")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    ordenes.registrar_cambio_precinto(db, o, "NUEVO", admin)
    otro = equipos.crear(db, {"id_reloj": "999"})
    with pytest.raises(ErrorValidacion, match="precintos o cambios"):
        ordenes.vincular(db, o, {"licencia_id": l.id, "equipo_id": otro.id}, admin)
    ordenes.vincular(db, o, {"licencia_id": l.id, "vehiculo_id": v.id, "equipo_id": e.id}, admin)   # sin cambios de fondo: ok


def test_el_bloqueo_sigue_aunque_otra_orden_cargue_despues_otro_precinto(db, admin):
    c = cliente(db)
    l, v, e, _ = licencia_con_unidad(db, admin, c, "70", "ZZ111ZZ", "90001")
    otro = equipos.crear(db, {"id_reloj": "90002"})
    a, b = (ordenes.crear(db, {"licencia_id": l.id, "tipo": "reparacion"}, admin) for _ in range(2))
    cambio = {"licencia_id": l.id, "vehiculo_id": v.id, "equipo_id": otro.id}
    ordenes.registrar_cambio_precinto(db, a, "800001", admin)
    ordenes.registrar_cambio_precinto(db, b, "800002", admin)                    # la fila en uso pasa a la orden B
    for o in (a, b):
        with pytest.raises(ErrorValidacion, match="ya se registraron"):
            ordenes.vincular(db, o, cambio, admin)
    # una orden nueva que reutiliza el id de una eliminada no hereda ese bloqueo
    viejo = b.id
    ordenes.eliminar(db, b, admin)
    n = ordenes.crear(db, {"licencia_id": l.id, "tipo": "reparacion"}, admin)
    assert n.id == viejo
    ordenes.vincular(db, n, cambio, admin)
    assert n.equipo_id == otro.id


def test_la_licencia_se_puede_completar_despues_de_cargar_el_precinto(db, admin):
    c = cliente(db)
    e = equipos.crear(db, {"id_reloj": "1"})
    l = licencias.crear(db, {"numero": "10", "titular_id": c.id, "fecha_alta": "2020-01-01"})
    otra = licencias.crear(db, {"numero": "11", "titular_id": c.id, "fecha_alta": "2020-01-01"})
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion", "equipo_id": e.id}, admin)
    assert o.licencia_id is None
    ordenes.registrar_cambio_precinto(db, o, "800001", admin)
    ordenes.vincular(db, o, {"licencia_id": l.id, "equipo_id": e.id}, admin)
    assert o.licencia_id == l.id and o.equipo_id == e.id
    with pytest.raises(ErrorValidacion, match="precintos o cambios"):          # completarla sí; cambiarla por otra no
        ordenes.vincular(db, o, {"licencia_id": otra.id, "equipo_id": e.id}, admin)


# ---------------------------------------------------------------- pantallas
def entrar(client):
    assert hacer_login(client).status_code == 303
    return token_csrf(client)


def test_desde_el_cliente_la_orden_se_crea_ya_vinculada(client, admin, db):
    """El caso reportado: 'Nueva orden' desde el cliente, sin tocar licencia ni reloj."""
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    db.commit()
    t = entrar(client)
    ficha = client.get(f"/clientes/{c.id}").text
    assert f"/ordenes/nueva?asignacion_id={a.id}" in ficha                              # botón por cada unidad
    form = client.get(f"/ordenes/nueva?entidad_id={c.id}").text            # el cliente tiene una sola licencia: ya viene cargada
    assert f'<option value="{a.id}" selected>' in form and "Licencia 3000" in form and "AA111AA" in form
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "entidad_id": c.id, "tipo": "reparacion", "unidad": a.id,
                                           "licencia_id": "", "vehiculo_id": "", "equipo_id": ""}, follow_redirects=False)
    oid = int(r.headers["location"].rsplit("/", 1)[1])
    db.expire_all()
    o = db.get(OrdenTrabajo, oid)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l.id, v.id, e.id)
    pag = client.get(f"/ordenes/{oid}").text
    assert "3000" in pag and "AA111AA" in pag and "90001" in pag
    # aunque se envíe el formulario sin elegir la unidad, igual se completa solo
    r = client.post("/ordenes/nueva", data={"csrf_token": t, "entidad_id": c.id, "tipo": "diagnostico"}, follow_redirects=False)
    db.expire_all()
    assert db.get(OrdenTrabajo, int(r.headers["location"].rsplit("/", 1)[1])).equipo_id == e.id


def test_unidades_se_recargan_al_cambiar_de_cliente(client, admin, db):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    vacio = cliente(db, "Sin nada")
    db.commit()
    entrar(client)
    parcial = client.get(f"/ordenes/unidades?entidad_id={c.id}", headers={"HX-Request": "true"}).text
    assert "<html" not in parcial and "Licencia 3000" in parcial and "AA111AA" in parcial
    assert "no tiene licencias" in client.get(f"/ordenes/unidades?entidad_id={vacio.id}").text
    assert client.get("/ordenes/unidades").status_code == 200


def test_desde_la_licencia_con_una_unidad_viene_preseleccionada(client, admin, db):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    db.commit()
    entrar(client)
    html = client.get(f"/ordenes/nueva?licencia_id={l.id}").text
    assert f'<option value="{a.id}" selected>' in html and 'value="3000"' in html and "Carlos Test" in html   # trae el titular


def test_editar_la_orden_desde_la_pantalla(client, admin, db):
    c = cliente(db)
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)            # nació sin nada
    db.commit()
    t = entrar(client)
    html = client.get(f"/ordenes/{o.id}").text
    assert "Licencia, vehículo, taxímetro y cliente de esta orden" in html and '<span class="etiqueta ambar">sin licencia</span>' in html
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    db.commit()
    r = client.post(f"/ordenes/{o.id}/vinculos", data={"csrf_token": t, "entidad_id": c.id, "unidad": a.id}, follow_redirects=True)
    assert "Datos de la orden actualizados" in r.text
    db.expire_all()
    o = db.get(OrdenTrabajo, o.id)
    assert (o.licencia_id, o.vehiculo_id, o.equipo_id) == (l.id, v.id, e.id)             # queda guardado y asociado
    assert '<span class="etiqueta ambar">sin licencia</span>' not in client.get(f"/ordenes/{o.id}").text
    # elegir la licencia a mano también la asocia
    o2 = ordenes.crear(db, {"entidad_id": c.id, "tipo": "diagnostico", "unidad": f"lic-{l.id}"}, admin)
    o2.licencia_id = None
    db.commit()
    client.post(f"/ordenes/{o2.id}/vinculos", data={"csrf_token": t, "entidad_id": c.id, "licencia_id": l.id}, follow_redirects=True)
    db.expire_all()
    assert db.get(OrdenTrabajo, o2.id).licencia_id == l.id


def test_la_licencia_asociada_aparece_en_el_listado_y_en_la_licencia(client, admin, db):
    c = cliente(db)
    l, v, e, a = licencia_con_unidad(db, admin, c, "3000", "AA111AA", "90001")
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    db.commit()
    entrar(client)
    assert "3000" in client.get("/ordenes").text and o.numero in client.get(f"/ordenes?q=3000").text
    assert o.numero in client.get(f"/equipos/{e.id}").text                              # la orden figura en la ficha del taxímetro
