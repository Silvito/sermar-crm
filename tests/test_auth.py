import pytest
from sqlalchemy import select

from app.core.errores import ErrorAutenticacion, ErrorValidacion
from app.core.seguridad import hashear_password, verificar_password
from app.models import RegistroActividad, Usuario
from app.services import usuarios
from tests.conftest import PASSWORD, hacer_login, token_csrf


def test_hash_argon2id_y_verificacion():
    h = hashear_password("Clave-Segura-1")
    assert h.startswith("$argon2id$") and "Clave-Segura-1" not in h
    assert verificar_password("Clave-Segura-1", h)
    assert not verificar_password("otra", h)
    assert not verificar_password("x", "no-es-un-hash")


def test_password_nunca_en_texto_plano(db, admin):
    assert PASSWORD not in db.scalar(select(Usuario.password_hash))


def test_validaciones_de_usuario(db):
    with pytest.raises(ErrorValidacion):
        usuarios.crear_usuario(db, username="ab", password=PASSWORD, nombre_completo="X")
    with pytest.raises(ErrorValidacion):
        usuarios.crear_usuario(db, username="valido", password="corta", nombre_completo="X")
    with pytest.raises(ErrorValidacion):
        usuarios.crear_usuario(db, username="valido", password=PASSWORD, nombre_completo="X", rol="dios")


def test_usuario_duplicado(db, admin):
    with pytest.raises(ErrorValidacion):
        usuarios.crear_usuario(db, username="ADMIN", password=PASSWORD, nombre_completo="Otro")


def test_bloqueo_tras_intentos_fallidos(db, admin):
    for _ in range(usuarios.MAX_INTENTOS):
        with pytest.raises(ErrorAutenticacion):
            usuarios.autenticar(db, "admin", "mala-clave")
    with pytest.raises(ErrorAutenticacion, match="bloqueada"):
        usuarios.autenticar(db, "admin", PASSWORD)       # ni con la clave correcta
    acciones = db.scalars(select(RegistroActividad.accion)).all()
    assert acciones.count("login.fallido") == usuarios.MAX_INTENTOS


def test_usuario_inactivo_no_ingresa(db, admin):
    admin.activo = False
    db.commit()
    with pytest.raises(ErrorAutenticacion):
        usuarios.autenticar(db, "admin", PASSWORD)


def test_pagina_protegida_redirige_al_login(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_api_sin_sesion_da_401(client):
    assert client.get("/api/backups").status_code == 401


def test_login_logout_y_auditoria(client, admin, db):
    assert hacer_login(client).status_code == 303
    assert "Sistema base operativo" in client.get("/").text
    token = token_csrf(client)
    client.post("/logout", data={"csrf_token": token}, follow_redirects=False)
    assert client.get("/", follow_redirects=False).status_code == 303
    acciones = db.scalars(select(RegistroActividad.accion)).all()
    assert "login.ok" in acciones and "logout" in acciones


def test_login_incorrecto(client, admin):
    r = hacer_login(client, password="incorrecta")
    assert r.status_code == 401 and "incorrectos" in r.text


def test_login_sin_csrf_rechazado(client, admin):
    client.get("/login")
    r = client.post("/login", data={"username": "admin", "password": PASSWORD, "csrf_token": "falso"})
    assert r.status_code == 400


def test_redireccion_abierta_bloqueada(client, admin):
    client.get("/login")
    import re
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text).group(1)
    r = client.post("/login", data={"username": "admin", "password": PASSWORD, "csrf_token": token,
                                    "next": "//sitio-malo.com"}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_operador_no_accede_a_backups(client, operador):
    hacer_login(client, "operador")
    assert client.get("/api/backups").status_code == 403


def test_admin_requiere_csrf_en_acciones(client, admin):
    hacer_login(client)
    assert client.post("/api/backups").status_code == 403                       # sin token
    ok = client.post("/api/backups", headers={"X-CSRF-Token": token_csrf(client)})
    assert ok.status_code == 200 and ok.json()["solo_en_la_notebook"] is True


def test_cambiar_password_cierra_sesiones(client, admin, db):
    hacer_login(client)
    assert client.get("/", follow_redirects=False).status_code == 200
    usuarios.cambiar_password(db, db.get(Usuario, admin.id), "Otra-Clave-9")
    db.commit()
    assert client.get("/", follow_redirects=False).status_code == 303


def test_cabeceras_de_seguridad(client):
    r = client.get("/login")
    assert r.headers["X-Frame-Options"] == "DENY" and "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert "httponly" in r.headers["set-cookie"].lower()
