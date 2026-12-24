"""Una licencia (y su titular) puede tener varios vehículos y varios taxímetros en servicio a la vez."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import AlertaRevision, Asignacion
from app.services import asignaciones, entidades, equipos, licencias, ordenes, precintos, propiedad, vehiculos
from tests.conftest import hacer_login, token_csrf

HOY = date.today()
AYER = HOY - timedelta(days=1)
ANTES = HOY - timedelta(days=60)


def base(db, admin, n_unidades=2, numero="10"):
    """Un titular con una licencia y n unidades (vehículo + taxímetro cada una)."""
    t = entidades.crear(db, {"nombre": "Ana", "apellido": "Flota"})
    l = licencias.crear(db, {"numero": numero, "titular_id": t.id, "fecha_alta": "2020-01-01"})
    unidades = []
    for i in range(n_unidades):
        v = vehiculos.crear(db, {"patente": f"AA{numero}{i}BB", "marca": "Toyota"})
        e = equipos.crear(db, {"id_reloj": f"{numero}{i}", "marca": "FUL-MAR"})
        a = asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin,
                                 precinto_numero=f"P{numero}{i}", agregar=True)
        unidades.append((a, v, e))
    return t, l, unidades


def test_varias_unidades_vigentes_a_la_vez(db, admin):
    t, l, u = base(db, admin, 3)
    vig = asignaciones.unidades_vigentes(db, l.id)
    assert len(vig) == 3 and {a.equipo_id for a, _, _ in u} == {a.equipo_id for a in vig}
    for _, _, e in u:
        assert propiedad.vigente(db, e.id).entidad_id == t.id                     # el titular es dueño de todos
        assert precintos.ultimo(db, e.id) is not None and e.ubicacion == "en_vehiculo"
    assert len(entidades.unidades_de(db, t.id)) == 3


def test_titular_con_varias_licencias_cada_una_con_varias_unidades(db, admin):
    t, l1, _ = base(db, admin, 2, "10")
    l2 = licencias.crear(db, {"numero": "11", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v, e = vehiculos.crear(db, {"patente": "ZZ111ZZ"}), equipos.crear(db, {"id_reloj": "999"})
    asignaciones.cambiar(db, l2, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin, precinto_numero="PX", agregar=True)
    assert len(entidades.unidades_de(db, t.id)) == 3 and len(entidades.licencias_de(db, t.id)) == 2


def test_cambiar_sin_indicar_unidad_con_varias_pide_elegir(db, admin):
    _, l, u = base(db, admin, 2)
    nuevo = vehiculos.crear(db, {"patente": "NN123NN"})
    with pytest.raises(ErrorValidacion, match="elija cuál modificar"):
        asignaciones.cambiar(db, l, vehiculo_id=nuevo.id, equipo_id=None, fecha=None, actor=admin)
    with pytest.raises(ErrorValidacion, match="no ambas"):
        asignaciones.cambiar(db, l, vehiculo_id=nuevo.id, equipo_id=None, fecha=None, actor=admin,
                             asignacion_id=u[0][0].id, agregar=True)
    with pytest.raises(ErrorValidacion, match="no pertenece"):
        asignaciones.cambiar(db, l, vehiculo_id=nuevo.id, equipo_id=None, fecha=None, actor=admin, asignacion_id=99999)


def test_modificar_una_unidad_no_toca_las_otras(db, admin):
    _, l, u = base(db, admin, 2)
    (a1, v1, e1), (a2, v2, e2) = u
    nuevo_eq = equipos.crear(db, {"id_reloj": "555"})
    nueva = asignaciones.cambiar(db, l, vehiculo_id=v1.id, equipo_id=nuevo_eq.id, fecha=AYER, actor=admin,
                                 precinto_numero="PNUEVO", asignacion_id=a1.id)
    vig = {a.id for a in asignaciones.unidades_vigentes(db, l.id)}
    assert vig == {nueva.id, a2.id} and a1.fecha_fin == AYER                       # la otra unidad sigue igual
    assert precintos.ultimo(db, e1.id) is not None and e1.ubicacion == "taller"        # el equipo que salió se libera
    assert precintos.ultimo(db, e2.id).numero.startswith("P") and e2.ubicacion == "en_vehiculo"
    assert len(licencias.historial_asignaciones(db, l.id)) == 3                      # historial completo


def test_retirar_una_unidad_deja_las_demas(db, admin):
    _, l, u = base(db, admin, 3)
    asignaciones.retirar_unidad(db, l, u[1][0].id, AYER, admin)
    assert [a.id for a in asignaciones.unidades_vigentes(db, l.id)] == [u[0][0].id, u[2][0].id]
    assert precintos.ultimo(db, u[1][2].id) is not None                              # se conserva el último número
    assert u[1][0].fecha_fin == AYER


def test_mismo_taximetro_o_vehiculo_no_se_repite_dentro_de_la_licencia(db, admin):
    _, l, u = base(db, admin, 2)
    with pytest.raises(ErrorValidacion, match="otra unidad de esta misma licencia"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=u[0][2].id, fecha=None, actor=admin,
                             precinto_numero="PQ", agregar=True)
    with pytest.raises(ErrorValidacion, match="otra unidad de esta misma licencia"):
        asignaciones.cambiar(db, l, vehiculo_id=u[0][1].id, equipo_id=None, fecha=None, actor=admin, agregar=True)
    # tampoco con excepción de administrador: dentro de la misma licencia no tiene sentido
    with pytest.raises(ErrorValidacion, match="otra unidad de esta misma licencia"):
        asignaciones.cambiar(db, l, vehiculo_id=u[0][1].id, equipo_id=None, fecha=None, actor=admin, agregar=True,
                             motivo_excepcion="x")


def test_agregar_exige_algo_y_el_precinto_es_opcional(db, admin):
    _, l, _ = base(db, admin, 1)
    with pytest.raises(ErrorValidacion, match="Elija el vehículo o el taxímetro"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=None, fecha=None, actor=admin, agregar=True)
    e = equipos.crear(db, {"id_reloj": "777"})
    assert len(asignaciones.unidades_vigentes(db, l.id)) == 1                         # no quedó nada a medias
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=None, actor=admin, agregar=True)
    assert len(asignaciones.unidades_vigentes(db, l.id)) == 2 and precintos.ultimo(db, e.id) is None


def test_vehiculo_en_otra_licencia_sigue_requiriendo_excepcion(db, admin, operador):
    _, l1, u = base(db, admin, 1, "10")
    _, l2, _ = base(db, admin, 1, "20")
    with pytest.raises(ErrorValidacion, match="Un administrador puede autorizar"):
        asignaciones.cambiar(db, l2, vehiculo_id=u[0][1].id, equipo_id=None, fecha=None, actor=admin, agregar=True)
    nueva = asignaciones.cambiar(db, l2, vehiculo_id=u[0][1].id, equipo_id=None, fecha=None, actor=admin, agregar=True,
                                 motivo_excepcion="Turnos")
    assert asignaciones.excepciones_de(db, [nueva.id])


def test_cambio_de_titular_lleva_todos_los_taximetros(db, admin):
    ana, _, u = base(db, admin, 3)
    l = u[0][0].licencia
    beto = entidades.crear(db, {"nombre": "Beto", "apellido": "Nuevo"})
    licencias.cambiar_titular(db, l, beto.id, HOY, "transferencia", admin)
    for _, _, e in u:
        hist = equipos.historial_propiedad(db, e.id)
        assert [h.entidad_id for h in hist] == [beto.id, ana.id]                       # los tres cambiaron y conservan historial
    assert len(entidades.unidades_de(db, beto.id)) == 3 and entidades.unidades_de(db, ana.id) == []


def test_listado_una_fila_por_licencia_busca_en_todas_las_unidades(db, admin):
    _, l, u = base(db, admin, 3)
    pagina = licencias.listar(db)
    assert pagina.total == 1 and pagina.items[0][4] == 3                              # una fila, con la cantidad
    for _, v, e in u:                                                                  # se encuentra por CUALQUIER unidad
        assert licencias.listar(db, v.patente).total == 1
        assert licencias.listar(db, e.id_reloj).total == 1
    assert licencias.listar(db, "ZZZ999").total == 0


def test_orden_con_varias_unidades_no_adivina_cual(db, admin):
    t, l, u = base(db, admin, 2)
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "diagnostico"}, admin)
    assert o.vehiculo_id is None and o.equipo_id is None and o.entidad_id == t.id
    o2 = ordenes.crear(db, {"licencia_id": l.id, "tipo": "diagnostico", "equipo_id": u[1][2].id}, admin)
    assert o2.equipo_id == u[1][2].id
    ordenes.vincular(db, o, {"licencia_id": l.id, "equipo_id": u[0][2].id, "vehiculo_id": u[0][1].id}, admin)
    assert (o.equipo_id, o.vehiculo_id) == (u[0][2].id, u[0][1].id)
    _, l1, _ = base(db, admin, 1, "30")                                                # con una sola unidad se completa sola
    assert ordenes.crear(db, {"licencia_id": l1.id, "tipo": "diagnostico"}, admin).equipo_id is not None


def test_orden_cambio_de_tarifa_en_una_de_varias_unidades(db, admin):
    _, l, u = base(db, admin, 2)
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "cambio_tarifa", "equipo_id": u[1][2].id}, admin)
    ordenes.registrar_cambio_precinto(db, o, "NUEVO-1", admin)
    assert precintos.ultimo(db, u[1][2].id).numero == "NUEVO-1" and precintos.ultimo(db, u[0][2].id).numero.startswith("P")
    ordenes.cambiar_estado(db, o, "entregado", admin)


def test_orden_instalacion_agrega_unidad_nueva(db, admin):
    _, l, u = base(db, admin, 2)
    v, e = vehiculos.crear(db, {"patente": "NU111EV"}), equipos.crear(db, {"id_reloj": "888"})
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "instalacion"}, admin)
    ordenes.registrar_cambio_asignacion(db, o, vehiculo_id=v.id, equipo_id=e.id, fecha=None, actor=admin,
                                        precinto_numero="PNEW", agregar=True)
    assert len(asignaciones.unidades_vigentes(db, l.id)) == 3 and ordenes.faltantes_para_entregar(db, o) == []
    ordenes.cambiar_estado(db, o, "entregado", admin)


def test_orden_sobre_unidad_se_deduce_del_equipo_de_la_orden(db, admin):
    _, l, u = base(db, admin, 2)
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "cambio_taximetro", "equipo_id": u[0][2].id}, admin)
    nuevo = equipos.crear(db, {"id_reloj": "321"})
    ordenes.registrar_cambio_asignacion(db, o, vehiculo_id=u[0][1].id, equipo_id=nuevo.id, fecha=None, actor=admin, precinto_numero="PC")
    vig = asignaciones.unidades_vigentes(db, l.id)
    assert len(vig) == 2 and nuevo.id in {a.equipo_id for a in vig} and u[1][2].id in {a.equipo_id for a in vig}


# ---------------------------------------------------------------- pantallas
def entrar(client):
    assert hacer_login(client).status_code == 303
    return token_csrf(client)


def test_pantalla_de_licencia_muestra_y_gestiona_las_unidades(client, admin, db):
    t, l, u = base(db, admin, 2)
    db.commit()
    tok = entrar(client)
    html = client.get(f"/licencias/{l.id}").text
    assert "Unidades en servicio" in html and html.count("Modificar o retirar") == 2
    v, e = vehiculos.crear(db, {"patente": "WW999WW"}), equipos.crear(db, {"id_reloj": "4242"})
    db.commit()
    r = client.post(f"/licencias/{l.id}/asignacion", data={"csrf_token": tok, "agregar": "1", "vehiculo_id": v.id,
                                                          "equipo_id": e.id, "precinto": "PW1"}, follow_redirects=True)
    assert "Cambio registrado" in r.text and r.text.count("Modificar o retirar") == 3
    db.expire_all()
    assert len(asignaciones.unidades_vigentes(db, l.id)) == 3
    # sin indicar unidad y con varias: se rechaza y no cambia nada
    r = client.post(f"/licencias/{l.id}/asignacion", data={"csrf_token": tok, "vehiculo_id": v.id}, follow_redirects=True)
    assert "elija cuál modificar" in r.text
    a_retirar = u[0][0].id
    r = client.post(f"/licencias/{l.id}/retirar-unidad", data={"csrf_token": tok, "asignacion_id": a_retirar}, follow_redirects=True)
    assert "Unidad retirada" in r.text
    db.expire_all()
    assert len(asignaciones.unidades_vigentes(db, l.id)) == 2 and db.get(Asignacion, a_retirar).fecha_fin == HOY


def test_listado_y_ficha_del_cliente_con_varias_unidades(client, admin, db):
    t, l, u = base(db, admin, 3)
    db.commit()
    entrar(client)
    lista = client.get("/licencias").text
    assert "+2 unidades más" in lista
    assert u[2][1].patente in client.get(f"/licencias?q={u[2][1].patente}").text      # la unidad 3 se encuentra buscando
    ficha = client.get(f"/clientes/{t.id}").text
    assert "Vehículos y taxímetros en servicio" in ficha
    for _, v, e in u:
        assert v.patente in ficha and e.id_reloj in ficha


def test_formularios_de_orden_ofrecen_las_unidades(client, admin, db):
    _, l, u = base(db, admin, 2)
    o = ordenes.crear(db, {"licencia_id": l.id, "tipo": "instalacion"}, admin)
    db.commit()
    entrar(client)
    html = client.get(f"/ordenes/{o.id}").text
    assert "Agregar una unidad nueva a la licencia" in html and html.count("Unidad: ") == 2
