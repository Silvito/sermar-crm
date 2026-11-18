"""Regresiones de la auditoría independiente de la recepción digital: M4, B1-B4 y observaciones O1, O3, O5, O6.
(A1-A3 y M1-M3 están en tests/test_servicio_recepcion.py.) Datos ficticios; bases y carpetas temporales."""
import base64
import json
import os
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.api import recepcion_publica
from app.core import db as dbmod, procesos
from app.core.config import clave_derivada, obtener_secret_key
from app.main import crear_app_publica
from app.models import Recepcion, RegistroActividad
from app.services import recepciones, servicio_recepcion as svc
from tests.conftest import hacer_login, token_csrf
from tests.test_recepcion_publica import FORM, confirmar, habilitar, revisar, valor
from tests.test_recepciones import DATOS

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows")
CABECERAS = ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy")


@pytest.fixture(autouse=True)
def sin_espera(monkeypatch):
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 0)


@pytest.fixture()
def pub(sistema):
    habilitar(True)
    with TestClient(crear_app_publica()) as c:
        yield c


def cantidad() -> int:
    with dbmod.get_sessionmaker()() as s:
        return s.scalar(select(func.count()).select_from(Recepcion))


def auditorias() -> list[str]:
    with dbmod.get_sessionmaker()() as s:
        return [a for a in s.scalars(select(RegistroActividad.accion).where(
            RegistroActividad.accion.in_((svc.ACCION_HABILITAR, svc.ACCION_DESHABILITAR))).order_by(RegistroActividad.id))]


def error_de_base(*_a, **_k):
    raise OperationalError("UPDATE ...", {}, Exception("database is locked"))


# ================================================================== M4. habilitación y auditoría, juntas o ninguna

def test_m4_si_falla_el_registro_de_actividad_no_cambia_nada(sistema, admin, client, monkeypatch):
    hacer_login(client)
    csrf = token_csrf(client)
    monkeypatch.setattr(svc.auditoria, "registrar", error_de_base)          # recién ahora (el login también registra)
    r = client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": csrf})
    assert r.status_code == 200 and "quedó como estaba" in r.text
    assert svc.habilitada() is False and auditorias() == []


def test_m4_si_falla_el_commit_no_cambia_nada_y_se_recupera(sistema, admin, client, monkeypatch):
    hacer_login(client)
    csrf = token_csrf(client)
    original = Session.commit
    llamadas = {"n": 0}

    def commit_que_falla(self):
        llamadas["n"] += 1
        raise OperationalError("COMMIT", {}, Exception("disk I/O error"))
    monkeypatch.setattr(Session, "commit", commit_que_falla)
    r = client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": csrf})
    assert llamadas["n"] == 1 and "quedó como estaba" in r.text
    monkeypatch.setattr(Session, "commit", original)
    assert svc.habilitada() is False and auditorias() == []
    r = client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": csrf})      # recuperación
    assert "HABILITADA" in r.text and svc.habilitada() is True and auditorias() == ["recepcion.habilitar"]


def test_m4_no_depende_de_settings_json(sistema, admin, client, monkeypatch):
    """La habilitación ya no se escribe en settings.json: aunque ese archivo no se pueda escribir, funciona, y
    editarlo o restaurarlo no la cambia."""
    from app.core import config

    def no_se_puede(*_a, **_k):
        raise PermissionError("settings.json en uso")
    monkeypatch.setattr(config, "guardar_settings", no_se_puede)
    hacer_login(client)
    client.post("/recepciones/servicio", data={"habilitar": "1", "csrf_token": token_csrf(client)})
    assert svc.habilitada() is True
    monkeypatch.undo()
    archivo = sistema.settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}
    archivo.write_text(json.dumps({**datos, "recepcion_habilitada": False}), encoding="utf-8")
    assert svc.habilitada() is True and "recepcion_habilitada" not in config.cargar_settings()


def test_m4_la_base_tiene_una_sola_fila_y_empieza_deshabilitada(sistema):
    with dbmod.get_sessionmaker()() as s:
        assert s.execute(text("SELECT id, habilitada FROM recepcion_habilitacion")).all() == [(1, 0)]
        with pytest.raises(Exception):
            s.execute(text("INSERT INTO recepcion_habilitacion (id, habilitada) VALUES (2, 1)"))
            s.commit()


# ================================================================== B1. cabeceras también en 413 y en errores

def test_b1_respuesta_413_lleva_cabeceras_de_seguridad(pub):
    r = pub.post("/recepcion/revisar", content=b"x" * (40 * 1024),
                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413
    for cabecera in CABECERAS:
        assert cabecera in r.headers, cabecera
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_b1_error_inesperado_responde_500_con_cabeceras_y_sin_detalles(sistema, monkeypatch):
    habilitar(True)

    def falla():
        raise RuntimeError("detalle interno que no debe verse")
    monkeypatch.setattr(recepcion_publica.svc, "texto_aviso", falla)
    with TestClient(crear_app_publica(), raise_server_exceptions=False) as c:
        r = c.get("/recepcion")
    assert r.status_code == 500 and "detalle interno" not in r.text
    for cabecera in CABECERAS:
        assert cabecera in r.headers, cabecera


# ================================================================== B2. carrera entre deshabilitar y confirmar

def _registrar_en_hilo(datos, huella, resultado, pausa: threading.Event | None = None,
                       listo: threading.Event | None = None):
    """Una confirmación en su propia conexión. Con «pausa», hace los mismos pasos que registrar_publica pero se
    detiene con el bloqueo ya tomado, hasta que la prueba diga «seguir» (así se reproduce la carrera)."""
    s = dbmod.get_sessionmaker()()
    try:
        if pausa is None:
            recepciones.registrar_publica(s, datos, "Aviso", huella)
        else:
            svc.tomar_bloqueo(s)
            listo.set()
            pausa.wait(10)
            if not svc.habilitada(s):
                raise svc.RecepcionDeshabilitada("deshabilitada")
            recepciones.registrar(s, datos, "Aviso", True, huella)
        s.commit()
        resultado.append("guardada")
    except svc.RecepcionDeshabilitada:
        s.rollback()
        resultado.append("deshabilitada")
    except recepciones.ComprobanteYaUsado:
        s.rollback()
        resultado.append("ya_usado")
    except Exception as exc:                      # cualquier otro error: se informa su tipo
        s.rollback()
        resultado.append(type(exc).__name__)
    finally:
        s.close()


def test_b2_deshabilitacion_confirmada_primero_bloquea_la_recepcion(sistema, admin):
    """El administrador toma el bloqueo y deshabilita; mientras, una confirmación llega: ESPERA. Cuando el
    administrador confirma, la confirmación ve «deshabilitada» y no guarda nada."""
    habilitar(True)
    s_admin = dbmod.get_sessionmaker()()
    try:
        svc.cambiar_habilitacion(s_admin, s_admin.get(type(admin), admin.id), False)   # bloqueo tomado, sin commit
        resultado = []
        h = threading.Thread(target=_registrar_en_hilo, args=(DATOS, "a" * 64, resultado))
        h.start()
        time.sleep(1.0)
        assert h.is_alive() and resultado == []                  # esperando el bloqueo
        s_admin.commit()
    finally:
        s_admin.close()
    h.join(15)
    assert resultado == ["deshabilitada"] and cantidad() == 0 and svc.habilitada() is False


def test_b2_confirmacion_que_empezo_antes_termina_y_la_deshabilitacion_espera(sistema, admin):
    """La confirmación tomó el bloqueo antes: el administrador espera a que termine (no se pierde una recepción
    legítima) y después la deshabilitación queda aplicada."""
    habilitar(True)
    pausa, listo, resultado = threading.Event(), threading.Event(), []
    h = threading.Thread(target=_registrar_en_hilo, args=(DATOS, "b" * 64, resultado, pausa, listo))
    h.start()
    assert listo.wait(10)
    hecho = []

    def deshabilitar():
        with dbmod.get_sessionmaker()() as s:
            svc.cambiar_habilitacion(s, s.get(type(admin), admin.id), False)
            s.commit()
            hecho.append(time.monotonic())
    d = threading.Thread(target=deshabilitar)
    d.start()
    time.sleep(1.0)
    assert d.is_alive() and hecho == []                          # el administrador espera
    pausa.set()
    h.join(15)
    d.join(15)
    assert resultado == ["guardada"] and hecho and cantidad() == 1 and svc.habilitada() is False


# ================================================================== B3. el comprobante se consume solo al guardar

@pytest.mark.parametrize("falla", ["base", "inesperado", "commit"])
def test_b3_si_falla_no_se_consume_y_el_reintento_funciona(pub, monkeypatch, falla):
    rev = revisar(pub)
    if falla == "commit":
        original = Session.commit

        def commit_falla(self):
            raise OperationalError("COMMIT", {}, Exception("disk I/O error"))
        monkeypatch.setattr(Session, "commit", commit_falla)
    else:
        def registrar_falla(*_a, **_k):
            if falla == "base":
                raise OperationalError("INSERT", {}, Exception("database is locked"))
            raise RuntimeError("falla inesperada")
        monkeypatch.setattr(recepciones, "registrar", registrar_falla)
    r = confirmar(pub, rev)
    assert r.status_code == 503 and "No pudimos guardar" in r.text and "Confirmar y enviar" in r.text
    assert cantidad() == 0
    monkeypatch.undo()
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 0)
    assert confirmar(pub, rev).status_code == 303                # el MISMO comprobante sirve para reintentar
    assert cantidad() == 1
    assert confirmar(pub, rev).status_code == 303 and cantidad() == 1     # y ya no sirve para otra


def test_b3_dos_confirmaciones_simultaneas_del_mismo_comprobante_guardan_una(sistema):
    habilitar(True)
    resultados = []
    hilos = [threading.Thread(target=_registrar_en_hilo, args=(DATOS, "c" * 64, resultados)) for _ in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(20)
    assert sorted(resultados) == ["guardada", "ya_usado", "ya_usado", "ya_usado"] and cantidad() == 1


def test_b3_la_base_impide_dos_recepciones_con_el_mismo_comprobante(sistema):
    with dbmod.session_scope() as s:
        recepciones.registrar(s, DATOS, "Aviso", True, "d" * 64)
    with pytest.raises(Exception):
        with dbmod.session_scope() as s:
            recepciones.registrar(s, {**DATOS, "telefono": "297 499-0009"}, "Aviso", True, "d" * 64)
    assert cantidad() == 1


# ================================================================== O5. comprobante atado a la sesión

def test_o5_comprobante_de_otra_sesion_no_sirve(pub, sistema):
    rev = revisar(pub)
    with TestClient(crear_app_publica()) as otro:
        pagina = otro.get("/recepcion")
        r = otro.post("/recepcion/confirmar", data={"csrf_token": valor(pagina.text, "csrf_token"), "acepto": "1",
                                                    "comprobante": valor(rev.text, "comprobante")})
        assert r.status_code == 400 and "venció" in r.text
        r = otro.post("/recepcion/corregir", data={"csrf_token": valor(pagina.text, "csrf_token"),
                                                   "comprobante": valor(rev.text, "comprobante")})
        assert r.status_code == 400
    assert cantidad() == 0
    assert confirmar(pub, rev).status_code == 303 and cantidad() == 1    # en su sesión, sí


# ================================================================== O1 / O3. sesión del formulario público

def _cookie_starlette(datos: dict, clave: str) -> str:
    return TimestampSigner(clave).sign(base64.b64encode(json.dumps(datos).encode())).decode()


def test_o1_el_formulario_publico_no_acepta_sesiones_firmadas_con_la_clave_interna(sistema):
    habilitar(True)
    assert clave_derivada("recepcion-sesion") != obtener_secret_key()
    for clave, aceptada in ((obtener_secret_key(), False), (clave_derivada("recepcion-sesion"), True)):
        with TestClient(crear_app_publica(), cookies={"sermar_recepcion": _cookie_starlette(
                {"csrf": "token-elegido"}, clave)}) as c:
            pagina = c.get("/recepcion")
            assert (valor(pagina.text, "csrf_token") == "token-elegido") is aceptada


@pytest.mark.parametrize("https, segura", [("1", True), ("0", False)])
def test_o3_cookie_secure_cuando_se_publica_por_https(sistema, monkeypatch, https, segura):
    habilitar(True)
    monkeypatch.setenv("SERMAR_RECEPCION_HTTPS", https)
    with TestClient(crear_app_publica(), base_url="https://testserver") as c:
        r = c.get("/recepcion")
    cookie = r.headers.get("set-cookie", "")
    assert cookie.startswith("sermar_recepcion=") and ("secure" in cookie.lower()) is segura
    assert "httponly" in cookie.lower() and "samesite=lax" in cookie.lower()


# ================================================================== B4. verificación real del túnel

class MetricasFalsas:
    """Servidor de métricas EN ESTE PROCESO (su dueño es el PID de pytest), con respuestas a elección."""

    def __init__(self, plan, ready=(200, {"status": 200, "readyConnections": 2,
                                         "connectorId": "22222222-2222-4222-a222-222222222222"})):
        self.ready, self.config = ready, {"version": -1, "config": {"ingress": [
            {"hostname": plan["hostname"], "path": None, "service": f"http://127.0.0.1:{plan['puerto']}",
             "originRequest": {}}, {"hostname": "", "path": None, "service": "http_status:404"}], "warp-routing": {}}}
        externo = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                codigo, cuerpo = externo.ready if self.path == "/ready" else (200, externo.config)
                datos = cuerpo.encode() if isinstance(cuerpo, str) else json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.end_headers()
                self.wfile.write(datos)

            def log_message(self, *_):
                pass
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.puerto = self.servidor.server_address[1]
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@pytest.fixture()
def plan():
    return {"hostname": "recepcion.ejemplo.invalid", "puerto": 18001, "tunel_id": "x", "credenciales": "x"}


@pytest.fixture()
def yo():
    return procesos.identidad(os.getpid())


@solo_windows
def test_b4_tunel_conectado_solo_si_todo_se_verifica(plan, yo):
    m = MetricasFalsas(plan)
    try:
        estado, detalle = svc.verificar_tunel(m.puerto, yo, plan)
        assert estado == "conectado" and "2 conexión" in detalle
    finally:
        m.cerrar()


@solo_windows
@pytest.mark.parametrize("ready", [(200, "OK"), (200, "[]"), (200, {"status": "200", "readyConnections": 1}),
                                   (200, {"status": 200, "readyConnections": True, "connectorId": "x"}),
                                   (200, {"status": 200, "readyConnections": 1, "connectorId": "no-uuid"})])
def test_b4_200_con_json_invalido_es_error(plan, yo, ready):
    m = MetricasFalsas(plan, ready=ready)
    try:
        assert svc.verificar_tunel(m.puerto, yo, plan)[0] == "error"
    finally:
        m.cerrar()


@solo_windows
def test_b4_200_de_un_proceso_ajeno_es_error(plan):
    import subprocess
    ajeno = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    m = MetricasFalsas(plan)
    try:
        estado, detalle = svc.verificar_tunel(m.puerto, procesos.identidad(ajeno.pid), plan)
        assert estado == "error" and "no es el que inició SERMAR" in detalle
        assert svc.verificar_tunel(m.puerto, None, plan)[0] == "error"          # nadie lo inició
        falsa = {**procesos.identidad(os.getpid()), "creado": 1}                 # mismo PID, otra creación
        assert svc.verificar_tunel(m.puerto, falsa, plan)[0] == "error"
    finally:
        m.cerrar()
        ajeno.kill()


@solo_windows
def test_b4_sin_conexiones_es_iniciado_no_conectado(plan, yo):
    m = MetricasFalsas(plan, ready=(503, {"status": 503, "readyConnections": 0,
                                         "connectorId": "22222222-2222-4222-a222-222222222222"}))
    try:
        assert svc.verificar_tunel(m.puerto, yo, plan)[0] == "iniciado"
    finally:
        m.cerrar()


@solo_windows
def test_b4_configuracion_modificada_es_error(plan, yo):
    m = MetricasFalsas(plan)
    try:
        m.config["config"]["ingress"][0]["service"] = "http://127.0.0.1:8000"
        estado, detalle = svc.verificar_tunel(m.puerto, yo, plan)
        assert estado == "error" and "8000" in detalle
        assert svc.verificar_tunel(m.puerto, yo, None)[0] == "error"            # sin plan no se puede verificar
    finally:
        m.cerrar()


def test_b4_metricas_inaccesibles(plan, yo):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        libre = s.getsockname()[1]
    assert svc.verificar_tunel(libre, None, plan)[0] == "detenido"
    if sys.platform == "win32":
        assert svc.verificar_tunel(libre, yo, plan)[0] == "iniciado"            # el nuestro vive, todavía abriendo


# ================================================================== O6. handles liberados si falla el grupo

@solo_windows
def test_o6_si_falla_el_grupo_se_liberan_mutex_evento_y_grupo(monkeypatch):
    base = "SERMAR-Recepcion-prueba-" + secrets.token_hex(6)
    monkeypatch.setattr(procesos._k32, "AssignProcessToJobObject", lambda *_: 0)
    with pytest.raises(OSError, match="grupo de procesos"):
        procesos.Instancia(base).crear()
    monkeypatch.undo()
    assert not procesos.instancia_abierta(base)
    k = procesos._k32
    assert not k.OpenEventW(0x0002, False, f"Local\\{base}-detener")
    assert not k.OpenJobObjectW(0x0008, False, f"Local\\{base}-grupo")
