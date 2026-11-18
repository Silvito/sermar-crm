"""Recepción digital como servicio: habilitación administrativa, estado de los procesos y supervisor.

Dos controles INDEPENDIENTES:
  1. Administrativo (desde SERMAR, solo administradores): tabla recepcion_habilitacion de la base (una fila), fuente
     ÚNICA de verdad. Se cambia en la MISMA transacción que su registro de actividad: si algo falla, no cambia nada.
     El proceso público la lee en CADA solicitud y la confirmación de una recepción toma antes el bloqueo de
     escritura de esa fila (una deshabilitación ya confirmada nunca deja pasar una recepción nueva). Si no se puede
     leer, se considera deshabilitada (falla cerrada). No borra ni modifica recepciones.
  2. Proceso (desde Windows): run_recepcion.bat inicia el servidor público (127.0.0.1:8001) y el túnel HTTPS;
     stop_recepcion.bat (o Ctrl+C) los cierra. Sin el proceso no hay formulario: SERMAR (run.bat) no lo sirve.

Seguridad del túnel (lo que se ejecuta y lo que se publica NO sale de archivos que se puedan editar o restaurar):
  - Programa: solo cloudflared.exe instalado en Archivos de programa (carpeta que solo modifica un administrador),
    con firma Authenticode VÁLIDA cuyo firmante es «Cloudflare, Inc.». No hay ningún ajuste para cambiarlo. Después
    de lanzarlo se comprueba que el proceso corre ese mismo archivo.
  - Configuración: SERMAR NO usa el config.yml del usuario. Genera la suya con exactamente dos reglas (el nombre
    público -> http://127.0.0.1:<puerto> y un 404 para todo lo demás) y le pasa a cloudflared solo esa. Del usuario
    toma únicamente el identificador del túnel y su archivo de credenciales (JSON estricto, en la carpeta
    .cloudflared del usuario, fuera del proyecto y de los backups). Las variables de entorno TUNNEL_* no pasan.
  - Verificación en vivo: cloudflared muestra en 127.0.0.1:<métricas>/config la configuración que REALMENTE aplica.
    El supervisor la compara COMPLETA con la esperada (config_esperada) al arrancar y cada pocos segundos, con una
    lista cerrada de claves: cualquier clave, regla, opción o valor distinto (configuración remota, otra regla u
    otro destino, bastión, proxy, enrutamiento de red privada, otro túnel...) corta todo. Si no la puede verificar,
    no deja el túnel abierto.

Procesos (app/core/procesos.py): mutex con nombre (una sola instancia), evento con nombre (pedido de cierre) y grupo
de procesos con nombre (si el supervisor termina, Windows cierra a sus hijos). Nunca se cierra un proceso por PID.

Arranque y cierre casi simultáneos (protocolo; ver detener() y Supervisor.iniciar()):
  - stop_recepcion.bat SIEMPRE deja un pedido de cierre con su hora (data/tmp/recepcion_detener.json), tomada con
    el mutex de arbitraje en la mano. Haya o no instancia: así no se pierde aunque el supervisor todavía no haya
    creado nada (por ejemplo, mientras Python carga).
  - El supervisor obedece un pedido cuya hora es POSTERIOR al momento en que se lanzó run_recepcion.bat (la creación
    de su proceso, según Windows). Uno anterior es de un cierre viejo y no impide arrancar. El archivo no se borra
    nunca (no hay carreras al borrarlo): cada pedido nuevo lo reemplaza, siempre con una hora mayor.
  - El supervisor revisa el pedido (y el evento) al crear la instancia, antes de lanzar el servidor y antes de lanzar
    cloudflared, y después en cada vuelta de vigilancia.
  - Crear la instancia + escribir su estado, y (en el cierre) mirar si hay instancia + dejar el pedido + borrar un
    estado viejo, se hacen con el mutex de arbitraje: el cierre nunca borra el estado de una instancia que se está
    creando, y si la instancia ya existe, además se activa su evento (cierre inmediato).
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import procesos
from app.core.config import BASE_DIR, cargar_settings, get_rutas, problemas_de_puertos
from app.core.errores import ErrorValidacion
from app.models import RegistroActividad, Usuario
from app.services import auditoria

ACCION_HABILITAR = "recepcion.habilitar"
ACCION_DESHABILITAR = "recepcion.deshabilitar"
RUTA_SALUD = "/recepcion/salud"
IDENTIFICACION = "sermar-recepcion"
FIRMANTE_CLOUDFLARE = "Cloudflare, Inc."


# ---------------------------------------------------------------- control administrativo

class RecepcionDeshabilitada(ErrorValidacion):
    """La recepción digital no está habilitada (se detectó con el bloqueo tomado, justo antes de guardar)."""


def _leer_habilitada(db: Session) -> bool:
    return db.execute(text("SELECT habilitada FROM recepcion_habilitacion WHERE id = 1")).scalar() in (1, True)


def habilitada(db: Session | None = None) -> bool:
    """¿El taller habilitó la recepción digital? Se lee de la base en cada llamada. Ante cualquier problema para
    leerlo (base bloqueada, tabla inexistente, sin fila): NO (falla cerrada)."""
    try:
        if db is not None:
            return _leer_habilitada(db)
        from app.core.db import get_sessionmaker
        with get_sessionmaker()() as sesion:
            return _leer_habilitada(sesion)
    except Exception:
        return False


def tomar_bloqueo(db: Session) -> None:
    """Primera sentencia de la transacción: una escritura (sin cambios) sobre la fila de habilitación. SQLite toma el
    bloqueo de escritura y lo conserva hasta el commit o el rollback: mientras tanto nadie puede cambiar la
    habilitación (y viceversa). Así una lectura posterior de la habilitación vale hasta confirmar."""
    if db.execute(text("UPDATE recepcion_habilitacion SET id = id WHERE id = 1")).rowcount != 1:
        raise ErrorValidacion("Falta la configuración de la recepción digital en la base (¿está actualizada?).")


def cambiar_habilitacion(db: Session, actor: Usuario, habilitar: bool) -> bool:
    """Cambia la habilitación y la registra en la actividad, en la MISMA transacción (no hace commit: lo hace la
    ruta). Si falla el registro o el commit, la ruta revierte y el estado queda como estaba."""
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede habilitar o deshabilitar la recepción digital.")
    tomar_bloqueo(db)
    anterior = _leer_habilitada(db)
    db.execute(text("UPDATE recepcion_habilitacion SET habilitada = :h, cambiado_en = :t, cambiado_por_id = :u "
                    "WHERE id = 1"), {"h": bool(habilitar), "t": datetime.now(), "u": actor.id})
    auditoria.registrar(db, accion=ACCION_HABILITAR if habilitar else ACCION_DESHABILITAR, usuario=actor,
                        entidad_tipo="configuracion", detalle={"antes": anterior, "despues": bool(habilitar)})
    db.flush()
    return bool(habilitar)


def ultimo_cambio(db: Session) -> RegistroActividad | None:
    return db.scalar(select(RegistroActividad)
                     .where(RegistroActividad.accion.in_((ACCION_HABILITAR, ACCION_DESHABILITAR)))
                     .order_by(RegistroActividad.id.desc()).limit(1))


# ---------------------------------------------------------------- puertos y consultas locales

def puertos() -> tuple[int, int]:
    """(formulario, métricas del túnel). Si settings.json trae valores inválidos (editado o restaurado), los de
    fábrica para CONSULTAR; el supervisor no arranca con ellos (problemas_de_puertos)."""
    s = cargar_settings()
    if problemas_de_puertos(s):
        return 8001, 8002
    return int(s["recepcion_puerto"]), int(s["recepcion_puerto_metricas"])


def _consultar(url: str, espera: float = 0.8) -> tuple[int, bytes] | None:
    """(código, contenido) o None si no responde. Solo direcciones de esta PC (127.0.0.1)."""
    try:
        with urllib.request.urlopen(url, timeout=espera) as r:      # noqa: S310
            return r.status, r.read(256 * 1024)
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read(256 * 1024)
        except OSError:
            return e.code, b""
    except (OSError, ValueError):
        return None


def servidor_funcionando(puerto: int | None = None) -> bool:
    puerto = puerto or puertos()[0]
    r = _consultar(f"http://127.0.0.1:{puerto}{RUTA_SALUD}")
    if not r or r[0] != 200:
        return False
    try:
        return json.loads(r[1]).get("servicio") == IDENTIFICACION
    except (ValueError, AttributeError):
        return False


def metricas_responden(puerto_metricas: int) -> bool:
    return _consultar(f"http://127.0.0.1:{puerto_metricas}/ready") is not None


def _misma_identidad(a: dict | None, b: dict | None) -> bool:
    return bool(a) and bool(b) and all(a.get(k) == b.get(k) for k in ("pid", "creado", "ruta"))


def _ready_valido(contenido: bytes) -> dict | None:
    """Respuesta de /ready de cloudflared: {"status": int, "readyConnections": int, "connectorId": UUID}."""
    try:
        datos = json.loads(contenido, object_pairs_hook=_sin_duplicados)
        if not isinstance(datos, dict):
            return None
        estado, conexiones = datos.get("status"), datos.get("readyConnections")
        if type(estado) is not int or type(conexiones) is not int or conexiones < 0:
            return None
        uuid.UUID(str(datos.get("connectorId")))
        return datos
    except (ValueError, TypeError):
        return None


def verificar_tunel(puerto_metricas: int, esperado: dict | None, plan: dict | None) -> tuple[str, str]:
    """Estado VERIFICADO del túnel -> (estado, detalle). Solo es «conectado» si TODO se comprueba:
      - quien responde en 127.0.0.1:<métricas> es el proceso que inició el supervisor (PID + hora de creación +
        ruta del ejecutable, tomados de la tabla TCP de Windows; no alcanza con que algo conteste 200);
      - /ready devuelve el JSON de cloudflared, con al menos una conexión;
      - /config coincide con la configuración generada por SERMAR (verificar_config_efectiva).
    Estados: 'detenido' (nada responde) | 'iniciado' (es el nuestro, todavía sin conexión) | 'conectado' |
    'error' (responde otro programa, la respuesta o la configuración no son las esperadas, o no se puede verificar)."""
    r = _consultar(f"http://127.0.0.1:{puerto_metricas}/ready")
    if r is None:
        if esperado and _misma_identidad(procesos.identidad(esperado.get("pid")), esperado):
            return "iniciado", "abriendo el túnel"
        return "detenido", ""
    if not esperado:
        return "error", "algo responde en el puerto del túnel, pero no lo inició la recepción digital"
    dueño = procesos.propietario_puerto(puerto_metricas)
    if not _misma_identidad(procesos.identidad(dueño) if dueño else None, esperado):
        return "error", "el programa que responde en el puerto del túnel no es el que inició SERMAR"
    datos = _ready_valido(r[1])
    if datos is None:
        return "error", "el túnel dio una respuesta que no se puede verificar"
    if not plan:
        return "error", "no se puede verificar la configuración del túnel"
    problemas = verificar_config_efectiva(config_efectiva(puerto_metricas), plan)
    if problemas:
        return "error", "; ".join(problemas)
    if r[0] == 200 and datos["status"] == 200 and datos["readyConnections"] >= 1:
        return "conectado", f"{datos['readyConnections']} conexión(es) con Cloudflare"
    return "iniciado", "sin conexión con Cloudflare todavía"


# ---------------------------------------------------------------- programa del túnel (no configurable)

def ubicaciones_confiables() -> list[Path]:
    """Donde lo instala el instalador oficial (MSI / winget): carpetas que solo modifica un administrador."""
    vistas, salida = set(), []
    for variable in ("ProgramFiles(x86)", "ProgramW6432", "ProgramFiles"):
        base = os.environ.get(variable)
        if base:
            ruta = Path(base) / "cloudflared" / "cloudflared.exe"
            clave = os.path.normcase(str(ruta))
            if clave not in vistas:
                vistas.add(clave)
                salida.append(ruta)
    return salida


_CACHE_FIRMAS: dict = {}


def firma_authenticode(ruta: Path) -> dict | None:
    """{'estado', 'firmante'} según Windows (Get-AuthenticodeSignature: firma y cadena de confianza). Se recuerda
    mientras el archivo no cambie (ruta, tamaño, fecha)."""
    if not procesos.ES_WINDOWS:
        return None
    try:
        st = ruta.stat()
    except OSError:
        return None
    clave = (os.path.normcase(str(ruta)), st.st_size, st.st_mtime_ns)
    if clave in _CACHE_FIRMAS:
        return _CACHE_FIRMAS[clave]
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:SERMAR_RUTA_FIRMA; "
              "@{ estado = [string]$s.Status; sujeto = [string]$s.SignerCertificate.Subject } | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, timeout=60, env={**os.environ, "SERMAR_RUTA_FIRMA": str(ruta)},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        datos = json.loads(r.stdout.decode("utf-8", "replace").strip() or "null")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if not isinstance(datos, dict):
        return None
    m = re.search(r'(?:^|,\s*)O=(?:"([^"]*)"|([^,]*))', datos.get("sujeto") or "")
    resultado = {"estado": datos.get("estado"), "firmante": (m.group(1) or m.group(2)).strip() if m else None}
    _CACHE_FIRMAS[clave] = resultado
    return resultado


def verificar_cloudflared(ruta: Path) -> list[str]:
    """Problemas que impiden ejecutar ese archivo como túnel (vacío = es el cloudflared oficial instalado)."""
    if not procesos.ES_WINDOWS:
        return ["La recepción digital solo funciona en Windows."]
    confiables = {os.path.normcase(str(p)) for p in ubicaciones_confiables()}
    if os.path.normcase(os.path.abspath(str(ruta))) not in confiables:
        return [f"{ruta} no es la ubicación del instalador oficial de cloudflared (Archivos de programa)."]
    if not ruta.is_file() or ruta.is_symlink():
        return [f"No está instalado cloudflared en {ruta.parent}."]
    firma = firma_authenticode(ruta)
    if firma is None:
        return ["No se pudo verificar la firma digital de cloudflared.exe."]
    if firma["estado"] != "Valid":
        return [f"La firma digital de cloudflared.exe no es válida ({firma['estado']})."]
    if firma["firmante"] != FIRMANTE_CLOUDFLARE:
        return [f"cloudflared.exe está firmado por «{firma['firmante']}», no por {FIRMANTE_CLOUDFLARE}."]
    return []


def resolver_cloudflared() -> tuple[Path | None, list[str]]:
    candidatos = [p for p in ubicaciones_confiables() if p.is_file()]
    if not candidatos:
        return None, ["No está instalado cloudflared (el programa del túnel) en Archivos de programa. Ver README."]
    problemas = []
    for ruta in candidatos:
        p = verificar_cloudflared(ruta)
        if not p:
            return ruta, []
        problemas += p
    return None, problemas


# ---------------------------------------------------------------- túnel: credenciales y configuración generada

_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def carpeta_cloudflared() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home()) / ".cloudflared"


def _dentro_del_proyecto(ruta: Path) -> bool:
    try:
        ruta.resolve().relative_to(BASE_DIR.resolve())
        return True
    except (ValueError, OSError):
        return False


def _sin_duplicados(pares):
    datos = {}
    for clave, valor in pares:
        if clave in datos:
            raise ValueError(f"clave repetida: {clave}")
        datos[clave] = valor
    return datos


def leer_credenciales(ruta: Path) -> dict:
    """Archivo de credenciales de cloudflared: JSON estricto, un objeto, sin claves repetidas, con AccountTag,
    TunnelSecret y TunnelID (UUID). ValueError si no se puede verificar sin ambigüedad. Nunca se muestra el secreto."""
    if not ruta.is_file() or ruta.is_symlink():
        raise ValueError("no existe el archivo de credenciales del túnel")
    if ruta.stat().st_size > 16 * 1024:
        raise ValueError("el archivo de credenciales es demasiado grande")
    datos = json.loads(ruta.read_text(encoding="utf-8"), object_pairs_hook=_sin_duplicados)
    if not isinstance(datos, dict):
        raise ValueError("el archivo de credenciales no tiene el formato esperado")
    for clave in ("AccountTag", "TunnelSecret", "TunnelID"):
        if not isinstance(datos.get(clave), str) or not datos[clave].strip():
            raise ValueError(f"al archivo de credenciales le falta {clave}")
    datos["TunnelID"] = str(uuid.UUID(datos["TunnelID"]))
    return datos


def preparar_tunel(puerto: int) -> tuple[list[str], list[str], dict]:
    """-> (errores que impiden iniciar el túnel, advertencias, plan). No ejecuta nada."""
    from app.services.qr import problemas_de_url
    errores, advertencias, plan = [], [], {"puerto": puerto}
    url = (cargar_settings().get("recepcion_url_publica") or "").strip()
    host = (urlsplit(url).hostname or "").lower() if url else ""
    if not url:
        errores.append("Falta la dirección pública del formulario (Recepciones → Código QR).")
    elif problemas_de_url(url)[0] or urlsplit(url).scheme != "https" or not _HOST.match(host):
        errores.append("La dirección pública del formulario tiene que ser https://NOMBRE/recepcion, con un nombre "
                       "de Internet válido.")
    else:
        plan["hostname"] = host
    carpeta = carpeta_cloudflared()
    if _dentro_del_proyecto(carpeta):
        errores.append("La carpeta de credenciales del túnel no puede estar dentro de la carpeta de SERMAR.")
        return errores, advertencias, plan
    elegido = (cargar_settings().get("recepcion_tunel_id") or "").strip()
    if elegido:
        try:
            elegido = str(uuid.UUID(elegido))
        except ValueError:
            errores.append("El identificador del túnel (recepcion_tunel_id) no es válido.")
            return errores, advertencias, plan
        candidatos = [carpeta / f"{elegido}.json"]
    else:
        candidatos = []
        if carpeta.is_dir():
            for archivo in carpeta.glob("*.json"):
                try:
                    uuid.UUID(archivo.stem)
                    candidatos.append(archivo)
                except ValueError:
                    pass
        if len(candidatos) > 1:
            errores.append("Hay varios túneles en la carpeta .cloudflared: indique cuál usar en "
                           "«recepcion_tunel_id» (settings.json).")
            return errores, advertencias, plan
    if not candidatos or not candidatos[0].is_file():
        errores.append(f"No se encontraron las credenciales del túnel en {carpeta}. Ver README: «Túnel permanente».")
        return errores, advertencias, plan
    try:
        cred = leer_credenciales(candidatos[0])
    except (ValueError, OSError) as exc:
        errores.append(f"Las credenciales del túnel no se pueden verificar: {exc}.")
        return errores, advertencias, plan
    if cred["TunnelID"] != candidatos[0].stem.lower():
        errores.append("El archivo de credenciales no corresponde al túnel de su nombre.")
        return errores, advertencias, plan
    plan.update(tunel_id=cred["TunnelID"], credenciales=str(candidatos[0].resolve()))
    if (carpeta / "config.yml").exists() or (carpeta / "config.yaml").exists():
        advertencias.append("Hay un config.yml en la carpeta .cloudflared: SERMAR no lo usa (genera su propia "
                            "configuración, que publica solo el formulario).")
    return errores, advertencias, plan


def texto_config(plan: dict) -> str:
    """La ÚNICA configuración que recibe cloudflared. Todos los valores ya están validados y van entre comillas
    dobles (JSON es YAML válido): no hay forma de inyectar otra regla."""
    destino = "http://127.0.0.1:%d" % int(plan["puerto"])
    return "\n".join([
        "tunnel: " + json.dumps(plan["tunel_id"]),
        "credentials-file: " + json.dumps(plan["credenciales"]),
        "ingress:",
        "  - hostname: " + json.dumps(plan["hostname"]),
        "    service: " + json.dumps(destino),
        "  - service: " + json.dumps("http_status:404"),
        "",
    ])


# Configuración efectiva que informa cloudflared en /config ({"version", "config": {"ingress", "warp-routing",
# "originRequest"}}), con los valores por defecto de cloudflared (ingress/config.go). Es una lista CERRADA: una clave
# que no esté acá, o un valor distinto, hace que el túnel se considere no verificado y se cierre. Única
# normalización (diferencias de formato conocidas entre versiones de cloudflared, no de contenido):
#   - una opción que no aparece vale lo de fábrica (algunas versiones omiten las que no se cambiaron);
#   - los tiempos pueden venir en segundos (30) o como texto de duración ("30s", "1m30s");
#   - una lista o un objeto vacío puede venir como null;
#   - el nombre público se compara sin distinguir mayúsculas y la ruta vacía ("" o null) es «sin ruta»;
#   - «tunnel» y «credentials-file» no los informa cloudflared: si aparecen, deben ser los de SERMAR.
# Si una versión nueva de cloudflared informara otra clave, el túnel NO abre (falla cerrada) hasta revisar este código.
_ORIGEN_DEFECTO = {
    "connectTimeout": 30.0, "tlsTimeout": 10.0, "tcpKeepAlive": 30.0, "noHappyEyeballs": False,
    "keepAliveTimeout": 90.0, "keepAliveConnections": 100, "httpHostHeader": "", "originServerName": "",
    "matchSNItoHost": False, "caPool": "", "noTLSVerify": False, "disableChunkedEncoding": False,
    "bastionMode": False, "proxyAddress": "127.0.0.1", "proxyPort": 0, "proxyType": "", "ipRules": [],
    "http2Origin": False, "access": {"required": False, "teamName": "", "audTag": []},
}
_WARP_DEFECTO = {"enabled": False, "connectTimeout": 5.0, "tcpKeepAlive": 30.0, "maxActiveFlows": 0}
_DURACIONES = {"connectTimeout", "tlsTimeout", "tcpKeepAlive", "keepAliveTimeout"}
_CLAVES_CONFIG = {"ingress", "warp-routing", "originRequest", "tunnel", "credentials-file"}
_CLAVES_REGLA = {"hostname", "path", "service", "originRequest"}
_DURACION = re.compile(r"(\d+(?:\.\d+)?)(h|ms|m|s)")
_UNIDADES = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}


class _NoVerificable(Exception):
    """La configuración efectiva tiene algo fuera de la lista cerrada (el mensaje dice qué)."""


def _segundos(valor):
    """Un tiempo de cloudflared en segundos (float), o el valor tal cual si no tiene un formato conocido."""
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    if isinstance(valor, str) and valor and _DURACION.sub("", valor) == "":
        return sum(float(n) * _UNIDADES[u] for n, u in _DURACION.findall(valor))
    return valor


def _normalizar(valor, defecto: dict, ruta: str) -> dict:
    """Objeto de opciones de cloudflared -> exactamente las claves de «defecto», con el formato normalizado."""
    if valor is None:
        valor = {}
    if not isinstance(valor, dict):
        raise _NoVerificable(f"{ruta} no tiene el formato esperado")
    sobrantes = sorted(set(valor) - set(defecto))
    if sobrantes:
        raise _NoVerificable(f"opción no permitida en el túnel: {ruta}.{sobrantes[0]}")
    salida = {}
    for clave, por_defecto in defecto.items():
        v = valor.get(clave, por_defecto)
        if isinstance(por_defecto, dict):
            v = _normalizar(v, por_defecto, f"{ruta}.{clave}")
        elif isinstance(por_defecto, list) and v is None:
            v = []
        elif isinstance(por_defecto, float):                    # los tiempos
            v = _segundos(v)
        salida[clave] = v
    return salida


def config_esperada(plan: dict) -> dict:
    """Lo ÚNICO que se acepta en /config, armado desde el plan de SERMAR (con el formato ya normalizado)."""
    origen = _normalizar({}, _ORIGEN_DEFECTO, "originRequest")
    credenciales = plan.get("credenciales")
    return {"version": -1, "config": {
        "tunnel": (plan.get("tunel_id") or "").lower() or None,
        "credentials-file": os.path.normcase(os.path.abspath(credenciales)) if credenciales else None,
        "ingress": [{"hostname": (plan.get("hostname") or "").lower(), "path": None,
                     "service": "http://127.0.0.1:%d" % int(plan["puerto"]), "originRequest": origen},
                    {"hostname": "", "path": None, "service": "http_status:404", "originRequest": origen}],
        "warp-routing": _normalizar({}, _WARP_DEFECTO, "warp-routing"),
        "originRequest": origen}}


def _efectiva_normalizada(datos, plan: dict) -> dict:
    if not isinstance(datos, dict) or not isinstance(datos.get("config"), dict):
        raise _NoVerificable("no se pudo leer la configuración que aplica el túnel")
    sobrantes = sorted(set(datos) - {"version", "config"})
    if sobrantes:
        raise _NoVerificable(f"respuesta del túnel con datos no esperados: {sobrantes[0]}")
    config = datos["config"]
    sobrantes = sorted(set(config) - _CLAVES_CONFIG)
    if sobrantes:
        raise _NoVerificable(f"opción global no permitida en el túnel: {sobrantes[0]}")
    reglas = config.get("ingress")
    if not isinstance(reglas, list) or not all(isinstance(r, dict) for r in reglas):
        raise _NoVerificable("no se pudieron leer las reglas del túnel")
    normalizadas = []
    for n, regla in enumerate(reglas, 1):
        sobrantes = sorted(set(regla) - _CLAVES_REGLA)
        if sobrantes:
            raise _NoVerificable(f"opción no permitida en la regla {n} del túnel: {sobrantes[0]}")
        host = regla.get("hostname") or ""
        normalizadas.append({"hostname": host.lower() if isinstance(host, str) else host,
                             "path": regla.get("path") or None, "service": regla.get("service"),
                             "originRequest": _normalizar(regla.get("originRequest"), _ORIGEN_DEFECTO,
                                                          f"ingress[{n}].originRequest")})
    esperada = config_esperada(plan)["config"]
    tunel = config.get("tunnel", esperada["tunnel"])
    archivo = config.get("credentials-file", esperada["credentials-file"])
    return {"version": datos.get("version"), "config": {
        "tunnel": tunel.lower() if isinstance(tunel, str) else tunel,
        "credentials-file": os.path.normcase(os.path.abspath(archivo)) if isinstance(archivo, str) and archivo
        else archivo,
        "ingress": normalizadas,
        "warp-routing": _normalizar(config.get("warp-routing"), _WARP_DEFECTO, "warp-routing"),
        "originRequest": _normalizar(config.get("originRequest"), _ORIGEN_DEFECTO, "originRequest")}}


def _diferencias(real, esperado, ruta: str = "") -> list[str]:
    if isinstance(esperado, dict) and isinstance(real, dict):
        salida = []
        for clave in esperado:
            salida += _diferencias(real.get(clave), esperado[clave], f"{ruta}.{clave}" if ruta else clave)
        return salida
    if isinstance(esperado, list) and esperado and isinstance(real, list) and len(real) == len(esperado):
        salida = []
        for n, (a, b) in enumerate(zip(real, esperado), 1):
            salida += _diferencias(a, b, f"{ruta}[{n}]")
        return salida
    if type(real) is type(esperado) and real == esperado:      # True no vale 1, ni "30" vale 30
        return []
    return [f"{ruta} = {json.dumps(real, ensure_ascii=False)[:80]} (se esperaba "
            f"{json.dumps(esperado, ensure_ascii=False)[:80]})"]


def verificar_config_efectiva(datos, plan: dict) -> list[str]:
    """Compara la configuración COMPLETA que cloudflared dice estar aplicando (/config) con config_esperada(plan).
    Vacío = idéntica. Cualquier diferencia, clave de más o dato ilegible -> problemas (el túnel se cierra)."""
    try:
        real = _efectiva_normalizada(datos, plan)
        esperada = config_esperada(plan)
    except _NoVerificable as exc:
        return [str(exc)]
    except (TypeError, ValueError, KeyError, AttributeError):
        return ["no se pudo verificar la configuración que aplica el túnel"]
    problemas = []
    if type(real["version"]) is not int or real["version"] != -1:
        problemas.append("el túnel usa una configuración remota (administrada desde el panel de Cloudflare), no la "
                         "de SERMAR")
    if len(real["config"]["ingress"]) != len(esperada["config"]["ingress"]):
        problemas.append("el túnel tiene reglas distintas de las dos que genera SERMAR")
        real["config"]["ingress"] = esperada["config"]["ingress"] = []
    problemas += [f"configuración del túnel distinta de la de SERMAR: {d}"
                  for d in _diferencias(real["config"], esperada["config"])]
    return problemas


def config_efectiva(puerto_metricas: int):
    r = _consultar(f"http://127.0.0.1:{puerto_metricas}/config", espera=2)
    if not r or r[0] != 200:
        return None
    try:
        return json.loads(r[1], object_pairs_hook=_sin_duplicados)
    except ValueError:
        return None


def _entorno_tunel() -> dict:
    """Sin variables TUNNEL_* / CLOUDFLARED*: no pueden cambiar destinos, credenciales ni modo del túnel."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("TUNNEL", "CLOUDFLARED"))}


# ---------------------------------------------------------------- estado (solo informativo: nunca se usa para cerrar)

def nombre_instancia() -> str:
    """Nombre de los objetos de Windows de esta instalación (uno por carpeta de datos)."""
    return "SERMAR-Recepcion-" + hashlib.sha256(os.path.normcase(str(get_rutas().data)).encode()).hexdigest()[:16]


def _archivo_estado() -> Path:
    return get_rutas().tmp / "recepcion_digital.json"


def _archivo_pedido_cierre() -> Path:
    return get_rutas().tmp / "recepcion_detener.json"


def registrar_pedido_cierre() -> int:
    """Deja el pedido de cierre con la hora actual. Llamar SOLO con el mutex de arbitraje tomado: así cada pedido
    tiene una hora mayor que el anterior (el archivo nunca «retrocede»)."""
    momento = procesos.ahora()
    archivo = _archivo_pedido_cierre()
    archivo.parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo.with_name(f"recepcion_detener.{secrets.token_hex(8)}.tmp")
    temporal.write_text(json.dumps({"pedido": momento}), encoding="utf-8")
    os.replace(temporal, archivo)
    return momento


def leer_pedido_cierre() -> int | None:
    """Hora (FILETIME) del último pedido de cierre, o None si no hay uno legible (no se inventa un pedido)."""
    try:
        valor = json.loads(_archivo_pedido_cierre().read_text(encoding="utf-8")).get("pedido")
    except (OSError, ValueError, AttributeError):
        return None
    return valor if type(valor) is int and valor > 0 else None


def leer_estado() -> dict:
    try:
        datos = json.loads(_archivo_estado().read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def estado_procesos() -> dict:
    """Para la pantalla de SERMAR. El túnel se informa VERIFICADO (verificar_tunel) contra el proceso que registró la
    instancia abierta y la configuración que SERMAR generaría; si no hay instancia abierta, no se cree a nadie."""
    puerto, metricas = puertos()
    abierta = procesos.instancia_abierta(nombre_instancia())
    estado = leer_estado() if abierta else {}
    plan = preparar_tunel(puerto)[2]
    plan = plan if plan.get("hostname") and plan.get("tunel_id") else None
    tunel, detalle = verificar_tunel(metricas, estado.get("tunel") if abierta else None, plan)
    return {"servidor": servidor_funcionando(puerto), "tunel": tunel, "tunel_detalle": detalle, "supervisor": abierta,
            "fase": estado.get("fase"), "puerto": puerto, "puerto_metricas": metricas,
            "desde": estado.get("inicio"), "sin_tunel": bool(estado.get("sin_tunel")),
            "problemas_puertos": problemas_de_puertos(cargar_settings())}


def _puerto_libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", puerto))
            return True
        except OSError:
            return False


# ---------------------------------------------------------------- supervisor (run_recepcion.bat)

def comando_servidor(puerto: int) -> list[str]:
    """Solo en esta PC (127.0.0.1) y sin creer en X-Forwarded-For (--no-proxy-headers): la IP del visitante sale
    únicamente de CF-Connecting-IP (ver api/recepcion_publica._ip)."""
    return [sys.executable, "-m", "uvicorn", "app.main:crear_app_publica", "--factory", "--host", "127.0.0.1",
            "--port", str(int(puerto)), "--no-server-header", "--no-proxy-headers", "--log-level", "warning"]


class Supervisor:
    """Abre el servidor público y el túnel, los vigila y los cierra en orden. Una sola instancia (mutex).

    Los parámetros con guion bajo existen SOLO para las pruebas automáticas (tests/ayudantes/supervisor_prueba.py):
    no se pueden activar desde la línea de comandos, settings.json ni un backup."""
    ESPERA_CIERRE = 8          # segundos de cierre ordenado de cada hijo antes de forzar

    def __init__(self, sin_tunel: bool = False, salida=print, *, _tunel_prueba: list[str] | None = None,
                 _demora_arranque: float = 0, _ignorar_cierre: bool = False, _punto=None):
        self.sin_tunel, self.salida = sin_tunel, salida
        self._tunel_prueba, self._demora, self._ignorar_cierre = _tunel_prueba, _demora_arranque, _ignorar_cierre
        self._punto = _punto or (lambda nombre: None)          # pausas reproducibles, solo pruebas
        self._lanzado: int | None = None                       # cuándo se lanzó este programa (FILETIME)
        self.servidor: subprocess.Popen | None = None
        self.tunel: subprocess.Popen | None = None
        self.instancia: procesos.Instancia | None = None
        self.token = secrets.token_hex(16)
        self._detener = False
        self._ultimo = None
        self._config_generada: Path | None = None
        self._estado: dict = {}
        self._ident_tunel: dict | None = None
        self._plan: dict | None = None

    def _decir(self, texto: str) -> None:
        self.salida(f"[{datetime.now():%H:%M:%S}] {texto}")

    def _cierre_pedido(self) -> bool:
        if self._ignorar_cierre:
            return False
        if self._detener or (self.instancia is not None and self.instancia.cierre_pedido()):
            return True
        pedido = leer_pedido_cierre()                  # un pedido hecho DESPUÉS de lanzar este programa
        return pedido is not None and self._lanzado is not None and pedido >= self._lanzado

    def _esperar(self, condicion, segundos: float) -> bool:
        """Espera la condición; corta antes si se pidió cerrar."""
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            if condicion():
                return True
            if self._cierre_pedido():
                return False
            time.sleep(0.25)
        return condicion()

    # -- estado (solo el dueño de la instancia escribe y borra el suyo)
    def _guardar_estado(self, **cambios) -> None:
        self._estado.update(cambios, token=self.token)
        archivo = _archivo_estado()
        archivo.parent.mkdir(parents=True, exist_ok=True)
        temporal = archivo.with_name(f"recepcion_digital.{self.token}.tmp")
        temporal.write_text(json.dumps(self._estado, indent=2), encoding="utf-8")
        os.replace(temporal, archivo)

    def _borrar_estado_propio(self) -> None:
        if leer_estado().get("token") == self.token:
            _archivo_estado().unlink(missing_ok=True)

    # -- comprobaciones previas: si algo falla no se inicia nada
    def _comprobar(self) -> tuple[list[str], dict]:
        from app.core.migraciones import hay_pendientes
        problemas, plan = [], {}
        if not get_rutas().db_file.exists() or hay_pendientes():
            problemas.append("La base de datos no está creada o no está actualizada: inicie primero SERMAR "
                             "(run.bat) para que se actualice.")
        ajustes = cargar_settings()
        errores_puertos = problemas_de_puertos(ajustes)
        if errores_puertos:
            return problemas + errores_puertos, plan
        puerto, metricas = int(ajustes["recepcion_puerto"]), int(ajustes["recepcion_puerto_metricas"])
        if not _puerto_libre(puerto):
            problemas.append(f"El puerto {puerto} está ocupado (¿quedó abierto otro programa?).")
        if self.sin_tunel:
            return problemas, plan
        if not _puerto_libre(metricas):
            problemas.append(f"El puerto {metricas} (estado del túnel) está ocupado.")
        errores, advertencias, plan = preparar_tunel(puerto)
        problemas += errores
        for a in advertencias:
            self._decir(f"Atención: {a}")
        if self._tunel_prueba is not None:
            plan["exe"] = os.path.normcase(os.path.abspath(self._tunel_prueba[0]))
            plan["comando"] = list(self._tunel_prueba)
        else:
            exe, errores_exe = resolver_cloudflared()
            problemas += errores_exe
            if exe is not None:
                plan["exe"] = os.path.normcase(os.path.abspath(str(exe)))
                plan["comando"] = [str(exe)]
        return problemas, plan

    def _lanzar(self, comando: list[str], env: dict | None = None) -> subprocess.Popen:
        return subprocess.Popen(comando, cwd=str(BASE_DIR), env=env if env is not None else os.environ.copy(),
                                **procesos.opciones_de_hijo())

    def iniciar(self) -> int:
        if not procesos.ES_WINDOWS:
            self._decir("NO SE INICIÓ: la recepción digital solo funciona en Windows.")
            return 2
        base = nombre_instancia()
        try:
            self._lanzado = procesos.momento_de_inicio()
            self._punto("antes_instancia")
            instancia = procesos.Instancia(base)
            with procesos.Arbitraje(base):                 # el cierre no se intercala entre crear y registrar
                propia = instancia.crear(punto=self._punto)
                if propia:
                    self.instancia = instancia
                    try:
                        self._guardar_estado(fase="iniciando", supervisor=procesos.identidad(os.getpid()),
                                             inicio=datetime.now().isoformat(timespec="seconds"),
                                             sin_tunel=self.sin_tunel)
                    except OSError:
                        instancia.liberar()
                        raise
        except (OSError, TimeoutError) as exc:
            self._decir(f"NO SE INICIÓ: {exc}")
            return 2
        if not propia:                                         # no toca nada de la instancia que está abierta
            self._decir("NO SE INICIÓ: la recepción digital ya está abierta en otra ventana. Ciérrela primero "
                        "(stop_recepcion.bat).")
            return 2
        self._instalar_senales()
        try:
            if self._cierre_pedido():
                self._decir("Se pidió cerrar antes de terminar de iniciar: no se abrió nada.")
                return 0
            return self._arrancar_y_vigilar()
        except KeyboardInterrupt:
            self._decir("Cerrando (Ctrl+C)...")
            return 0
        finally:
            self._guardar_estado(fase="cerrando")
            self._cerrar_hijos()
            if self._config_generada is not None:
                self._config_generada.unlink(missing_ok=True)
            self._borrar_estado_propio()
            self.instancia.liberar()
            self._decir("Recepción digital cerrada: servidor público y túnel detenidos.")

    def _arrancar_y_vigilar(self) -> int:
        if self._demora and not self._esperar(lambda: False, self._demora) and self._cierre_pedido():
            self._decir("Se pidió cerrar durante el arranque.")
            return 0
        problemas, plan = self._comprobar()
        if problemas:
            for p in problemas:
                self._decir(f"NO SE INICIÓ: {p}")
            return 2
        self._punto("antes_servidor")
        if self._cierre_pedido():
            self._decir("Se pidió cerrar durante el arranque: no se abrió el servidor público.")
            return 0
        puerto, metricas = puertos()
        self._decir(f"Iniciando el servidor público en 127.0.0.1:{puerto} (solo esta PC)...")
        # Con túnel el formulario solo se usa por HTTPS: la cookie de sesión del público va con «Secure».
        entorno = {**os.environ, "SERMAR_RECEPCION_HTTPS": "0" if self.sin_tunel else "1"}
        self.servidor = self._lanzar(comando_servidor(puerto), env=entorno)
        self._guardar_estado(servidor=procesos.identidad(self.servidor.pid), puerto=puerto, puerto_metricas=metricas)
        if not self._esperar(lambda: servidor_funcionando(puerto) or self.servidor.poll() is not None, 40):
            if self._cierre_pedido():
                self._decir("Se pidió cerrar durante el arranque.")
                return 0
        if self.servidor.poll() is not None or not servidor_funcionando(puerto):
            self._decir("NO SE INICIÓ: el servidor público no respondió.")
            return 3
        self._plan = plan
        if not self.sin_tunel:
            error = self._abrir_tunel(plan, metricas)
            if error is not None:
                return error
        self._guardar_estado(fase="funcionando")
        self._decir("Listo. Para cerrar: Ctrl+C en esta ventana o stop_recepcion.bat.")
        return self._vigilar(puerto, metricas, plan)

    def _abrir_tunel(self, plan: dict, metricas: int) -> int | None:
        self._punto("antes_tunel")
        if self._cierre_pedido():
            self._decir("Se pidió cerrar durante el arranque: no se abrió el túnel.")
            return 0
        self._config_generada = get_rutas().tmp / f"recepcion_tunel_{self.token}.yml"
        self._config_generada.write_text(texto_config(plan), encoding="utf-8")
        self._decir("Iniciando el túnel (publica solo el formulario)...")
        self.tunel = self._lanzar([*plan["comando"], "tunnel", "--config", str(self._config_generada),
                                   "--metrics", f"127.0.0.1:{metricas}", "--grace-period", "3s", "--no-autoupdate",
                                   "--loglevel", "warn", "run"], env=_entorno_tunel())
        ident = procesos.identidad(self.tunel.pid)
        if ident is None or ident["ruta"] != plan["exe"]:
            self._decir("NO SE INICIÓ: el programa del túnel que quedó corriendo no es el verificado.")
            return 6
        self._ident_tunel = ident
        self._guardar_estado(tunel=ident)
        if not self._esperar(lambda: metricas_responden(metricas) or self.tunel.poll() is not None, 30):
            if self._cierre_pedido():
                return 0
        if self.tunel.poll() is not None:
            self._decir("NO SE INICIÓ: el túnel se cerró al arrancar.")
            return 5
        estado, detalle = verificar_tunel(metricas, ident, plan)
        if estado in ("error", "detenido"):
            self._decir("SE CERRÓ EL TÚNEL: " + (detalle or "no se pudo verificar") + ".")
            return 6
        return None

    def _instalar_senales(self) -> None:
        def pedir(*_):
            self._detener = True
        for nombre in ("SIGBREAK", "SIGTERM"):
            if hasattr(signal, nombre):
                try:
                    signal.signal(getattr(signal, nombre), pedir)
                except (ValueError, OSError):
                    pass

    def _vigilar(self, puerto: int, metricas: int, plan: dict) -> int:
        vuelta, fallas_config = 0, 0
        while True:
            if self._cierre_pedido():
                self._decir("Se pidió cerrar la recepción digital...")
                return 0
            if self.servidor.poll() is not None:
                self._decir("El servidor público se detuvo: se cierra también el túnel.")
                return 4
            if self.tunel is not None and self.tunel.poll() is not None:
                self._decir("El túnel se detuvo: se cierra también el servidor público.")
                return 5
            if self.tunel is not None and vuelta % 2 == 0:        # la configuración remota puede llegar después
                estado, detalle = verificar_tunel(metricas, self._ident_tunel, plan)
                fallas_config = fallas_config + 1 if estado == "iniciado" and not metricas_responden(metricas) else 0
                if estado in ("error", "detenido") or fallas_config >= 3:
                    self._decir("SE CERRÓ EL TÚNEL: " + (detalle or "no se puede verificar el túnel") + ".")
                    return 6
            if vuelta % 3 == 0:
                self._informar(puerto, metricas)
            if vuelta % 30 == 0:
                try:
                    os.utime(_archivo_estado())          # que la limpieza de data/tmp no lo borre
                except OSError:
                    pass
            vuelta += 1
            time.sleep(1)

    def _informar(self, puerto: int, metricas: int) -> None:
        tunel = None if self.sin_tunel else verificar_tunel(metricas, self._ident_tunel, self._plan)[0]
        actual = (servidor_funcionando(puerto), tunel, habilitada())
        if actual == self._ultimo:
            return
        self._ultimo = actual
        servidor, tunel, admin = actual
        textos = {"conectado": "CONECTADO y verificado (publica solo el formulario)",
                  "iniciado": "iniciado, todavía sin conexión", "error": "ERROR (no se puede verificar)",
                  "detenido": "detenido", None: "no se usa (solo prueba local)"}
        self._decir(f"Servidor público: {'FUNCIONANDO' if servidor else 'no responde'} | Túnel: {textos[tunel]} | "
                    f"En SERMAR: {'HABILITADA' if admin else 'DESHABILITADA (no acepta envíos)'}")

    def _cerrar_hijos(self) -> None:
        for proceso in (self.tunel, self.servidor):         # primero el túnel: deja de entrar tráfico
            if proceso is not None and proceso.poll() is None:
                procesos.pedir_cierre(proceso)
                try:
                    proceso.wait(self.ESPERA_CIERRE)
                except subprocess.TimeoutExpired:
                    procesos.terminar_hijo(proceso)
                    try:
                        proceso.wait(5)
                    except subprocess.TimeoutExpired:
                        pass


# ---------------------------------------------------------------- detener (stop_recepcion.bat)

def _quitar_estado_viejo(base: str) -> bool:
    """Con el arbitraje tomado: si no hay instancia, el archivo de estado es de una que ya no existe."""
    if procesos.instancia_abierta(base) or not _archivo_estado().exists():
        return False
    _archivo_estado().unlink(missing_ok=True)
    return True


def detener(salida=print, espera: float = 30) -> int:
    """Pide el cierre al supervisor PROPIETARIO, que cierra a sus hijos. Si no responde, termina su grupo de procesos
    (solo los suyos). Nunca cierra procesos por PID ni por lo que diga el archivo de estado. Protocolo frente a un
    arranque simultáneo: ver el comienzo de este módulo. -> 0 si quedó todo cerrado."""
    base = nombre_instancia()
    try:
        with procesos.Arbitraje(base):
            registrar_pedido_cierre()                      # vale también para un arranque que recién empieza
            abierta = procesos.instancia_abierta(base)
            if abierta:
                procesos.pedir_cierre_instancia(base)
            else:
                viejo = _quitar_estado_viejo(base)
    except (OSError, TimeoutError) as exc:
        salida(f"ATENCIÓN: no se pudo pedir el cierre: {exc}")
        return 1
    if not abierta:
        if viejo:
            salida("La recepción digital no estaba abierta (se quitó un estado viejo; no se cerró ningún programa).")
        else:
            salida("La recepción digital no estaba abierta. Si se estaba iniciando en este momento, se detiene sola "
                   "antes de abrir el formulario.")
        return 0
    salida("Cerrando la recepción digital (servidor público y túnel)...")
    if not procesos.esperar_fin_instancia(base, espera):
        salida("No respondió a tiempo: se cierra a la fuerza su grupo de procesos (solo los de la recepción).")
        procesos.terminar_grupo_instancia(base)
        if not procesos.esperar_fin_instancia(base, 15):
            salida("ATENCIÓN: no se pudo cerrar. Cierre la ventana de la recepción digital.")
            return 1
    try:
        with procesos.Arbitraje(base, 10):
            _quitar_estado_viejo(base)                     # quedó de la instancia que se cerró a la fuerza
    except (OSError, TimeoutError):
        pass
    puerto, metricas = puertos()
    limite = time.monotonic() + 10
    while time.monotonic() < limite and (servidor_funcionando(puerto) or metricas_responden(metricas)):
        time.sleep(0.5)
    if servidor_funcionando(puerto) or metricas_responden(metricas):
        salida("ATENCIÓN: algo sigue respondiendo en el puerto del formulario o del túnel.")
        return 1
    salida("Listo: el formulario público y el túnel están cerrados.")
    return 0


def ip_valida(valor: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address((valor or "").strip()))
    except ValueError:
        return None
