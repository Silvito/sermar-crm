"""Recepción digital como servicio: habilitación, procesos y correcciones de la auditoría (A2-A3, M1-M3).

Las pruebas de procesos lanzan el supervisor REAL con Tailscale SIMULADO inyectado desde código
(tests/ayudantes/supervisor_prueba.py + tailscale_falso.py; no se conecta a nada ni toca el Tailscale real), sobre la
carpeta de datos temporal y puertos libres. Nunca usan data\\ ni los puertos 8000/8001."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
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
from app.services import servicio_recepcion as svc, tailscale
from app.services.limite import Limite
from tests.ayudantes.tailscale_falso import HOST
from tests.conftest import hacer_login, token_csrf
from tests.test_recepcion_publica import FORM, confirmar, habilitar, revisar, valor

AYUDANTES = Path(__file__).parent / "ayudantes"
SUPERVISOR_PRUEBA = AYUDANTES / "supervisor_prueba.py"
TAILSCALE_FALSO = AYUDANTES / "tailscale_falso.py"
COMANDO_FALSO = [getattr(sys, "_base_executable", sys.executable), "-I", str(TAILSCALE_FALSO)]
SCRIPT = BASE_DIR / "scripts" / "recepcion.py"
ESPERA_REAL = recepcion_publica.TIEMPO_MINIMO + 0.3          # tomado antes de anularlo en las pruebas
solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="procesos propios de Windows")


@pytest.fixture(autouse=True)
def sin_espera(monkeypatch):
    monkeypatch.setattr(recepcion_publica, "TIEMPO_MINIMO", 0)       # solo en este proceso (no en el servidor real)


def puerto_libre() -> int:
    """Un puerto libre FUERA del rango efímero de Windows (49152-65535): entre que la prueba lo elige y el supervisor
    lo ocupa, una conexión saliente cualquiera no puede quedarse con él."""
    import random
    for _ in range(200):
        puerto = random.randint(20000, 39999)
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", puerto))
                return puerto
            except OSError:
                continue
    raise RuntimeError("no hay puertos libres para la prueba")


def contar(db) -> int:
    db.expire_all()
    return len(db.scalars(select(Recepcion.id)).all())


@pytest.fixture()
def entorno(sistema, tmp_path, monkeypatch):
    """Puerto libre; Tailscale simulado (su estado en una carpeta temporal); nombre ficticio ya verificado."""
    puerto = puerto_libre()
    ts = tmp_path / "tailscale"
    ts.mkdir()
    monkeypatch.setenv("SERMAR_PRUEBA_TS_DIR", str(ts))
    monkeypatch.setattr(tailscale, "resolver", lambda: (list(COMANDO_FALSO), []))     # en ESTE proceso
    guardar_settings({"recepcion_puerto": puerto, "recepcion_hostname": HOST})
    return {"puerto": puerto, "datos": sistema, "ts": ts}


def modo(e, archivo: str, valor_modo: str) -> None:
    (e["ts"] / archivo).write_text(valor_modo, encoding="utf-8")


def llamadas(e) -> list[dict]:
    archivo = e["ts"] / "llamadas.jsonl"
    if not archivo.exists():
        return []
    return [json.loads(linea) for linea in archivo.read_text(encoding="utf-8").splitlines() if linea.strip()]


def funnel_lanzado(e) -> bool:
    return any(len(c["args"]) == 2 and c["args"][0] == "funnel" and c["args"][1] != "status" for c in llamadas(e))


def publicacion_abierta(e) -> bool:
    """¿El Tailscale simulado todavía muestra alguna sesión de primer plano?"""
    try:
        datos = tailscale.consultar(COMANDO_FALSO, "funnel", "status", "--json")
    except tailscale.ErrorTailscale:
        return True
    return bool(isinstance(datos, dict) and datos.get("Foreground"))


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
    pids = [estado[c]["pid"] for c in ("supervisor", "servidor") if estado.get(c)]
    tunel = estado.get("tunel")
    if isinstance(tunel, dict) and isinstance(tunel.get("proceso"), dict):
        pids.append(tunel["proceso"]["pid"])
    return pids


def todo_cerrado(e, pids) -> bool:
    return not responde(e["puerto"]) and not any(procesos.vivo(p) for p in pids) and \
        not procesos.instancia_abierta(svc.nombre_instancia()) and not publicacion_abierta(e)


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

        class ComoFunnel(http.cookiejar.DefaultCookiePolicy):
            """El visitante entra por HTTPS (Tailscale) y Funnel le habla a 127.0.0.1 por HTTP: la cookie «Secure»
            viaja. Este cliente habla HTTP directo, así que acepta devolverla igual."""
            def return_ok_secure(self, cookie, request):
                return True
        self.base = f"http://127.0.0.1:{puerto}"
        self.cookies = http.cookiejar.CookieJar(policy=ComoFunnel())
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
    assert llamadas(entorno) == []                     # SERMAR no ejecuta Tailscale


@solo_windows
def test_2_recepcion_se_inicia_sola_y_solo_publica_el_formulario(entorno):
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno)), sup.stdout.read() if sup.poll() is not None else "no arrancó"
        assert svc.estado_procesos()["supervisor"] and svc.estado_procesos()["tunel"] == "activo"
        assert publicacion_abierta(entorno)                            # Funnel (simulado) publica el formulario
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
    assert "HABILITADA" in pagina and "Túnel detenido" in pagina and "los clientes no pueden entrar" in pagina
    assert "Túnel activo" not in pagina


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
    assert "ATENCIÓN" not in salida                                # Tailscale dejó de mostrar la publicación


@solo_windows
def test_10b_cierre_forzado_del_supervisor_no_deja_huerfanos(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    assert publicacion_abierta(entorno)
    sup.kill()                                     # cierre forzado (como cerrar la ventana a la fuerza)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)      # el grupo de Windows cerró servidor y Funnel
    assert svc.leer_estado() != {}                                # quedó el archivo informativo…
    assert svc.estado_procesos()["tunel"] == "detenido"           # …que no hace figurar activo al túnel
    r = correr("detener")
    assert r.returncode == 0 and "estado viejo" in r.stdout and svc.leer_estado() == {}   # …y no se cerró nada más


@solo_windows
def test_10c_si_se_cae_el_tunel_se_cierra_el_servidor(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno))
    pids = pids_registrados()
    subprocess.run(["taskkill", "/PID", str(svc.leer_estado()["tunel"]["proceso"]["pid"]), "/T", "/F"],
                   capture_output=True)
    salida = sup.communicate(timeout=40)[0]
    assert "El túnel se detuvo" in salida and esperar(lambda: todo_cerrado(entorno, pids), 15)


def test_detener_sin_nada_abierto(entorno):
    r = correr("detener")
    assert r.returncode == 0 and "no estaba abierta" in r.stdout
    assert llamadas(entorno) == []                     # detener no ejecuta Tailscale ni toca su configuración


# ================================================================== A2. programa de Tailscale (no configurable)

def test_a2_el_programa_no_es_configurable(entorno):
    for clave in ("recepcion_tunel_exe", "recepcion_tunel_config", "recepcion_cabecera_ip", "recepcion_tailscale_exe",
                  "recepcion_url_publica", "recepcion_tunel_id", "recepcion_cookie_https"):
        with pytest.raises(ErrorValidacion, match="desconocido"):
            guardar_settings({clave: "x"})
    fuente = SCRIPT.read_text(encoding="utf-8")
    assert "_tailscale_prueba" not in fuente and "tailscale_falso" not in fuente   # la CLI de producción no lo tiene
    r = correr("iniciar", "--tailscale", "x.py")
    assert r.returncode != 0 and "unrecognized arguments" in r.stdout + r.stderr


def test_a2_un_settings_restaurado_no_cambia_el_programa_ni_la_direccion(entorno, tmp_path):
    """Un settings.json «restaurado» con un programa propio o una dirección inventada: se ignora."""
    from app.services import qr
    archivo = entorno["datos"].settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos.update(recepcion_tunel_exe=str(tmp_path / "trampa.py"), recepcion_tailscale_exe="x.exe",
                 recepcion_url_publica="https://panel.ejemplo.invalid/recepcion")
    archivo.write_text(json.dumps(datos), encoding="utf-8")
    assert not {"recepcion_tunel_exe", "recepcion_tailscale_exe", "recepcion_url_publica"} & set(cargar_settings())
    assert qr.url_publica() == f"https://{HOST}/recepcion"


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
                                   "tunel": {"proceso": falso, "estado": "activo", "hostname": HOST,
                                             "verificado": time.time()}}), encoding="utf-8")
    assert svc.estado_procesos()["tunel"] == "detenido"           # sin instancia abierta no se cree a nadie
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
        archivo.write_text(json.dumps({"token": "otro", "supervisor": falso, "servidor": falso,
                                       "tunel": {"proceso": falso}}), encoding="utf-8")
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
        assert sum(1 for c in llamadas(entorno) if c["args"][:1] == ["funnel"] and c["args"][1:] != ["status", "--json"]) == 1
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
    assert not responde(entorno["puerto"]) and svc.leer_estado() == {} and not funnel_lanzado(entorno)


@solo_windows
def test_m1_un_arranque_fallido_limpia_solo_lo_suyo(entorno):
    guardar_settings({"recepcion_hostname": ""})
    r = correr(script=SUPERVISOR_PRUEBA)
    assert r.returncode == 2 and "Todavía no se verificó la dirección" in r.stdout
    assert svc.leer_estado() == {} and not procesos.instancia_abierta(svc.nombre_instancia())
    assert not funnel_lanzado(entorno) and not responde(entorno["puerto"])


# ================================================================== M2. puertos

@pytest.mark.parametrize("puerto", [8000, 80, 70000, "8001", True, None])
def test_m2_puertos_no_permitidos(entorno, puerto):
    assert problemas_de_puertos({"recepcion_puerto": puerto})
    if isinstance(puerto, int) and not isinstance(puerto, bool):
        with pytest.raises(ErrorValidacion):
            guardar_settings({"recepcion_puerto": puerto})
    assert problemas_de_puertos({"recepcion_puerto": 8001}) == []


@solo_windows
@pytest.mark.parametrize("puerto", [8000, "8001", 70000])
def test_m2_settings_restaurado_con_puerto_invalido_no_arranca(entorno, puerto):
    archivo = entorno["datos"].settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos["recepcion_puerto"] = puerto
    archivo.write_text(json.dumps(datos), encoding="utf-8")             # como si viniera de un backup
    r = correr(script=SUPERVISOR_PRUEBA)
    assert r.returncode == 2 and "NO SE INICIÓ" in r.stdout and "puerto" in r.stdout
    assert svc.estado_procesos()["problemas_puertos"] and not funnel_lanzado(entorno)


def test_m2_el_servidor_publico_escucha_solo_en_esta_pc_y_sin_cabeceras_de_proxy():
    comando = svc.comando_servidor(8001)
    assert comando[comando.index("--host") + 1] == "127.0.0.1" and "--no-proxy-headers" in comando


# ================================================================== M3. IP del visitante

def pedido(ip, **cabeceras) -> Request:
    return Request({"type": "http", "client": (ip, 1),
                    "headers": [(k.replace("_", "-").lower().encode(), v.encode()) for k, v in cabeceras.items()]})


def test_m3_ip_solo_de_tailscale_funnel_valida():
    ip = recepcion_publica._ip
    funnel = {"Tailscale_Funnel_Request": "?1"}
    assert ip(pedido("127.0.0.1", X_Forwarded_For="203.0.113.9", **funnel)) == "203.0.113.9"
    assert ip(pedido("127.0.0.1", X_Forwarded_For="2001:db8::1", **funnel)) == "2001:db8::1"
    assert ip(pedido("::1", X_Forwarded_For="203.0.113.9", **funnel)) == "203.0.113.9"
    assert ip(pedido("127.0.0.1", X_Forwarded_For="203.0.113.9")) is None                # sin la marca de Funnel
    assert ip(pedido("127.0.0.1", CF_Connecting_IP="203.0.113.9")) is None               # ya no se usa
    assert ip(pedido("127.0.0.1", CF_Connecting_IP="203.0.113.9", **funnel)) is None
    assert ip(pedido("127.0.0.1", X_Real_IP="203.0.113.9", **funnel)) is None
    assert ip(pedido("127.0.0.1", **funnel)) is None                                     # marca sin IP
    assert ip(pedido("127.0.0.1")) is None
    for marca in ("1", "?0", "true", "?1 ?1", ""):
        assert ip(pedido("127.0.0.1", X_Forwarded_For="203.0.113.9", Tailscale_Funnel_Request=marca)) is None, marca
    for invalida in ("abc", "203.0.113.9, 198.51.100.1", "203.0.113.9,198.51.100.1", "999.1.1.1", " ", "unknown"):
        assert ip(pedido("127.0.0.1", X_Forwarded_For=invalida, **funnel)) is None, invalida
    assert ip(pedido("198.51.100.7", X_Forwarded_For="203.0.113.9", **funnel)) == "198.51.100.7"   # no vino por Funnel


def test_m3_cabeceras_repetidas_no_se_aceptan():
    """Un visitante no puede «sumar» una segunda cabecera: Tailscale deja exactamente una de cada una."""
    ip = recepcion_publica._ip
    dobles = Request({"type": "http", "client": ("127.0.0.1", 1), "headers": [
        (b"tailscale-funnel-request", b"?1"), (b"x-forwarded-for", b"203.0.113.66"),
        (b"x-forwarded-for", b"203.0.113.9")]})
    assert ip(dobles) is None
    marca_doble = Request({"type": "http", "client": ("127.0.0.1", 1), "headers": [
        (b"tailscale-funnel-request", b"?1"), (b"tailscale-funnel-request", b"?1"),
        (b"x-forwarded-for", b"203.0.113.9")]})
    assert ip(marca_doble) is None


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
    assert codigos == [303, 303, 429]                         # sin IP de Funnel: manda el límite global


def _confirmar_con(pub, datos, cabeceras):
    r = revisar(pub, datos)
    return pub.post("/recepcion/confirmar", data={"csrf_token": valor(r.text, "csrf_token"),
                                                  "comprobante": valor(r.text, "comprobante"), "acepto": "1"},
                    headers=cabeceras, follow_redirects=False)


def test_m3_otras_cabeceras_del_visitante_no_dan_otro_cupo_por_ip(entorno):
    """Por Funnel, cada solicitud trae la IP que puso Tailscale (acá, la misma). Que el visitante agregue
    CF-Connecting-IP o X-Real-IP con otras IP no le da otro cupo."""
    habilitar(True)
    funnel = {"Tailscale-Funnel-Request": "?1", "X-Forwarded-For": "203.0.113.9"}
    with TestClient(crear_app_publica(), client=("127.0.0.1", 50000)) as pub:
        pub.app.state.proteccion_recepcion.envios = Limite(maximo=1, segundos=600, maximo_global=50)
        primero = _confirmar_con(pub, {**FORM, "telefono": "297 499-0001"}, funnel)
        segundo = _confirmar_con(pub, {**FORM, "telefono": "297 499-0002"},
                                 {**funnel, "CF-Connecting-IP": "198.51.100.1", "X-Real-IP": "198.51.100.2"})
        otro = _confirmar_con(pub, {**FORM, "telefono": "297 499-0003"},
                              {**funnel, "X-Forwarded-For": "198.51.100.77"})        # otra IP según Tailscale
    assert primero.status_code == 303 and segundo.status_code == 429 and otro.status_code == 303


# ================================================================== B1 con procesos reales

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


# ================================================================== reemplazo del archivo de estado (WinError 5/32)

def _bloqueo(winerror: int = 5) -> PermissionError:
    error = PermissionError(13, "Acceso denegado")
    error.winerror = winerror            # en Windows lo pone el sistema; acá se simula igual en cualquier plataforma
    return error


class ReemplazoQueFalla:
    """os.replace que falla las primeras «fallas» veces con el error indicado y después reemplaza de verdad."""

    def __init__(self, fallas: int, error=None):
        self.fallas, self.error, self.intentos = fallas, error or _bloqueo(), 0

    def __call__(self, origen, destino):
        self.intentos += 1
        if self.intentos <= self.fallas:
            raise self.error
        os.replace(origen, destino)


def _preparar(tmp_path):
    archivo, temporal = tmp_path / "recepcion_digital.json", tmp_path / "recepcion_digital.abc.tmp"
    archivo.write_text(json.dumps({"fase": "vieja"}), encoding="utf-8")
    temporal.write_text(json.dumps({"fase": "nueva", "relleno": "x" * 500}), encoding="utf-8")
    return archivo, temporal


@pytest.mark.parametrize("fallas", [1, 2])
def test_estado_reemplazo_con_bloqueo_momentaneo_se_reintenta(tmp_path, fallas):
    archivo, temporal = _preparar(tmp_path)
    reemplazo, esperas = ReemplazoQueFalla(fallas), []
    svc._reemplazar(temporal, archivo, reemplazar=reemplazo, dormir=esperas.append)
    assert reemplazo.intentos == fallas + 1 and esperas == list(svc._ESPERAS_REEMPLAZO[:fallas])
    assert esperas == sorted(esperas)                                       # esperas breves y crecientes
    assert json.loads(archivo.read_text(encoding="utf-8"))["fase"] == "nueva" and not temporal.exists()


@pytest.mark.parametrize("winerror", [5, 32])
def test_estado_bloqueo_persistente_se_informa_y_el_anterior_queda_intacto(tmp_path, caplog, winerror):
    archivo, temporal = _preparar(tmp_path)
    antes = archivo.read_bytes()
    reemplazo = ReemplazoQueFalla(99, _bloqueo(winerror))
    with pytest.raises(PermissionError):
        svc._reemplazar(temporal, archivo, reemplazar=reemplazo, dormir=lambda _s: None)
    assert reemplazo.intentos == 3                                          # máximo tres intentos
    assert archivo.read_bytes() == antes and json.loads(antes) == {"fase": "vieja"}
    assert not temporal.exists()                                            # no queda el temporal propio
    assert f"WinError {winerror}, intento 3" in caplog.text and "recepcion_digital.json" in caplog.text
    assert str(tmp_path) not in caplog.text                                 # sin rutas de la PC


@pytest.mark.parametrize("error", [PermissionError(13, "sin permiso"), _bloqueo(2), FileNotFoundError(2, "no está"),
                                   OSError(28, "disco lleno")])
def test_estado_otros_errores_no_se_reintentan(tmp_path, error):
    archivo, temporal = _preparar(tmp_path)
    reemplazo, esperas = ReemplazoQueFalla(99, error), []
    with pytest.raises(type(error)):
        svc._reemplazar(temporal, archivo, reemplazar=reemplazo, dormir=esperas.append)
    assert reemplazo.intentos == 1 and esperas == []
    assert json.loads(archivo.read_text(encoding="utf-8")) == {"fase": "vieja"}


@solo_windows
def test_estado_lector_real_que_lo_tiene_abierto_un_instante(tmp_path):
    """Bloqueo REAL de Windows: el destino abierto por un lector (como leer_estado) un momento; se reintenta."""
    import threading
    archivo, temporal = _preparar(tmp_path)
    lector = open(archivo, encoding="utf-8")            # se cierra en el Timer de abajo
    with pytest.raises(PermissionError) as info:
        os.replace(temporal, archivo)                                       # sin reintento: el error observado
    assert info.value.winerror in svc._ERRORES_TRANSITORIOS
    threading.Timer(0.03, lector.close).start()
    svc._reemplazar(temporal, archivo)
    assert lector.closed and json.loads(archivo.read_text(encoding="utf-8"))["fase"] == "nueva"


@solo_windows
def test_estado_lector_real_que_no_lo_suelta(tmp_path):
    archivo, temporal = _preparar(tmp_path)
    antes = archivo.read_bytes()
    with open(archivo, encoding="utf-8"):
        with pytest.raises(PermissionError):
            svc._reemplazar(temporal, archivo)
    assert archivo.read_bytes() == antes and not temporal.exists()
