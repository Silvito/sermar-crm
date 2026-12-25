"""Orden de trabajo más simple (0.9.0): cuatro estados, pantalla por bloques y texto del certificado. Datos ficticios."""
import re

import pytest
from sqlalchemy import text

from app.core.errores import ErrorValidacion
from app.models.constantes import EstadoOrden
from app.services import certificado_orden, dashboard, entidades, inventario, ordenes, pagos
from tests.conftest import hacer_login, token_csrf

VIEJOS = {"en_diagnostico": "ingresado", "presupuestado": "ingresado", "esperando_aprobacion": "ingresado",
          "aprobado": "ingresado", "esperando_repuestos": "en_reparacion"}


def crear(db, admin, estado=None, nombre="Prueba"):
    c = entidades.crear(db, {"nombre": nombre, "apellido": "Ficticia"})
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    if estado:                                   # como quedó en la base con una versión anterior
        db.execute(text("UPDATE ordenes_trabajo SET estado = :e WHERE id = :i"), {"e": estado, "i": o.id})
        db.refresh(o)
    return o


def entrar(client, usuario="admin"):
    assert hacer_login(client, usuario).status_code == 303
    return token_csrf(client)


def pasos(html):
    """(estado actual, estados que se pueden apretar) de la fila de estados."""
    fila = re.search(r'<div class="pasos".*?</div>', html, re.S)[0]
    return re.search(r'aria-current="step">(.*?)<', fila), re.findall(r'name="estado" value="(\w+)"', fila)


def test_se_eligen_cuatro_estados_y_cancelar(db, admin):
    assert [EstadoOrden.NOMBRES[e] for e in EstadoOrden.ELEGIBLES] == ["Ingresado", "En reparación", "Listo para entregar",
                                                                         "Terminado"]
    o = crear(db, admin)
    for viejo in VIEJOS:
        with pytest.raises(ErrorValidacion, match="Estado inválido"):
            ordenes.cambiar_estado(db, o, viejo, admin)
    ordenes.cambiar_estado(db, o, "en_reparacion", admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    assert o.estado_legible == "Listo para entregar" and not o.cerrada and o.fecha_fin is None      # sigue abierta
    assert dashboard.indicadores(db)["ordenes_listas"] == 1
    ordenes.actualizar(db, o, {"trabajo_realizado": "Prueba"}, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert dashboard.indicadores(db)["ordenes_listas"] == 0
    assert o.estado_legible == "Terminado" and o.cerrada and o.fecha_fin
    with pytest.raises(ErrorValidacion, match=r"cerrada \(terminado\): no se puede modificar. Un administrador"):
        ordenes.actualizar(db, o, {}, admin)
    otra = crear(db, admin)
    ordenes.cambiar_estado(db, otra, "cancelado", admin)
    assert otra.estado_legible == "Cancelado" and otra.cerrada


@pytest.mark.parametrize("viejo,grupo", VIEJOS.items())
def test_estados_viejos_se_agrupan_sin_reescribirse(db, admin, viejo, grupo):
    o = crear(db, admin, viejo)
    assert o.estado == viejo and o.estado_grupo == grupo and not o.cerrada
    assert [x.id for x in ordenes.listar(db, estado=grupo).items] == [o.id]
    assert [x.id for x in ordenes.listar(db, abiertas=True).items] == [o.id]
    assert ordenes.listar(db, estado="entregado").total == 0
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.estado == "entregado"


def test_todos_los_estados_de_la_base_tienen_nombre():
    assert {EstadoOrden.grupo(e) for e in EstadoOrden.TODOS} == set(EstadoOrden.NOMBRES)
    repartidos = [x for g in EstadoOrden.NOMBRES for x in EstadoOrden.del_grupo(g)]
    assert sorted(repartidos) == sorted(EstadoOrden.TODOS)          # cada uno en un solo grupo


def test_pantalla_por_bloques_y_estados(client, admin, db):
    o = crear(db, admin, "esperando_repuestos")
    db.commit()
    t = entrar(client)
    html = client.get(f"/ordenes/{o.id}").text
    orden = [html.index(x) for x in ('class="pasos"', 'id="trabajo"', 'id="importe"', 'id="pago"', 'id="mas"',
                                     "Cancelar orden", "Eliminar orden")]
    assert orden == sorted(orden)
    actual, botones = pasos(html)
    assert actual[1] == "En reparación" and botones == ["ingresado", "listo_para_entregar", "entregado"]
    assert "figuraba como «Esperando repuestos»" in html
    assert '<div class="acciones"><a class="boton sec" href="/ordenes/%d/certificado"' % o.id in html
    r = client.post(f"/ordenes/{o.id}/editar", data={"csrf_token": t, "trabajo_realizado": "Cambio de tarifa",
                    "diagnostico": "", "observaciones": "", "tecnico_id": admin.id}, follow_redirects=True)
    assert "Datos guardados" in r.text and ">Cambio de tarifa</textarea>" in r.text
    r = client.post(f"/ordenes/{o.id}/items", data={"csrf_token": t, "tipo": "mano_obra", "descripcion": "Tarifa",
                    "cantidad": "1", "precio": "40.000"}, follow_redirects=True)
    assert 'class="debe pendiente">$ 40.000,00' in r.text
    r = client.post(f"/ordenes/{o.id}/estado", data={"csrf_token": t, "estado": "entregado"}, follow_redirects=True)
    assert pasos(r.text)[0][1] == "Terminado" and "Guardar trabajo" not in r.text and "Cancelar orden" not in r.text
    r = client.post("/pagos", data={"csrf_token": t, "orden_id": o.id, "monto": "40.000", "forma_pago": "efectivo"},
                    follow_redirects=True)                          # terminada y debiendo: se puede cobrar después
    assert 'class="debe saldado">$ 0,00' in r.text
    db.expire_all()
    assert pagos.saldo_orden(db, o)["saldo"] == 0 and o.estado == "entregado"


def test_el_operador_no_ve_botones_para_reabrir_ni_eliminar(client, admin, operador, db):
    o = crear(db, admin)
    ordenes.cambiar_estado(db, o, "entregado", operador)
    db.commit()
    entrar(client, operador.username)
    html = client.get(f"/ordenes/{o.id}").text
    assert pasos(html)[1] == [] and "solo un administrador puede volver a abrirla" in html and "Eliminar orden" not in html


def test_confirmaciones_de_la_orden(client, admin, db):
    o = crear(db, admin)
    ordenes.agregar_item(db, o, {"tipo": "mano_obra", "descripcion": "Prueba", "precio": "10"}, admin)
    db.commit()
    entrar(client)
    html = client.get(f"/ordenes/{o.id}").text
    formularios = {v: a for a, v in
                   re.findall(r'<form ([^>]*)>(?:(?!</form>).)*?name="estado" value="(\w+)"', html, re.S)}
    assert "data-confirmar" in formularios["entregado"] and "data-confirmar" in formularios["cancelado"]
    assert "data-confirmar" not in formularios["en_reparacion"] + formularios["listo_para_entregar"]
    assert re.search(r'/quitar" data-confirmar="¿Quitar', html)


def test_lista_e_inicio_usan_los_nombres_nuevos(client, admin, db):
    crear(db, admin, "esperando_repuestos")
    db.commit()
    entrar(client)
    lista = client.get("/ordenes?estado=en_reparacion").text
    filtro = re.search(r'<select name="estado".*?</select>', lista, re.S)[0]
    assert re.findall(r"<option[^>]*>(.*?)<", filtro) == ["Todos los estados", "Ingresado", "En reparación",
                                                               "Listo para entregar", "Terminado", "Cancelado"]
    assert 'class="estado e-en_reparacion">En reparación' in lista and "esperando repuestos" not in lista
    crear(db, admin, "listo_para_entregar")
    db.commit()
    assert re.search(r'estado=listo_para_entregar"><b>1</b><span>Listas para entregar', client.get("/").text)
    assert 'class="estado e-listo_para_entregar">Listo para entregar' in client.get("/ordenes?estado=listo_para_entregar").text


def test_certificado_toma_el_trabajo_realizado(db, admin):
    o = crear(db, admin)
    assert certificado_orden.datos_iniciales(db, o)["observaciones"] == "Reparación"
    o.trabajo_realizado = "  Cambio de tarifa \n"
    assert certificado_orden.datos_iniciales(db, o)["observaciones"] == "Cambio de tarifa"
    o.trabajo_realizado = "   "
    assert certificado_orden.datos_iniciales(db, o)["observaciones"] == "Reparación"


def test_orden_cancelada_no_dice_que_debe(client, admin, db):
    o = crear(db, admin)
    ordenes.agregar_item(db, o, {"tipo": "mano_obra", "descripcion": "Prueba", "precio": "40.000"}, admin)
    ordenes.cambiar_estado(db, o, "cancelado", admin)
    db.commit()
    entrar(client)
    html = client.get(f"/ordenes/{o.id}").text
    assert re.search(r'class="debe ">\$ 0,00<', html) and "<strong>$ 0,00</strong>" in html
    assert re.search(r"Total de la orden</dt><dd>\$ 40.000,00", html)            # el importe cargado se sigue viendo


def test_cancelar_avisa_si_hay_repuestos_cargados(client, admin, db):
    p = inventario.crear(db, {"codigo": "P-1", "nombre": "Cable", "costo": "1", "precio_venta": "2", "stock_inicial": "5",
                              "stock_minimo": "0"}, admin)
    o = crear(db, admin)
    db.commit()
    entrar(client)
    assert "no vuelven solos al stock" not in client.get(f"/ordenes/{o.id}").text
    ordenes.agregar_item(db, o, {"tipo": "producto", "producto_id": p.id, "cantidad": "2"}, admin)
    db.commit()
    assert "no vuelven solos al stock" in client.get(f"/ordenes/{o.id}").text


def test_al_adjuntar_un_archivo_queda_a_la_vista(client, admin, db):
    o = crear(db, admin)
    db.commit()
    t = entrar(client)
    abierto = r'id="mas" open>'
    assert not re.search(abierto, client.get(f"/ordenes/{o.id}").text)
    r = client.post(f"/adjuntos/nuevo/orden/{o.id}", data={"csrf_token": t}, follow_redirects=True,
                    files={"archivo": ("nota.txt", b"prueba")})
    assert "Archivo adjuntado" in r.text and re.search(abierto, r.text) and "nota.txt" in r.text
