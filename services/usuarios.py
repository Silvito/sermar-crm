from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errores import ErrorAutenticacion, ErrorValidacion
from app.core.seguridad import (hashear_password, necesita_rehash, validar_password,
                                verificar_password)
from app.models import Usuario
from app.models.constantes import Rol
from app.services import auditoria

MAX_INTENTOS = 5
BLOQUEO_MINUTOS = 15
_USERNAME = re.compile(r"^[a-z0-9._-]{3,30}$")
# Hash falso para igualar tiempos cuando el usuario no existe.
_HASH_FALSO = hashear_password("sermar-hash-de-relleno")


def _normalizar_username(username: str) -> str:
    return (username or "").strip().lower()


def crear_usuario(db: Session, *, username: str, password: str, nombre_completo: str,
                  rol: str = Rol.OPERADOR, actor: Usuario | None = None) -> Usuario:
    username = _normalizar_username(username)
    if not _USERNAME.match(username):
        raise ErrorValidacion("El usuario debe tener entre 3 y 30 caracteres: letras, números, punto, guion o guion bajo")
    if rol not in Rol.TODOS:
        raise ErrorValidacion("Rol inválido")
    if not nombre_completo.strip():
        raise ErrorValidacion("El nombre es obligatorio")
    validar_password(password, username)
    if db.scalar(select(Usuario).where(Usuario.username == username)):
        raise ErrorValidacion("Ya existe un usuario con ese nombre")
    usuario = Usuario(username=username, nombre_completo=nombre_completo.strip(),
                      password_hash=hashear_password(password), rol=rol)
    db.add(usuario)
    db.flush()
    auditoria.registrar(db, accion="usuario.crear", usuario=actor, usuario_nombre="sistema",
                        entidad_tipo="usuario", entidad_id=usuario.id,
                        detalle={"username": username, "rol": rol})
    return usuario


def autenticar(db: Session, username: str, password: str, ip: str | None = None) -> Usuario:
    """Valida credenciales. Confirma (commit) por su cuenta, porque debe conservar el
    contador de intentos fallidos aunque el login falle."""
    username = _normalizar_username(username)
    usuario = db.scalar(select(Usuario).where(Usuario.username == username))
    ahora = datetime.now()

    if usuario is None:
        verificar_password(password, _HASH_FALSO)
        auditoria.registrar(db, accion="login.fallido", usuario_nombre=username[:50] or "?",
                            detalle={"motivo": "usuario inexistente"}, ip=ip)
        db.commit()
        raise ErrorAutenticacion("Usuario o contraseña incorrectos")

    if usuario.bloqueado_hasta and usuario.bloqueado_hasta > ahora:
        minutos = int((usuario.bloqueado_hasta - ahora).total_seconds() // 60) + 1
        raise ErrorAutenticacion(f"Cuenta bloqueada por intentos fallidos. Reintente en {minutos} min.")

    if not verificar_password(password, usuario.password_hash) or not usuario.activo:
        usuario.intentos_fallidos += 1
        detalle = {"intentos": usuario.intentos_fallidos}
        if usuario.intentos_fallidos >= MAX_INTENTOS:
            usuario.bloqueado_hasta = ahora + timedelta(minutes=BLOQUEO_MINUTOS)
            usuario.intentos_fallidos = 0
            detalle["bloqueado"] = True
        auditoria.registrar(db, accion="login.fallido", usuario=usuario, detalle=detalle, ip=ip)
        db.commit()
        raise ErrorAutenticacion("Usuario o contraseña incorrectos")

    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    usuario.ultimo_acceso = ahora
    if necesita_rehash(usuario.password_hash):
        usuario.password_hash = hashear_password(password)
    auditoria.registrar(db, accion="login.ok", usuario=usuario, ip=ip)
    db.commit()
    return usuario


def cambiar_password(db: Session, usuario: Usuario, nueva: str, actor: Usuario | None = None) -> None:
    validar_password(nueva, usuario.username)
    usuario.password_hash = hashear_password(nueva)
    usuario.sesion_version += 1          # cierra las sesiones abiertas de ese usuario
    usuario.intentos_fallidos = 0
    usuario.bloqueado_hasta = None
    auditoria.registrar(db, accion="usuario.cambiar_password", usuario=actor or usuario,
                        entidad_tipo="usuario", entidad_id=usuario.id)


def contar_admins_activos(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Usuario)
                     .where(Usuario.rol == Rol.ADMIN, Usuario.activo.is_(True))) or 0
