"""Configuración y rutas.

Toda la información del taller vive en UNA carpeta (data/), independiente del código.
Trasladar el sistema a otra PC = copiar esa carpeta (o restaurar un backup).
"""
from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.errores import ErrorValidacion

APP_NOMBRE = "SERMAR"
APP_SUBTITULO = "Gestión integral de taller"
APP_VERSION = "0.11.0"
BASE_DIR = Path(__file__).resolve().parents[2]


def _cargar_env() -> None:
    """Lee un .env opcional (CLAVE=valor). No pisa variables ya definidas."""
    archivo = BASE_DIR / ".env"
    if not archivo.is_file():
        return
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, _, valor = linea.partition("=")
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Rutas:
    data: Path

    @property
    def database(self) -> Path:
        return self.data / "database"

    @property
    def db_file(self) -> Path:
        return self.database / "sermar.db"

    @property
    def uploads(self) -> Path:
        return self.data / "uploads"

    @property
    def backups(self) -> Path:
        return self.data / "backups"

    @property
    def exports(self) -> Path:
        return self.data / "exports"

    @property
    def imports(self) -> Path:
        return self.data / "imports"

    @property
    def config(self) -> Path:
        return self.data / "config"

    @property
    def tmp(self) -> Path:
        return self.data / "tmp"

    @property
    def settings_file(self) -> Path:
        return self.config / "settings.json"

    @property
    def taller_file(self) -> Path:
        """Datos del taller que imprime el certificado (nombre, domicilio, CUIT…). Local: nunca se versiona."""
        return self.config / "taller.json"

    @property
    def secret_file(self) -> Path:
        return self.config / "secret.key"

    def asegurar(self) -> None:
        for carpeta in (self.database, self.uploads, self.backups, self.exports,
                        self.imports, self.config, self.tmp):
            carpeta.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_rutas() -> Rutas:
    _cargar_env()
    valor = os.environ.get("SERMAR_DATA_DIR")
    data = Path(valor).expanduser() if valor else BASE_DIR / "data"
    if not data.is_absolute():
        data = BASE_DIR / data
    return Rutas(data=data.resolve())


# ---- Ajustes de infraestructura (archivo JSON, legible aunque la base falle) ----

SETTINGS_DEFECTO: dict = {
    "backup_dir_externo": "",       # carpeta en pendrive/disco USB; vacío = sin copia externa
    "backup_auto_activo": True,
    "backup_auto_cada_horas": 24,
    "backup_retencion_auto": 30,    # cantidad de backups automáticos a conservar
    "sesion_horas": 12,
    "cookie_https": False,          # True solo si algún día se sirve por HTTPS
    # Configuración fiscal por defecto de los presupuestos (revisar con el contador):
    "iva_modo_defecto": "final",    # final | final_discriminado | neto_mas_iva
    "iva_alicuota_bp_defecto": 2100,  # 2100 = 21 %
    # Recepción digital (formulario público del QR):
    # Nombre de ESTA PC en Tailscale (NOMBRE.RED.ts.net), verificado por un administrador desde SERMAR (no se escribe a
    # mano). El QR apunta a https://NOMBRE/recepcion. Solo el nombre: ningún dato de la cuenta de Tailscale.
    "recepcion_hostname": "",
    "recepcion_puerto": 8001,       # servidor público (solo 127.0.0.1); lo único que publica Tailscale Funnel
    # «Secure» de la cookie del formulario: NO es un ajuste. Lo decide el supervisor (SERMAR_RECEPCION_HTTPS). Un
    # «recepcion_cookie_https» viejo (de la época de Cloudflare) en settings.json se ignora y se borra al guardar.
}
MODOS_PRECIO = ("final", "final_discriminado", "neto_mas_iva")
PUERTO_SERMAR = 8000            # run.bat: el sistema interno. Nunca lo usa ni lo publica la recepción digital


def problemas_de_puertos(datos: dict) -> list[str]:
    """Puerto de la recepción digital: válido y distinto del de SERMAR. Se valida al guardar y, como settings.json
    puede venir de un backup o editarse a mano, también antes de usarlo."""
    valor = datos.get("recepcion_puerto")
    if isinstance(valor, bool) or not isinstance(valor, int):
        return ["El puerto de la recepción digital no es un número válido."]
    problemas = []
    if not 1024 <= valor <= 65535:
        problemas.append(f"El puerto del formulario ({valor}) tiene que estar entre 1024 y 65535.")
    if valor == PUERTO_SERMAR:
        problemas.append(f"El puerto del formulario no puede ser {PUERTO_SERMAR}: es el de SERMAR.")
    return problemas


_LIMITES = {
    "backup_auto_cada_horas": (1, 720),
    "backup_retencion_auto": (1, 365),
    "sesion_horas": (1, 72),
    "iva_alicuota_bp_defecto": (0, 10000),
    "recepcion_puerto": (1024, 65535),
}


def cargar_settings() -> dict:
    datos = dict(SETTINGS_DEFECTO)
    try:
        leido = json.loads(get_rutas().settings_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        leido = {}
    for clave in SETTINGS_DEFECTO:
        if clave in leido:
            datos[clave] = leido[clave]
    return datos


def guardar_settings(cambios: dict) -> dict:
    for clave, valor in cambios.items():
        if clave not in SETTINGS_DEFECTO:
            raise ErrorValidacion(f"Ajuste desconocido: {clave}")
        modelo = SETTINGS_DEFECTO[clave]
        if isinstance(modelo, bool):
            if not isinstance(valor, bool):
                raise ErrorValidacion(f"{clave} debe ser verdadero o falso")
        elif isinstance(modelo, int):
            if isinstance(valor, bool) or not isinstance(valor, int):
                raise ErrorValidacion(f"{clave} debe ser un número entero")
            minimo, maximo = _LIMITES[clave]
            if not minimo <= valor <= maximo:
                raise ErrorValidacion(f"{clave} debe estar entre {minimo} y {maximo}")
        elif not isinstance(valor, str):
            raise ErrorValidacion(f"{clave} debe ser texto")
        if clave == "iva_modo_defecto" and valor not in MODOS_PRECIO:
            raise ErrorValidacion("Modo de precio inválido")
        if clave == "recepcion_hostname" and valor:
            from app.services.tailscale import hostname_valido
            if hostname_valido(valor) != valor:
                raise ErrorValidacion("El nombre de Tailscale no es válido.")
    datos = cargar_settings()
    datos.update(cambios)
    if "recepcion_puerto" in cambios:
        problemas = problemas_de_puertos(datos)
        if problemas:
            raise ErrorValidacion(" ".join(problemas))
    rutas = get_rutas()
    rutas.config.mkdir(parents=True, exist_ok=True)
    temporal = rutas.settings_file.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporal, rutas.settings_file)
    return datos


def clave_derivada(proposito: str) -> str:
    """Clave propia para un uso (p. ej. la sesión del formulario público), derivada de la clave principal con HMAC:
    una cookie o un comprobante de un uso no sirven en otro (el sistema interno y el formulario público no comparten
    claves)."""
    import hashlib
    import hmac
    return hmac.new(obtener_secret_key().encode("utf-8"), f"sermar:{proposito}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def obtener_secret_key() -> str:
    """Clave de firma de sesiones. Se genera una vez y NO se incluye en los backups."""
    desde_env = os.environ.get("SERMAR_SECRET_KEY")
    if desde_env:
        return desde_env
    rutas = get_rutas()
    rutas.config.mkdir(parents=True, exist_ok=True)
    if rutas.secret_file.is_file():
        clave = rutas.secret_file.read_text(encoding="utf-8").strip()
        if clave:
            return clave
    clave = secrets.token_urlsafe(48)
    rutas.secret_file.write_text(clave, encoding="utf-8")
    try:
        os.chmod(rutas.secret_file, 0o600)
    except OSError:
        pass
    return clave
