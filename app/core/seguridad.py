"""Contraseñas (Argon2id) y tokens CSRF."""
from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.errores import ErrorValidacion

_hasher = PasswordHasher()  # argon2-cffi usa Argon2id por defecto
LARGO_MINIMO_PASSWORD = 8


def hashear_password(password: str) -> str:
    return _hasher.hash(password)


def verificar_password(password: str, hash_guardado: str) -> bool:
    try:
        return _hasher.verify(hash_guardado, password)
    except (VerificationError, InvalidHashError):
        return False


def necesita_rehash(hash_guardado: str) -> bool:
    return _hasher.check_needs_rehash(hash_guardado)


def validar_password(password: str, username: str = "") -> None:
    if len(password) < LARGO_MINIMO_PASSWORD:
        raise ErrorValidacion(f"La contraseña debe tener al menos {LARGO_MINIMO_PASSWORD} caracteres")
    if username and password.lower() == username.lower():
        raise ErrorValidacion("La contraseña no puede ser igual al usuario")
    if len(set(password)) < 3:
        raise ErrorValidacion("La contraseña es demasiado simple")


def nuevo_token_csrf() -> str:
    return secrets.token_urlsafe(32)


def tokens_iguales(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and secrets.compare_digest(a, b)
