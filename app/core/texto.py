"""Normalización de texto para búsquedas y detección de duplicados."""
import re
import unicodedata


def normalizar_texto(valor: str | None) -> str:
    """MAYÚSCULAS, sin tildes, espacios colapsados. 'Pérez  Juan' -> 'PEREZ JUAN'."""
    if not valor:
        return ""
    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFKD", str(valor)) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sin_tildes).strip().upper()


def normalizar_codigo(valor: str | None) -> str | None:
    """Para patentes, ID_RELOJ y precintos: solo letras y números, en mayúsculas.
    'ab 123-cd' -> 'AB123CD'. Devuelve None si queda vacío."""
    if valor is None:
        return None
    limpio = re.sub(r"[^0-9A-Z]", "", normalizar_texto(str(valor)))
    return limpio or None
