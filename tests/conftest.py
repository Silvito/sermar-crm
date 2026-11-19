import json
import re

import pytest
from fastapi.testclient import TestClient

from app.core import config
from app.core import db as dbmod
from app.main import crear_app
from app.models.constantes import Rol
from app.services import usuarios
from app.services.inicializacion import inicializar_sistema

PASSWORD = "Clave-Segura-1"

# Datos del taller para los certificados de prueba: TODOS FICTICIOS (teléfono con 499, CUIT con dígito verificador
# incorrecto, a propósito). Los reales viven solo en data/config/taller.json de cada PC, que no se versiona.
TALLER_PRUEBA = {
    "nombre": "Taller Ficticio",
    "subtitulo": "de Titular Inventado",
    "habilitacion": "000/00",
    "direccion": "Calle Inventada 0",
    "telefono": "297 499-0000",
    "ingresos_brutos": "0000-0",
    "cuit": "20-00000000-0",
}


def escribir_taller(rutas, datos=None) -> None:
    """Escribe la configuración local del taller en la carpeta de datos TEMPORAL de la prueba."""
    rutas.config.mkdir(parents=True, exist_ok=True)
    rutas.taller_file.write_text(json.dumps(TALLER_PRUEBA if datos is None else datos, ensure_ascii=False),
                                 encoding="utf-8")


@pytest.fixture(autouse=True)
def sin_tailscale_real(monkeypatch):
    """Ninguna prueba ejecuta el Tailscale REAL de la PC (ni siquiera para consultar): en este proceso, resolver()
    no lo encuentra. Las pruebas que lo necesitan usan el simulado (tests/ayudantes/tailscale_falso.py)."""
    from app.services import tailscale
    monkeypatch.setattr(tailscale, "resolver", lambda: (None, ["Tailscale real deshabilitado en las pruebas."]))


@pytest.fixture()
def sistema(tmp_path, monkeypatch):
    """Sistema inicializado sobre una carpeta de datos temporal (nunca toca datos reales)."""
    monkeypatch.setenv("SERMAR_DATA_DIR", str(tmp_path / "data"))
    config.get_rutas.cache_clear()
    dbmod.reset_engine()
    inicializar_sistema()
    escribir_taller(config.get_rutas())
    yield config.get_rutas()
    dbmod.reset_engine()
    config.get_rutas.cache_clear()


@pytest.fixture()
def db(sistema):
    sesion = dbmod.get_sessionmaker()()
    yield sesion
    sesion.rollback()
    sesion.close()


@pytest.fixture()
def admin(db):
    u = usuarios.crear_usuario(db, username="admin", password=PASSWORD, nombre_completo="Admin Prueba", rol=Rol.ADMIN)
    db.commit()
    return u


@pytest.fixture()
def operador(db):
    u = usuarios.crear_usuario(db, username="operador", password=PASSWORD, nombre_completo="Op Prueba", rol=Rol.OPERADOR)
    db.commit()
    return u


@pytest.fixture()
def client(sistema):
    return TestClient(crear_app(iniciar_scheduler=False))


def hacer_login(client, username="admin", password=PASSWORD):
    pagina = client.get("/login")
    token = re.search(r'name="csrf_token" value="([^"]+)"', pagina.text).group(1)
    return client.post("/login", data={"username": username, "password": password, "csrf_token": token},
                       follow_redirects=False)


def token_csrf(client) -> str:
    return re.search(r'name="csrf-token" content="([^"]+)"', client.get("/").text).group(1)


def _puerto_ocupado(puerto: int) -> str:
    """¿Alguien escucha en 127.0.0.1:puerto en este momento? (solo para el diagnóstico; no cambia nada)."""
    import socket
    with socket.socket() as s:
        s.settimeout(0.3)
        try:
            return "sí, algo responde" if s.connect_ex(("127.0.0.1", puerto)) == 0 else "no responde nadie"
        except OSError as exc:
            return f"no se pudo comprobar ({type(exc).__name__})"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Diagnóstico de las pruebas con procesos: si una prueba que usa el fixture «entorno» falla, el informe muestra
    el puerto que eligió y si está ocupado en ese momento. Es solo información (no prueba ninguna hipótesis sobre la
    causa) y no incluye datos sensibles: solo el número de puerto local."""
    resultado = yield
    informe = resultado.get_result()
    if not informe.failed:
        return
    entorno = getattr(item, "funcargs", {}).get("entorno")
    if isinstance(entorno, dict) and isinstance(entorno.get("puerto"), int):
        puerto = entorno["puerto"]
        informe.sections.append((f"diagnóstico de puertos ({informe.when})",
                                 f"puerto elegido para el formulario: 127.0.0.1:{puerto}\n"
                                 f"¿ocupado al terminar la fase «{informe.when}»?: {_puerto_ocupado(puerto)}"))
