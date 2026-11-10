"""Regresión: presupuesto creado desde la orden (vinculado) + pago, con la orden sin renglones."""
import pytest

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import OrdenTrabajo
from app.services import entidades, ordenes, pagos, presupuestos
from tests.conftest import hacer_login, token_csrf


def escenario(db, admin):
    cli = entidades.crear(db, {"nombre": "Carlos", "apellido": "Test"})
    o = ordenes.crear(db, {"entidad_id": cli.id, "tipo": "reparacion"}, admin)
    p = presupuestos.crear(db, {"entidad_id": cli.id, "orden_id": o.id, "modo_precio": "final"}, admin)
    presupuestos.agregar_item(db, p, {"tipo": "mano_obra", "descripcion": "Reparación", "precio": "40.000"}, admin)
    return cli, o, p


def test_el_presupuesto_vinculado_no_carga_la_orden_por_si_solo(db, admin):
    _, o, p = escenario(db, admin)
    assert p.orden_id == o.id and p.total_centavos == 4000000 and o.total_centavos == 0     # el total sale de los renglones


def test_se_puede_cargar_un_presupuesto_que_nacio_vinculado_a_la_orden(db, admin):
    _, o, p = escenario(db, admin)
    presupuestos.cambiar_estado(db, p, "aprobado", admin)
    assert ordenes.copiar_desde_presupuesto(db, o, p, admin) == 1
    assert o.total_centavos == 4000000
    pagos.registrar(db, orden_id=o.id, monto="40.000", actor=admin)
    assert pagos.saldo_orden(db, o) == {"total": 4000000, "pagado": 4000000, "saldo": 0}


def test_no_se_carga_dos_veces_ni_sobre_una_orden_con_renglones(db, admin):
    _, o, p = escenario(db, admin)
    presupuestos.cambiar_estado(db, p, "aprobado", admin)
    ordenes.copiar_desde_presupuesto(db, o, p, admin)
    with pytest.raises(ErrorValidacion, match="ya tiene renglones"):
        ordenes.copiar_desde_presupuesto(db, o, p, admin)
    assert o.total_centavos == 4000000                                                      # no se duplicó


def test_no_se_entrega_una_orden_vacia_con_presupuesto_aprobado_vinculado(db, admin):
    _, o, p = escenario(db, admin)
    presupuestos.cambiar_estado(db, p, "aprobado", admin)
    assert any("presupuesto" in f.lower() for f in ordenes.faltantes_para_entregar(db, o))
    with pytest.raises(ErrorValidacion, match="presupuesto aprobado"):
        ordenes.cambiar_estado(db, o, "entregado", admin)
    ordenes.copiar_desde_presupuesto(db, o, p, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)                                       # ya con renglones, se puede


def test_orden_sin_presupuesto_puede_entregarse_en_cero(db, admin):
    """Un trabajo sin cargo (garantía, por ejemplo) sigue pudiendo entregarse."""
    cli = entidades.crear(db, {"nombre": "Ana", "apellido": "Test"})
    o = ordenes.crear(db, {"entidad_id": cli.id, "tipo": "diagnostico"}, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    assert o.cerrada


def test_pantalla_explica_y_permite_cargar_el_presupuesto(client, admin, db):
    cli, o, p = escenario(db, admin)
    presupuestos.cambiar_estado(db, p, "enviado", admin)
    db.commit()
    assert hacer_login(client).status_code == 303
    t = token_csrf(client)
    html = client.get(f"/ordenes/{o.id}").text
    assert "todavía no tiene renglones" in html and "40.000,00" in html                      # avisa y muestra el presupuestado
    assert "Cargar un presupuesto aprobado" not in html                                      # aún no está aprobado
    client.post(f"/presupuestos/{p.id}/estado", data={"csrf_token": t, "estado": "aprobado"})
    html = client.get(f"/ordenes/{o.id}").text
    assert "Cargar un presupuesto aprobado" in html and p.numero in html                     # aparece aunque nació vinculado
    r = client.post(f"/ordenes/{o.id}/copiar-presupuesto", data={"csrf_token": t, "presupuesto_id": p.id}, follow_redirects=True)
    assert "Renglones del presupuesto cargados" in r.text
    db.expire_all()
    assert db.get(OrdenTrabajo, o.id).total_centavos == 4000000


def test_pago_con_orden_vacia_se_muestra_como_anticipo_no_como_a_favor(client, admin, db):
    _, o, p = escenario(db, admin)
    db.commit()
    assert hacer_login(client).status_code == 303
    t = token_csrf(client)
    client.post("/pagos", data={"csrf_token": t, "orden_id": o.id, "monto": "40.000"})
    html = client.get(f"/ordenes/{o.id}").text
    assert "Anticipo recibido" in html and "a favor del cliente" not in html
