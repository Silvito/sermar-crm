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


@pytest.fixture()
def sistema(tmp_path, monkeypatch):
    """Sistema inicializado sobre una carpeta de datos temporal (nunca toca datos reales)."""
    monkeypatch.setenv("SERMAR_DATA_DIR", str(tmp_path / "data"))
    config.get_rutas.cache_clear()
    dbmod.reset_engine()
    inicializar_sistema()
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
