"""Recepción digital como servicio: habilitación, procesos y correcciones de la auditoría (A1-A3, M1-M3).

Las pruebas de procesos lanzan el supervisor REAL con el túnel SIMULADO inyectado desde código
(tests/ayudantes/supervisor_prueba.py; no se conecta a Internet), sobre la carpeta de datos temporal, una carpeta
de usuario temporal (credenciales ficticias) y puertos libres. Nunca usan data\\ ni los puertos 8000/8001/8002."""
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from starlette.requests import Request

from app.api import recepcion_publica
from app.core import procesos
from app.core.config import BASE_DIR, cargar_settings, guardar_settings, problemas_de_puertos
from app.core.errores import ErrorValidacion
from app.main import crear_app, crear_app_publica
from app.models import Recepcion, RegistroActividad
from app.services import servicio_recepcion as svc
from app.services.limite import Limite
from tests.conftest import hacer_login, token_csrf
from tests.test_recepcion_publica import FORM, confirmar, habilitar, revisar, valor

AYUDANTES = Path(__file__).parent / "ayudantes"
SUPERVISOR_PRUEBA = AYUDANTES / "supervisor_prueba.py"
SCRIPT = BASE_DIR / "scripts" / "recepcion.py"
TUNEL_ID = "11111111-1111-4111-9111-111111111111"            # ficticio
HOST = "recepcion.ejemplo.invalid"
ESPERA_REAL = recepcion_publica.TIEMPO_MINIMO + 0.3          # tomado antes de anularlo en las pruebas
solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="procesos propios de Windows")


@pytest.fixture(autouse=True)
def sin_espera(monkeypatch):
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 0)       # solo en este proceso (no en el servidor real)


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def contar(db) -> int:
    db.expire_all()
    return len(db.scalars(select(Recepcion.id)).all())


def escribir_credenciales(carpeta: Path, tunel_id: str = TUNEL_ID, contenido: str | None = None) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / f"{tunel_id}.json"
    archivo.write_text(contenido if contenido is not None else json.dumps(
        {"AccountTag": "ficticio", "TunnelSecret": "ficticio", "TunnelID": tunel_id}), encoding="utf-8")
    return archivo


@pytest.fixture()
def entorno(sistema, tmp_path, monkeypatch):
    """Puertos libres; carpeta de usuario temporal con credenciales ficticias; dirección pública de ejemplo."""
    puerto, metricas = puerto_libre(), puerto_libre()
    usuario = tmp_path / "usuario"
    monkeypatch.setenv("USERPROFILE", str(usuario))
    escribir_credenciales(usuario / ".cloudflared")
    modo, registro = tmp_path / "modo_tunel.txt", tmp_path / "registro_tunel.json"
    modo.write_text("normal", encoding="utf-8")
    monkeypatch.setenv("SERMAR_PRUEBA_TUNEL_MODO", str(modo))
    monkeypatch.setenv("SERMAR_PRUEBA_TUNEL_REGISTRO", str(registro))
    guardar_settings({"recepcion_puerto": puerto, "recepcion_puerto_metricas": metricas,
                      "recepcion_url_publica": f"https://{HOST}/recepcion"})
    return {"puerto": puerto, "metricas": metricas, "datos": sistema, "usuario": usuario, "modo": modo,
            "registro": registro, "cloudflared": usuario / ".cloudflared"}


def lanzar(*args, script=SUPERVISOR_PRUEBA) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, str(script), *args], cwd=str(BASE_DIR), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0)


def correr(*args, script=SCRIPT, timeout=90) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], cwd=str(BASE_DIR), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def esperar(condicion, segundos=60) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.25)
    return False


def listo(e) -> bool:
    return svc.leer_estado().get("fase") == "funcionando" and svc.servidor_funcionando(e["puerto"])


def responde(puerto: int, ruta: str = "/recepcion/salud") -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{puerto}{ruta}", timeout=1)
        return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def pids_registrados() -> list[int]:
    estado = svc.leer_estado()
    return [estado[c]["pid"] for c in ("supervisor", "servidor", "tunel") if estado.get(c)]


def todo_cerrado(e, pids) -> bool:
    return not responde(e["puerto"]) and not responde(e["metricas"], "/ready") and \
        not any(procesos.vivo(p) for p in pids) and not procesos.instancia_abierta(svc.nombre_instancia())


def cerrar(sup: subprocess.Popen) -> str:
    correr("detener")
    try:
        return sup.communicate(timeout=40)[0]
    except subprocess.TimeoutExpired:
        sup.kill()
        return sup.communicate()[0]


@pytest.fixture()
def ajeno():
    """Un proceso que NO es de la recepción digital (para probar que nunca se lo cierra)."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    yield p
    p.kill()
    p.wait()


class Http:
    """Cliente mínimo con cookies para el servidor público REAL (otro proceso)."""

    def __init__(self, puerto):
        import http.cookiejar

        class ComoElTunel(http.cookiejar.DefaultCookiePolicy):
            """El visitante entra por HTTPS (Cloudflare) y el túnel le habla a 127.0.0.1 por HTTP: la cookie «Secure»
            viaja. Este cliente habla HTTP directo, así que acepta devolverla igual."""
            def return_ok_secure(self, cookie, request):
                return True
        self.base = f"http://127.0.0.1:{puerto}"
        self.cookies = http.cookiejar.CookieJar(policy=ComoElTunel())
        self.abrir = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies)).open

    def pedir(self, ruta, datos=None):
        from urllib.parse import urlencode
        try:
            r = self.abrir(self.base + ruta, data=urlencode(datos).encode() if datos is not None else None, timeout=10)
            return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8")


def flujo_real(cliente: Http) -> tuple[int, str]:
    _, pagina = cliente.pedir("/recepcion")
    time.sleep(ESPERA_REAL)                                    # el servidor real exige el tiempo mínimo de llenado
    return cliente.pedir("/recepcion/revisar", {"csrf_token": valor(pagina, "csrf_token"),
                                                "inicio": valor(pagina, "inicio"), **FORM})


# ================================================================== procesos independientes (1, 2, 6)

def test_1_sermar_inicia_sin_recepcion_digital(entorno):
    with TestClient(crear_app(iniciar_scheduler=False)) as interno:
        assert interno.get("/recepcion").status_code == 404
        assert interno.post("/recepcion/confirmar", data={"acepto": "1"}).status_code in (403, 404, 405)
        assert interno.get("/salud").status_code == 200
    assert not any(getattr(r, "path", "").startswith("/recepcion/") or getattr(r, "path", "") == "/recepcion"
                   for r in crear_app(iniciar_scheduler=False).routes)
    assert not svc.servidor_funcionando(entorno["puerto"]) and not procesos.instancia_abierta(svc.nombre_instancia())


@solo_windows
def test_2_recepcion_se_inicia_sola_y_solo_publica_el_formulario(entorno):
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno)), sup.stdout.read() if sup.poll() is not None else "no arrancó"
        assert svc.estado_procesos()["supervisor"] and svc.estado_procesos()["tunel"] == "conectado"
        cliente = Http(entorno["puerto"])
        for ruta in ("/login", "/recepciones", "/ordenes", "/clientes", "/api/backups", "/docs"):
            assert cliente.pedir(ruta)[0] == 404, ruta
        ip_lan = socket.gethostbyname(socket.gethostname())
        if not ip_lan.startswith("127."):
            with socket.socket() as s:
                s.settimeout(1)
                assert s.connect_ex((ip_lan, entorno["puerto"])) != 0
        pids = pids_registrados()
    finally:
        salida = cerrar(sup)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15), salida
    assert svc.leer_estado() == {}


@solo_windows
def test_6_con_el_servidor_detenido_no_hay_acceso_aunque_este_habilitada(entorno, admin, client):
    habilitar(True)
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        assert Http(entorno["puerto"]).pedir("/recepcion")[0] == 200
    finally:
        cerrar(sup)
    assert svc.habilitada() is True and not responde(entorno["puerto"], "/recepcion")
    assert client.get("/recepcion").status_code == 404
    hacer_login(client)
    pagina = client.get("/recepciones/servicio").text
    assert "HABILITADA" in pagina and "detenido" in pagina and "los clientes no pueden entrar" in pagina


# ================================================================== habilitación (3, 4, 5, 7, 8, 9)

def test_3_deshabilitada_no_muestra_ni_acepta_envios(entorno, db):
    habilitar(True)
    with TestClient(crear_app_publica()) as pub:
        rev = revisar(pub)
        habilitar(False)
        f = pub.get("/recepcion")
        assert f.status_code == 503 and 'name="licencia"' not in f.text and "no está recibiendo" in f.text
        assert pub.post("/recepcion/revisar", data=FORM).status_code == 503
        assert pub.post("/recepcion/corregir", data={"comprobante": "x"}).status_code == 503
        assert confirmar(pub, rev).status_code == 503
        assert pub.get("/recepcion/salud").status_code == 200
    assert contar(db) == 0


def test_3b_si_no_se_puede_leer_se_considera_deshabilitada(entorno, monkeypatch):
    habilitar(True)
    assert svc.habilitada()

    def roto(_db):
        raise RuntimeError("base no disponible")
    monkeypatch.setattr(svc, "_leer_habilitada", roto)
    assert svc.habilitada() is False
    monkeypatch.undo()
    from app.core import db as dbmod
    with dbmod.session_scope() as sesion:                      # sin la fila (base dañada o manipulada)
        sesion.execute(text("DELETE FROM recepcion_habilitacion"))
    assert svc.habilitada() is False
    with TestClient(crear_app_publica()) as pub:
        assert pub.get("/recepcion").status_code == 503


def test_4_habilitada_acepta_envios(entorno, db):
    habilitar(True)
    with TestClient(crear_app_publica()) as pub:
        assert confirmar(pub, revisar(pub)).status_code == 303
    assert contar(db) == 1


@solo_windows
def test_5_deshabilitar_desde_sermar_corta_al_instante_con_el_servicio_abierto(entorno, db, admin):
    habilitar(True)
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        cliente = Http(entorno["puerto"])
        codigo, revision = flujo_real(cliente)
        assert codigo == 200 and "Confirmar y enviar" in revision
        assert [c.secure for c in cliente.cookies if c.name == "sermar_recepcion"] == [True]   # O3: con túnel, Secure
        with TestClient(crear_app(iniciar_scheduler=False)) as interno:
            hacer_login(interno)
            assert interno.post("/recepciones/servicio", data={"habilitar": "0", "csrf_token": token_csrf(interno)},
                                follow_redirects=False).status_code == 303
            codigo, pagina = cliente.pedir("/recepcion/confirmar", {"csrf_token": valor(revision, "csrf_token"),
                                                                    "comprobante": valor(revision, "comprobante"),
                                                                    "acepto": "1"})
            assert codigo == 503 and "no está recibiendo" in pagina and contar(db) == 0
            interno.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": token_csrf(interno)})
        codigo, revision = flujo_real(cliente)
        assert codigo == 200, revision[:2000]
        codigo, pagina = cliente.pedir("/recepcion/confirmar", {"csrf_token": valor(revision, "csrf_token"),
                                                                "comprobante": valor(revision, "comprobante"),
                                                                "acepto": "1"})
        assert codigo == 200 and contar(db) == 1, pagina[:2000]
    finally:
        cerrar(sup)


def test_7_operador_consulta_pero_no_cambia(entorno, operador, client, db):
    hacer_login(client, "operador")
    pagina = client.get("/recepciones/servicio")
    assert pagina.status_code == 200 and "DESHABILITADA" in pagina.text and "Solo un administrador" in pagina.text
    assert 'name="habilitar"' not in pagina.text
    assert client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": token_csrf(client)}).status_code == 403
    with pytest.raises(ErrorValidacion, match="administrador"):
        svc.cambiar_habilitacion(db, operador, True)
    assert svc.habilitada() is False


def test_8_administrador_habilita_y_deshabilita_con_registro(entorno, admin, client, db):
    hacer_login(client)
    csrf = token_csrf(client)
    assert client.post("/recepciones/servicio", data={"habilitar": "1"}).status_code == 403          # sin CSRF
    r = client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": csrf})
    assert "HABILITADA" in r.text and svc.habilitada() is True
    r = client.post("/recepciones/servicio", data={"habilitar": "0", "csrf_token": csrf})
    assert "DESHABILITADA" in r.text and svc.habilitada() is False and "Último cambio" in r.text
    db.expire_all()
    acciones = [a.accion for a in db.scalars(select(RegistroActividad).where(
        RegistroActividad.accion.in_((svc.ACCION_HABILITAR, svc.ACCION_DESHABILITAR))).order_by(RegistroActividad.id))]
    assert acciones == ["recepcion.habilitar", "recepcion.deshabilitar"]


def test_9_deshabilitar_no_toca_las_recepciones(entorno, db, admin, client):
    habilitar(True)
    with TestClient(crear_app_publica()) as pub:
        for n in (1, 2):
            confirmar(pub, revisar(pub, {**FORM, "telefono": f"297 499-000{n}"}))
    antes = [tuple(f) for f in db.execute(text("SELECT * FROM recepciones ORDER BY id")).all()]
    hacer_login(client)
    client.post("/recepciones/servicio", data={"habilitar": "0", "csrf_token": token_csrf(client)})
    db.expire_all()
    assert [tuple(f) for f in db.execute(text("SELECT * FROM recepciones ORDER BY id")).all()] == antes
    assert db.execute(text("SELECT count(*) FROM recepcion_eventos")).scalar() == 2
    assert "Prueba Entregador" in client.get("/recepciones").text


# ================================================================== 10. cierre sin huérfanos

@solo_windows
def test_10a_ctrl_break_cierra_en_orden_sin_huerfanos(entorno):
    import signal
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    sup.send_signal(signal.CTRL_BREAK_EVENT)
    salida = sup.communicate(timeout=40)[0]
    assert esperar(lambda: todo_cerrado(entorno, pids), 15), salida
    assert "servidor público y túnel detenidos" in salida and svc.leer_estado() == {}


@solo_windows
def test_10b_cierre_forzado_del_supervisor_no_deja_huerfanos(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    sup.kill()                                     # cierre forzado (como cerrar la ventana a la fuerza)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)      # el grupo de Windows cerró servidor y túnel
    assert svc.leer_estado() != {}                                # quedó el archivo informativo…
    r = correr("detener")
    assert r.returncode == 0 and "estado viejo" in r.stdout and svc.leer_estado() == {}   # …y no se cerró nada más


@solo_windows
def test_10c_si_se_cae_el_tunel_se_cierra_el_servidor(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    subprocess.run(["taskkill", "/PID", str(svc.leer_estado()["tunel"]["pid"]), "/T", "/F"], capture_output=True)
    salida = sup.communicate(timeout=40)[0]
    assert "El túnel se detuvo" in salida and esperar(lambda: todo_cerrado(entorno, pids), 15)


def test_detener_sin_nada_abierto(entorno):
    r = correr("detener")
    assert r.returncode == 0 and "no estaba abierta" in r.stdout


# ================================================================== A1. configuración del túnel

def plan_base(e) -> dict:
    errores, advertencias, plan = svc.preparar_tunel(e["puerto"])
    assert errores == [], errores
    return plan


def test_a1_configuracion_generada_publica_solo_el_formulario(entorno):
    plan = plan_base(entorno)
    texto = svc.texto_config(plan)
    assert texto == "\n".join([
        f'tunnel: "{TUNEL_ID}"', f"credentials-file: {json.dumps(plan['credenciales'])}", "ingress:",
        f'  - hostname: "{HOST}"', f'    service: "http://127.0.0.1:{entorno["puerto"]}"',
        '  - service: "http_status:404"', ""])
    assert ":8000" not in texto


CONFIGS_DEL_USUARIO = {
    "flow": "{tunnel: x, ingress: [{hostname: a.b, service: 'http://127.0.0.1:8000'}, {service: http_status:404}]}",
    "claves_citadas": '"ingress":\n  - "service": "http://127.0.0.1:8000"\n',
    "duplicadas": "ingress:\n  - service: http_status:404\ningress:\n  - service: http://127.0.0.1:8000\n",
    "alias": "a: &x http://127.0.0.1:8000\ningress:\n  - service: *x\n",
    "documentos_multiples": "ingress:\n  - service: http_status:404\n---\ningress:\n  - service: http://127.0.0.1:8000\n",
    "regla_adicional": "ingress:\n  - hostname: panel.a.b\n    service: http://127.0.0.1:8000\n  - service: http_status:404\n",
    "puerto_8000": "ingress:\n  - service: http://localhost:8000\n",
    "todas_las_interfaces": "ingress:\n  - service: http://0.0.0.0:8001\n",
    "ip_de_red_local": "ingress:\n  - service: http://192.168.0.10:8001\n",
    "warp": "warp-routing:\n  enabled: true\n",
}


@pytest.mark.parametrize("variante", sorted(CONFIGS_DEL_USUARIO))
def test_a1_el_config_yml_del_usuario_no_se_usa_nunca(entorno, variante):
    """Cualquier truco de YAML en el config.yml del usuario es irrelevante: SERMAR no lo lee ni se lo pasa a
    cloudflared; la configuración efectiva es siempre la generada (y se avisa que ese archivo se ignora)."""
    referencia = svc.texto_config(plan_base(entorno))
    (entorno["cloudflared"] / "config.yml").write_text(CONFIGS_DEL_USUARIO[variante], encoding="utf-8")
    errores, advertencias, plan = svc.preparar_tunel(entorno["puerto"])
    assert errores == [] and svc.texto_config(plan) == referencia
    assert any("SERMAR no lo usa" in a for a in advertencias)


@solo_windows
def test_a1_al_cloudflared_se_le_pasa_solo_la_configuracion_generada(entorno):
    (entorno["cloudflared"] / "config.yml").write_text(CONFIGS_DEL_USUARIO["flow"], encoding="utf-8")
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        registro = json.loads(entorno["registro"].read_text(encoding="utf-8"))
        generada = Path(registro["args"][registro["args"].index("--config") + 1])
        assert generada.parent == entorno["datos"].tmp and generada.name.startswith("recepcion_tunel_")
        assert generada.read_text(encoding="utf-8") == svc.texto_config(plan_base(entorno))
        assert str(entorno["cloudflared"] / "config.yml") not in " ".join(registro["args"])
    finally:
        cerrar(sup)
    assert not generada.exists()                                 # se borra al cerrar


def efectiva(plan, **cambios):
    reglas = [{"hostname": plan["hostname"], "path": None, "service": f"http://127.0.0.1:{plan['puerto']}",
               "originRequest": {"bastionMode": False, "proxyType": ""}},
              {"hostname": "", "path": None, "service": "http_status:404", "originRequest": {}}]
    datos = {"version": -1, "config": {"ingress": reglas, "warp-routing": {}}}
    for clave, valor in cambios.items():
        valor(datos)
    return datos


CASOS_EFECTIVA = {
    "remota": lambda d: d.update(version=3),
    "regla_adicional": lambda d: d["config"]["ingress"].insert(1, {"hostname": "x.ejemplo.invalid", "service": "http://127.0.0.1:8000"}),
    "puerto_8000": lambda d: d["config"]["ingress"][0].update(service="http://127.0.0.1:8000"),
    "localhost_8000": lambda d: d["config"]["ingress"][0].update(service="http://localhost:8000"),
    "todas_las_interfaces": lambda d: d["config"]["ingress"][0].update(service="http://0.0.0.0:8001"),
    "ip_de_red_local": lambda d: d["config"]["ingress"][0].update(service="http://192.168.0.10:8001"),
    "sin_404_final": lambda d: d["config"]["ingress"][1].update(service="http://127.0.0.1:8001"),
    "otro_nombre": lambda d: d["config"]["ingress"][0].update(hostname="otro.ejemplo.invalid"),
    "con_ruta": lambda d: d["config"]["ingress"][0].update(path="/admin"),
    "warp": lambda d: d["config"].update({"warp-routing": {"enabled": True}}),
    "bastion": lambda d: d["config"]["ingress"][0]["originRequest"].update(bastionMode=True),
    "una_sola_regla": lambda d: d["config"]["ingress"].pop(),
}


@pytest.mark.parametrize("caso", sorted(CASOS_EFECTIVA))
def test_a1_la_configuracion_efectiva_distinta_se_rechaza(entorno, caso):
    plan = plan_base(entorno)
    assert svc.verificar_config_efectiva(efectiva(plan), plan) == []
    assert svc.verificar_config_efectiva(efectiva(plan, x=CASOS_EFECTIVA[caso]), plan) != []


@pytest.mark.parametrize("raro", [None, [], "texto", {"version": -1}, {"version": -1, "config": {"ingress": "x"}}])
def test_a1_configuracion_efectiva_ilegible_se_rechaza(entorno, raro):
    assert svc.verificar_config_efectiva(raro, plan_base(entorno)) != []


@pytest.mark.parametrize("contenido, mensaje", [
    ('{"AccountTag":"a","TunnelSecret":"b","TunnelID":"%s","TunnelID":"%s"}' % (TUNEL_ID, TUNEL_ID), "repetida"),
    ('["%s"]' % TUNEL_ID, "formato"),
    ('{"AccountTag":"a","TunnelID":"%s"}' % TUNEL_ID, "TunnelSecret"),
    ('{"AccountTag":"a","TunnelSecret":"b","TunnelID":"no-es-uuid"}', "badly formed"),
    ('{"AccountTag":"a","TunnelSecret":"b","TunnelID":"%s"}' % uuid.uuid4(), "no corresponde"),
    ("tunnel: x", "Expecting value"),
])
def test_a1_credenciales_que_no_se_pueden_verificar(entorno, contenido, mensaje):
    escribir_credenciales(entorno["cloudflared"], contenido=contenido)
    errores, _, _ = svc.preparar_tunel(entorno["puerto"])
    assert errores and mensaje in " ".join(errores)


def test_a1_varios_tuneles_o_direccion_invalida_no_se_adivinan(entorno):
    escribir_credenciales(entorno["cloudflared"], str(uuid.uuid4()))
    assert any("varios túneles" in e for e in svc.preparar_tunel(entorno["puerto"])[0])
    guardar_settings({"recepcion_tunel_id": TUNEL_ID})
    assert svc.preparar_tunel(entorno["puerto"])[0] == []
    for url in ('http://recepcion.ejemplo.invalid/recepcion', 'https://a"b.ejemplo.invalid/recepcion',
                "https://192.168.0.10/recepcion", "https://recepcion.ejemplo.invalid/otra"):
        guardar_settings({"recepcion_url_publica": url})
        assert svc.preparar_tunel(entorno["puerto"])[0], url


@solo_windows
@pytest.mark.parametrize("modo", ["remota", "puerto8000", "regla_extra", "warp", "sin_config"])
def test_a1_si_cloudflared_aplica_otra_cosa_se_cierra_todo(entorno, modo):
    entorno["modo"].write_text(modo, encoding="utf-8")
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 6, salida
    assert "SE CERRÓ EL TÚNEL" in salida and not responde(entorno["puerto"]) and not responde(entorno["metricas"], "/ready")


@solo_windows
def test_a1_una_configuracion_remota_que_llega_despues_cierra_todo(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    entorno["modo"].write_text("remota", encoding="utf-8")       # como si alguien la cambiara desde el panel
    salida = sup.communicate(timeout=40)[0]
    assert sup.returncode == 6 and "configuración remota" in salida
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


@solo_windows
def test_a1_al_tunel_no_le_llegan_variables_tunnel(entorno, monkeypatch):
    monkeypatch.setenv("TUNNEL_TOKEN", "ficticio")
    monkeypatch.setenv("TUNNEL_ORIGIN_URL", "http://127.0.0.1:8000")
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        assert json.loads(entorno["registro"].read_text(encoding="utf-8"))["entorno_tunnel"] == []
    finally:
        cerrar(sup)


# ================================================================== A2. programa del túnel

def test_a2_el_programa_del_tunel_no_es_configurable(entorno):
    for clave in ("recepcion_tunel_exe", "recepcion_tunel_config", "recepcion_cabecera_ip"):
        with pytest.raises(ErrorValidacion, match="desconocido"):
            guardar_settings({clave: "x"})
    fuente = SCRIPT.read_text(encoding="utf-8")
    assert "_tunel_prueba" not in fuente and "tunel_falso" not in fuente           # la CLI de producción no lo tiene
    r = correr("iniciar", "--tunel", "x.py")
    assert r.returncode != 0 and "unrecognized arguments" in r.stdout + r.stderr


@pytest.mark.parametrize("nombre", ["cloudflared.py", "cloudflared.exe", "cualquiera.exe"])
def test_a2_un_programa_fuera_de_archivos_de_programa_se_rechaza(tmp_path, nombre):
    falso = tmp_path / nombre
    falso.write_bytes(b"MZ")
    assert svc.verificar_cloudflared(falso)


@solo_windows
def test_a2_un_exe_firmado_por_otro_se_rechaza(monkeypatch):
    """python.exe tiene una firma VÁLIDA (de la Python Software Foundation): no alcanza con estar firmado."""
    real = Path(getattr(sys, "_base_executable", sys.executable))
    monkeypatch.setattr(svc, "ubicaciones_confiables", lambda: [real])
    problemas = svc.verificar_cloudflared(real)
    assert problemas and "Python Software Foundation" in problemas[0]


@solo_windows
def test_a2_cloudflared_oficial_instalado_se_acepta():
    ruta, problemas = svc.resolver_cloudflared()
    if ruta is None and any("No está instalado" in p for p in problemas):
        pytest.skip("cloudflared no está instalado en esta PC")
    assert problemas == [] and svc.verificar_cloudflared(ruta) == []


@solo_windows
def test_a2_un_settings_restaurado_no_cambia_el_programa_que_se_ejecuta(entorno, tmp_path):
    """Un settings.json «restaurado» con un programa propio: se ignora; lo único que se ejecutaría es el cloudflared
    oficial verificado (y como esta prueba no tiene un túnel real, no se ejecuta nada)."""
    marca = tmp_path / "se_ejecuto.txt"
    trampa = tmp_path / "trampa.py"
    trampa.write_text(f"open({str(marca)!r}, 'w').write('si')", encoding="utf-8")
    archivo = entorno["datos"].settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos.update(recepcion_tunel_exe=str(trampa), recepcion_tunel_config=str(tmp_path / "x.yml"))
    archivo.write_text(json.dumps(datos), encoding="utf-8")
    assert "recepcion_tunel_exe" not in cargar_settings()
    (entorno["cloudflared"] / f"{TUNEL_ID}.json").unlink()        # sin credenciales: no llega a abrir nada
    r = correr("iniciar")
    assert r.returncode == 2 and "credenciales" in r.stdout and not marca.exists()
    ruta, _ = svc.resolver_cloudflared()
    assert ruta is None or Path(ruta).name.lower() == "cloudflared.exe" and "Program Files" in str(ruta)


# ================================================================== A3 / M1. identidad, instancia única, cierre seguro

def test_a3_la_identidad_distingue_procesos_con_el_mismo_programa(ajeno):
    if sys.platform != "win32":
        pytest.skip("Windows")
    yo, otro = procesos.identidad(__import__("os").getpid()), procesos.identidad(ajeno.pid)
    assert yo and otro and yo["ruta"] and otro["creado"] and (yo["pid"], yo["creado"]) != (otro["pid"], otro["creado"])


@solo_windows
def test_a3_estado_viejo_con_pid_reciclado_no_cierra_procesos_ajenos(entorno, ajeno):
    """El archivo de estado de una instancia que ya no existe apunta a un PID que ahora es de otro programa."""
    archivo = entorno["datos"].tmp / "recepcion_digital.json"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    falso = procesos.identidad(ajeno.pid)
    archivo.write_text(json.dumps({"token": "viejo", "fase": "funcionando", "supervisor": falso, "servidor": falso,
                                   "tunel": falso}), encoding="utf-8")
    r = correr("detener")
    assert r.returncode == 0 and "no se cerró ningún programa" in r.stdout
    assert ajeno.poll() is None and not archivo.exists()


@solo_windows
def test_a3_estado_manipulado_no_cambia_a_quien_se_cierra(entorno, ajeno):
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        pids = pids_registrados()
        archivo = entorno["datos"].tmp / "recepcion_digital.json"
        falso = procesos.identidad(ajeno.pid)
        archivo.write_text(json.dumps({"token": "otro", "supervisor": falso, "servidor": falso, "tunel": falso}),
                           encoding="utf-8")
        r = correr("detener")
        assert r.returncode == 0
    finally:
        sup.communicate(timeout=40)
    assert ajeno.poll() is None                                   # el ajeno sigue vivo
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)       # y la recepción se cerró igual (por su evento)


@solo_windows
def test_a3_supervisor_que_no_responde_se_cierra_solo_con_su_grupo(entorno, ajeno):
    sup = lanzar("--ignorar-cierre")
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    r = correr("detener", "--espera", "3")
    assert r.returncode == 0 and "grupo de procesos" in r.stdout
    assert esperar(lambda: todo_cerrado(entorno, pids), 15) and ajeno.poll() is None
    sup.communicate(timeout=20)


@solo_windows
def test_m1_dos_arranques_simultaneos_abren_uno_solo(entorno):
    a, b = lanzar(), lanzar()
    try:
        assert esperar(lambda: a.poll() is not None or b.poll() is not None, 60)
        perdedor, ganador = (a, b) if a.poll() is not None else (b, a)
        salida = perdedor.communicate(timeout=10)[0]
        assert perdedor.returncode == 2 and "ya está abierta" in salida
        assert esperar(lambda: listo(entorno)) and ganador.poll() is None
        token = svc.leer_estado()["token"]
        assert esperar(lambda: listo(entorno), 3) and svc.leer_estado()["token"] == token   # no tocó el estado ajeno
        tercero = correr(script=SUPERVISOR_PRUEBA)
        assert tercero.returncode == 2 and "ya está abierta" in tercero.stdout and svc.leer_estado()["token"] == token
    finally:
        correr("detener")
        for p in (a, b):
            p.communicate(timeout=40)


@solo_windows
def test_m1_detener_durante_el_arranque(entorno):
    sup = lanzar("--demora", "30")
    assert esperar(lambda: svc.leer_estado().get("fase") == "iniciando", 30)       # el estado lo dice enseguida
    assert svc.estado_procesos()["fase"] == "iniciando"
    inicio = time.monotonic()
    r = correr("detener")
    salida = sup.communicate(timeout=30)[0]
    assert r.returncode == 0 and time.monotonic() - inicio < 20 and "durante el arranque" in salida
    assert not responde(entorno["puerto"]) and svc.leer_estado() == {}


@solo_windows
def test_m1_un_arranque_fallido_limpia_solo_lo_suyo(entorno):
    guardar_settings({"recepcion_url_publica": ""})
    r = correr(script=SUPERVISOR_PRUEBA)
    assert r.returncode == 2 and "dirección pública" in r.stdout
    assert svc.leer_estado() == {} and not procesos.instancia_abierta(svc.nombre_instancia())
    assert not list(entorno["datos"].tmp.glob("recepcion_tunel_*.yml"))


# ================================================================== M2. puertos

@pytest.mark.parametrize("puerto, metricas", [(8000, 8002), (8001, 8000), (8001, 8001), (80, 8002), (8001, 70000),
                                              ("8001", "x"), (True, 8002)])
def test_m2_puertos_no_permitidos(entorno, puerto, metricas):
    assert problemas_de_puertos({"recepcion_puerto": puerto, "recepcion_puerto_metricas": metricas})
    if isinstance(puerto, int) and isinstance(metricas, int) and not isinstance(puerto, bool) and \
            1024 <= puerto <= 65535 and 1024 <= metricas <= 65535:
        with pytest.raises(ErrorValidacion):
            guardar_settings({"recepcion_puerto": puerto, "recepcion_puerto_metricas": metricas})
    assert problemas_de_puertos({"recepcion_puerto": 8001, "recepcion_puerto_metricas": 8002}) == []


@solo_windows
@pytest.mark.parametrize("puerto, metricas", [(8000, None), (None, 8000), ("mismo", "mismo")])
def test_m2_settings_restaurado_con_puertos_invalidos_no_arranca(entorno, puerto, metricas):
    archivo = entorno["datos"].settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    if puerto == "mismo":
        datos["recepcion_puerto_metricas"] = datos["recepcion_puerto"]
    else:
        datos.update({k: v for k, v in (("recepcion_puerto", puerto), ("recepcion_puerto_metricas", metricas)) if v})
    archivo.write_text(json.dumps(datos), encoding="utf-8")             # como si viniera de un backup
    r = correr(script=SUPERVISOR_PRUEBA)
    assert r.returncode == 2 and "NO SE INICIÓ" in r.stdout and "puerto" in r.stdout
    assert svc.estado_procesos()["problemas_puertos"]


def test_m2_el_servidor_publico_escucha_solo_en_esta_pc_y_sin_cabeceras_de_proxy():
    comando = svc.comando_servidor(8001)
    assert comando[comando.index("--host") + 1] == "127.0.0.1" and "--no-proxy-headers" in comando


# ================================================================== M3. IP del visitante

def pedido(ip, **cabeceras) -> Request:
    return Request({"type": "http", "client": (ip, 1),
                    "headers": [(k.replace("_", "-").lower().encode(), v.encode()) for k, v in cabeceras.items()]})


def test_m3_ip_solo_de_cf_connecting_ip_valida():
    ip = recepcion_publica._ip
    assert ip(pedido("127.0.0.1", CF_Connecting_IP="203.0.113.9")) == "203.0.113.9"
    assert ip(pedido("127.0.0.1", CF_Connecting_IP="2001:db8::1")) == "2001:db8::1"
    assert ip(pedido("127.0.0.1", X_Forwarded_For="203.0.113.9")) is None                # falsificable: se ignora
    assert ip(pedido("127.0.0.1", X_Real_IP="203.0.113.9")) is None
    assert ip(pedido("127.0.0.1")) is None                                               # sin cabecera
    for invalida in ("abc", "203.0.113.9, 198.51.100.1", "999.1.1.1", " "):
        assert ip(pedido("127.0.0.1", CF_Connecting_IP=invalida)) is None, invalida
    assert ip(pedido("198.51.100.7", CF_Connecting_IP="203.0.113.9")) == "198.51.100.7"  # no vino por el túnel


def test_m3_sin_ip_confiable_solo_limite_global_y_clientes_distintos_separados():
    lim = Limite(maximo=2, segundos=600, maximo_global=5)
    assert lim.permitir("203.0.113.1") and lim.permitir("203.0.113.1") and not lim.permitir("203.0.113.1")
    assert lim.permitir("203.0.113.2")                       # otro cliente: su propio límite
    assert lim.permitir(None) and lim.permitir(None)          # sin IP: no comparten un «cupo por IP»…
    assert not lim.permitir(None) and not lim.permitir("203.0.113.3")     # …pero el global sigue valiendo


def test_m3_falsificar_x_forwarded_for_no_evita_el_limite(entorno, monkeypatch):
    habilitar(True)
    with TestClient(crear_app_publica(), client=("127.0.0.1", 50000)) as pub:
        pub.app.state.proteccion_recepcion.envios = Limite(maximo=1, segundos=600, maximo_global=2)
        codigos = [confirmar(pub, revisar(pub, {**FORM, "telefono": f"297 499-000{n}"}),
                             ).status_code for n in (1, 2, 3)]
    assert codigos == [303, 303, 429]                         # sin CF-Connecting-IP: manda el límite global


# ================================================================== B1 / B4 con procesos reales

@solo_windows
def test_b1_el_servidor_real_responde_413_con_cabeceras(entorno):
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno))
        pedido = urllib.request.Request(f"http://127.0.0.1:{entorno['puerto']}/recepcion/revisar",
                                        data=b"x" * (40 * 1024), method="POST",
                                        headers={"Content-Type": "application/x-www-form-urlencoded"})
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(pedido, timeout=10)
        assert error.value.code == 413
        for cabecera in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy"):
            assert error.value.headers.get(cabecera), cabecera
    finally:
        cerrar(sup)


@solo_windows
def test_b4_ready_invalido_cierra_todo(entorno):
    entorno["modo"].write_text("ready_invalido", encoding="utf-8")
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 6 and "no se puede verificar" in salida, salida
    assert not responde(entorno["puerto"]) and not responde(entorno["metricas"], "/ready")


@solo_windows
def test_b4_tunel_sin_conexiones_no_figura_conectado(entorno, admin, client):
    entorno["modo"].write_text("sin_conexiones", encoding="utf-8")
    sup = lanzar()
    try:
        if not esperar(lambda: listo(entorno)):
            pytest.fail("no arrancó: " + cerrar(sup))
        estado = svc.estado_procesos()
        assert estado["servidor"] is True and estado["tunel"] == "iniciado"
        hacer_login(client)
        pagina = client.get("/recepciones/servicio").text
        assert "iniciado, sin conexión" in pagina and "conectado y verificado" not in pagina
        entorno["modo"].write_text("normal", encoding="utf-8")
        assert esperar(lambda: svc.estado_procesos()["tunel"] == "conectado", 15)
        assert "conectado y verificado" in client.get("/recepciones/servicio").text
    finally:
        cerrar(sup)
