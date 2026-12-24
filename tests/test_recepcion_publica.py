"""Recepción digital por HTTP: formulario público (sin login), aplicación pública separada y panel interno.
Datos ficticios: patentes ZZ…, teléfonos con 499 después del código de área."""
import html
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api import recepcion_publica
from app.core.config import cargar_settings, guardar_settings
from app.main import crear_app_publica
from app.models import OrdenTrabajo, Recepcion
from app.models.constantes import EstadoRecepcion as ER
from app.services import recepciones as svc
from tests.conftest import TALLER_PRUEBA, hacer_login, token_csrf
from tests.test_recepciones import DATOS, unidad

FORM = {k: v for k, v in DATOS.items() if k != "relacion_detalle"}


@pytest.fixture(autouse=True)
def sin_espera(monkeypatch):
    """En las pruebas no se esperan los segundos mínimos de llenado (hay una prueba específica)."""
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 0)


@pytest.fixture()
def pub(sistema):
    """Cliente de la APLICACIÓN PÚBLICA (la única que sirve el formulario), con la recepción habilitada."""
    habilitar(True)
    with TestClient(crear_app_publica()) as c:
        yield c


def habilitar(valor: bool = True) -> None:
    """Habilitación administrativa (en la base) directamente, para preparar las pruebas."""
    from sqlalchemy import text
    from app.core import db as dbmod
    with dbmod.session_scope() as s:
        s.execute(text("UPDATE recepcion_habilitacion SET habilitada = :h WHERE id = 1"), {"h": valor})


def valor(pagina: str, nombre: str) -> str:
    return html.unescape(re.search(rf'name="{nombre}" value="([^"]*)"', pagina).group(1))


def revisar(client, datos=None, **extra):
    p = client.get("/recepcion")
    form = {"csrf_token": valor(p.text, "csrf_token"), "inicio": valor(p.text, "inicio"),
            **(FORM if datos is None else datos), **extra}
    return client.post("/recepcion/revisar", data=form)


def confirmar(client, revision, acepto=True, **extra):
    data = {"csrf_token": valor(revision.text, "csrf_token"), "comprobante": valor(revision.text, "comprobante"), **extra}
    if acepto:
        data["acepto"] = "1"
    return client.post("/recepcion/confirmar", data=data, follow_redirects=False)


def cantidad(db) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(Recepcion))


# ------------------------------------------------------------------ formulario público

def test_formulario_publico_sin_login(pub):
    r = pub.get("/recepcion", follow_redirects=False)
    assert r.status_code == 200 and "login" not in r.headers.get("location", "")
    for campo in ("licencia", "patente", "nombre", "telefono", "relacion", "relacion_detalle"):
        assert f'name="{campo}"' in r.text
    for texto in ("Titular de la licencia", "Chofer", "Familiar del titular", "Empleado / Representante", "Otro"):
        assert texto in r.text
    assert html.escape(svc.AVISO_WHATSAPP, quote=False) in r.text        # aviso junto al teléfono, antes de enviar
    assert 'data-mostrar-si="relacion"' in r.text and "onchange" not in r.text
    assert r.headers["Cache-Control"] == "no-store" and "script-src" not in r.headers["Content-Security-Policy"]


def test_sin_datos_del_taller_el_formulario_no_se_ofrece(pub, sistema):
    sistema.taller_file.unlink()
    r = pub.get("/recepcion")
    assert r.status_code == 503 and 'name="licencia"' not in r.text


def test_errores_de_validacion_no_guardan_nada(pub, db):
    r = revisar(pub, {**FORM, "telefono": "99999", "nombre": "Solo"})
    assert r.status_code == 422
    assert "El número no parece correcto" in r.text and "también tu apellido" in r.text
    assert 'value="ZZ 111 ZZ"' in r.text                                 # conserva lo que escribió
    r = revisar(pub, dict.fromkeys(FORM, ""))
    assert r.status_code == 422 and r.text.count('aria-invalid="true"') == 5
    assert cantidad(db) == 0


def test_otro_sin_detalle_se_rechaza_en_el_servidor(pub, db):
    r = revisar(pub, {**FORM, "relacion": "otro"})
    assert r.status_code == 422 and "Contanos cuál es tu relación" in r.text
    r = revisar(pub, {**FORM, "relacion": "inventada"})
    assert r.status_code == 422 and "Elegí tu relación" in r.text


def test_revision_muestra_los_datos_y_no_guarda(pub, db):
    r = revisar(pub, {**FORM, "relacion": "otro", "relacion_detalle": "Vecino <b>del titular</b>"})
    assert r.status_code == 200
    for dato in ("71", "ZZ 111 ZZ", "Prueba Entregador", DATOS["telefono"]):
        assert dato in r.text
    assert "Vecino &lt;b&gt;del titular&lt;/b&gt;" in r.text and "<b>del titular</b>" not in r.text   # sin XSS
    assert html.escape(svc.TEXTO_REVISION, quote=False) in r.text
    assert "Volver y corregir" in r.text and "Confirmar y enviar" in r.text
    assert TALLER_PRUEBA["cuit"] in r.text and "25.326" in r.text                # aviso con los datos configurados
    assert cantidad(db) == 0


def test_volver_y_corregir_trae_los_datos_sin_guardar(pub, db):
    rev = revisar(pub)
    r = pub.post("/recepcion/corregir", data={"csrf_token": valor(rev.text, "csrf_token"),
                                                 "comprobante": valor(rev.text, "comprobante")})
    assert r.status_code == 200 and 'value="Prueba Entregador"' in r.text and "Continuar y revisar" in r.text
    assert cantidad(db) == 0


def test_abandonar_o_no_aceptar_no_guarda(pub, db):
    rev = revisar(pub)
    r = confirmar(pub, rev, acepto=False)
    assert r.status_code == 422 and "aviso de privacidad" in r.text
    assert cantidad(db) == 0                                  # abandonar: simplemente no se confirma


def test_envio_confirmado_registra_una_sola_vez(pub, db, admin):
    unidad(db, admin, whatsapp="297 499-0002")
    db.commit()
    rev = revisar(pub)
    r = confirmar(pub, rev)
    assert r.status_code == 303 and r.headers["location"] == "/recepcion/listo"
    listo = pub.get("/recepcion/listo")
    assert "¡Datos registrados correctamente!" in listo.text and "Titular1" not in listo.text
    assert "Recepción N.º" not in listo.text                  # no muestra información interna
    assert pub.get("/recepcion/listo", follow_redirects=False).status_code == 303   # no se vuelve a mostrar
    assert confirmar(pub, rev).status_code == 303          # doble toque
    assert cantidad(db) == 1
    rec = db.scalar(select(Recepcion))
    assert rec.estado == ER.PENDIENTE and rec.aviso_version == svc.AVISO_VERSION
    assert TALLER_PRUEBA["cuit"] in rec.aviso_texto


def test_respuesta_publica_igual_exista_o_no_la_licencia(pub, db, admin):
    unidad(db, admin, whatsapp="297 499-0001")
    db.commit()
    existe = revisar(pub)
    no_existe = revisar(pub, {**FORM, "licencia": "79"})
    assert "Titular1" not in existe.text and "Titular1" not in no_existe.text
    quitar = lambda t: re.sub(r'value="[^"]*"', "", t).replace("71", "").replace("79", "")
    assert quitar(existe.text) == quitar(no_existe.text)
    a = pub.get(confirmar(pub, existe).headers["location"]).text
    b = pub.get(confirmar(pub, no_existe).headers["location"]).text
    assert a == b


def test_comprobante_alterado_o_sin_csrf_no_guarda(pub, db):
    rev = revisar(pub)
    r = pub.post("/recepcion/confirmar", data={"csrf_token": valor(rev.text, "csrf_token"), "acepto": "1",
                                                  "comprobante": valor(rev.text, "comprobante")[:-3] + "AAA"})
    assert r.status_code == 400 and "venció" in r.text
    r = pub.post("/recepcion/confirmar", data={"comprobante": valor(rev.text, "comprobante"), "acepto": "1"})
    assert r.status_code == 400
    p = pub.get("/recepcion")
    r = pub.post("/recepcion/revisar", data={**FORM, "inicio": valor(p.text, "inicio")})
    assert r.status_code == 400
    assert cantidad(db) == 0


def test_campo_trampa_y_tiempo_minimo(pub, db, monkeypatch):
    r = revisar(pub, **{recepcion_publica.CAMPO_TRAMPA: "http://spam.invalid"})
    assert r.status_code == 400 and "Confirmar y enviar" not in r.text
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 60)
    r = revisar(pub)
    assert r.status_code == 400 and "Confirmar y enviar" not in r.text
    assert cantidad(db) == 0


def test_limite_de_envios(pub, db, monkeypatch):
    from app.services.limite import Limite
    pedido = pub.get("/recepcion")
    pub.app.state.proteccion_recepcion.envios = Limite(maximo=2, segundos=600)
    for n in range(2):
        assert confirmar(pub, revisar(pub, {**FORM, "telefono": f"297 499-000{n + 1}"})).status_code == 303
    r = confirmar(pub, revisar(pub, {**FORM, "telefono": "297 499-0007"}))
    assert r.status_code == 429 and pedido.status_code == 200
    assert cantidad(db) == 2


def test_endpoints_publicos_no_consultan_recepciones(client, db, pub):
    confirmar(pub, revisar(pub))
    for url in ("/recepcion/1", "/recepcion/listar", "/recepcion?id=1"):
        r = pub.get(url, follow_redirects=False)
        assert "Prueba Entregador" not in r.text
    assert client.get("/recepciones", follow_redirects=False).headers["location"].startswith("/login")
    assert client.get("/recepciones/1", follow_redirects=False).headers["location"].startswith("/login")
    assert client.post("/recepciones/1/estado", data={"estado": "cancelada"}, follow_redirects=False).status_code in (303, 401, 403)
    db.expire_all()
    assert db.scalar(select(Recepcion)).estado != ER.CANCELADA


# ------------------------------------------------------------------ aplicación pública separada

def test_aplicacion_publica_solo_expone_el_formulario(sistema, admin, db):
    habilitar(True)
    with TestClient(crear_app_publica()) as pub:
        assert pub.get("/", follow_redirects=False).headers["location"] == "/recepcion"
        for url in ("/login", "/recepciones", "/ordenes", "/clientes", "/api/backups", "/salud", "/docs",
                    "/recepciones/qr.png"):
            assert pub.get(url, follow_redirects=False).status_code == 404, url
        assert pub.post("/login", data={"username": "admin", "password": "x"}).status_code in (404, 405)
        rev = revisar(pub)
        assert confirmar(pub, rev).status_code == 303
        assert "sermar_sesion" not in pub.cookies and "sermar_recepcion" in pub.cookies
        grande = pub.post("/recepcion/revisar", data={"nombre": "x" * 40000})
        assert grande.status_code == 413
        assert pub.get("/static/css/app.css").status_code == 200
    assert cantidad(db) == 1


def test_aplicacion_publica_no_arranca_con_la_base_desactualizada(sistema):
    from alembic import command
    from app.core.migraciones import _config
    command.downgrade(_config(), "0005")
    with pytest.raises(RuntimeError, match="no está actualizada"):
        with TestClient(crear_app_publica()):
            pass


# ------------------------------------------------------------------ panel interno

def _recepcion_por_web(pub, **cambios):
    confirmar(pub, revisar(pub, {**FORM, **cambios}))


def test_panel_lista_busca_y_filtra(client, db, admin, operador, pub):
    unidad(db, admin, whatsapp="297 499-0002")
    db.commit()
    _recepcion_por_web(pub)
    _recepcion_por_web(pub, licencia="79", nombre="Otra Persona", telefono="297 499-0003", patente="ZZ 999 ZZ")
    hacer_login(client, "operador")
    r = client.get("/recepciones")
    assert r.status_code == 200 and "Prueba Entregador" in r.text and "Otra Persona" in r.text
    for q, esperado, ausente in (("79", "Otra Persona", "Prueba Entregador"), ("ZZ999", "Otra Persona", "Prueba Entregador"),
                                 ("2974990002", "Prueba Entregador", "Otra Persona"), ("entregador", "Prueba Entregador", "Otra Persona")):
        t = client.get("/recepciones", params={"q": q}, headers={"HX-Request": "true"}).text
        assert esperado in t and ausente not in t, q
    t = client.get("/recepciones", params={"estado": ER.PARA_REVISAR}).text
    assert "Otra Persona" in t and "Prueba Entregador" not in t
    assert 'href="/recepciones"' in client.get("/").text                    # está en el menú


def test_panel_flujo_completo_hasta_la_orden(client, db, admin, pub):
    unidad(db, admin, whatsapp="297 499-0001")                # teléfono distinto: queda para revisar
    db.commit()
    _recepcion_por_web(pub)
    rid = db.scalar(select(Recepcion.id))
    hacer_login(client)
    csrf = token_csrf(client)
    d = client.get(f"/recepciones/{rid}")
    assert "distinto del que figura en la ficha" in d.text and "Prueba Titular1" in d.text
    r = client.post(f"/recepciones/{rid}/estado", data={"estado": ER.LISTA, "csrf_token": csrf}, follow_redirects=False)
    assert r.status_code == 303
    d = client.get(f"/recepciones/{rid}")
    assert "Generar Orden de Trabajo" in d.text
    selector = re.search(r'<select name="tipo">(.*?)</select>', d.text, re.S).group(1)
    assert re.findall(r'value="(\w+)"', selector) == ["reparacion", "diagnostico", "instalacion"]
    assert re.search(r'value="reparacion" selected', selector)
    r = client.post(f"/recepciones/{rid}/generar-ot", data={"tipo": "reparacion", "csrf_token": csrf},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/ordenes/")
    orden = client.get(r.headers["location"])
    assert f"/recepciones/{rid}" in orden.text and "2974990002" in orden.text
    r = client.post(f"/recepciones/{rid}/generar-ot", data={"tipo": "reparacion", "csrf_token": csrf})
    assert "ya generó" in r.text
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(OrdenTrabajo)) == 1
    assert db.get(Recepcion, rid).estado == ER.OT_GENERADA


def test_panel_post_sin_csrf_es_rechazado(client, db, admin, pub):
    _recepcion_por_web(pub)
    hacer_login(client)
    r = client.post("/recepciones/1/estado", data={"estado": ER.CANCELADA, "motivo": "x"})
    assert r.status_code == 403
    db.expire_all()
    assert db.scalar(select(Recepcion)).estado != ER.CANCELADA


def test_panel_operador_no_reabre_canceladas_ni_configura_el_qr(client, db, admin, operador, pub):
    _recepcion_por_web(pub)
    hacer_login(client, "operador")
    csrf = token_csrf(client)
    client.post("/recepciones/1/estado", data={"estado": ER.CANCELADA, "motivo": "Prueba", "csrf_token": csrf})
    r = client.post("/recepciones/1/estado", data={"estado": ER.PARA_REVISAR, "motivo": "x", "csrf_token": csrf})
    assert "Solo un administrador" in r.text
    r = client.post("/recepciones/direccion", data={"csrf_token": csrf})
    assert r.status_code == 403 and cargar_settings()["recepcion_hostname"] == ""
    assert client.post("/recepciones/qr", data={"url": "https://panel.ejemplo.invalid/recepcion",
                                               "csrf_token": csrf}).status_code == 405


def test_qr_sale_del_nombre_verificado_y_no_se_escribe_a_mano(client, admin):
    """El QR apunta a https://NOMBRE/recepcion armado desde el nombre de Tailscale guardado. No hay forma de cargar
    una dirección a mano, y sin nombre válido no hay QR."""
    from app.core.config import guardar_settings
    from app.core.errores import ErrorValidacion
    hacer_login(client)
    csrf = token_csrf(client)
    assert client.get("/recepciones/qr.png").status_code == 409            # sin dirección no hay QR
    assert client.get("/recepciones/cartel").status_code == 409
    assert "Todavía no se verificó" in client.get("/recepciones/qr").text
    assert client.post("/recepciones/qr", data={"url": "https://panel.ejemplo.invalid/recepcion",
                                               "csrf_token": csrf}).status_code == 405
    for mala in ("https://x.ts.net/recepcion", "panel.ejemplo.invalid", "localhost", "127.0.0.1", "a b.tail1.ts.net",
                 "-x.tailzz0000.ts.net", "x.tailzz0000.ts.net/otra", "x..ts.net"):
        with pytest.raises(ErrorValidacion):
            guardar_settings({"recepcion_hostname": mala})
    host = "sermar-prueba.tailzz0000.ts.net"
    guardar_settings({"recepcion_hostname": host})
    url = f"https://{host}/recepcion"
    pagina = client.get("/recepciones/qr").text
    assert url in pagina and "Descargar PNG" in pagina and "Túnel detenido" in pagina      # se ve con el túnel cerrado
    assert "Túnel activo" not in pagina
    png = client.get("/recepciones/qr.png?descargar=1")
    assert png.content[:8] == b"\x89PNG\r\n\x1a\n" and "attachment" in png.headers["Content-Disposition"]
    svg = client.get("/recepciones/qr.svg")
    assert svg.headers["content-type"].startswith("image/svg+xml") and b"<svg" in svg.content
    assert url in client.get("/recepciones/cartel").text


def test_qr_codifica_exactamente_la_direccion_del_formulario(sistema):
    """Lo que lleva el QR es la URL estable con la ruta /recepcion (se compara con el QR generado de esa URL)."""
    import segno
    from app.core.config import guardar_settings
    from app.services import qr
    host = "sermar-prueba.tailzz0000.ts.net"
    guardar_settings({"recepcion_hostname": host})
    assert qr.url_publica() == "https://sermar-prueba.tailzz0000.ts.net/recepcion"
    esperado = segno.make("https://sermar-prueba.tailzz0000.ts.net/recepcion", error="m", micro=False)
    import io
    salida = io.BytesIO()
    esperado.save(salida, kind="svg", scale=10, border=4, dark="#000", light="#fff", xmldecl=False,
                  title="Formulario de recepción")
    assert qr.svg(qr.url_publica()) == salida.getvalue()
    archivo = sistema.settings_file                                         # nombre inválido (backup editado)
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos["recepcion_hostname"] = "panel.ejemplo.invalid"
    archivo.write_text(json.dumps(datos), encoding="utf-8")
    assert qr.url_publica() == ""


def test_la_orden_muestra_el_contacto_de_la_recepcion(client, db, admin):
    from tests.test_recepciones import ER, recibir, svc, unidad
    unidad(db, admin, whatsapp="297 499-0001")
    r = recibir(db, telefono="297 499-0009")
    svc.cambiar_estado(db, r, ER.LISTA, None, admin)
    orden = svc.generar_ot(db, r, {}, admin)
    db.commit()
    hacer_login(client)
    pagina = client.get(f"/ordenes/{orden.id}").text
    assert "2974990009" in pagina and f'href="/recepciones/{r.id}"' in pagina
