"""Tailscale Funnel para la recepción digital: programa, identidad de la PC y verificación de la publicación.

Solo consulta y valida; NO decide cuándo abrir o cerrar (eso es del supervisor, servicio_recepcion). Lo único que se
ejecuta para publicar es «tailscale funnel http://127.0.0.1:<puerto>» EN PRIMER PLANO, como hijo del supervisor:

  - En primer plano la publicación vive mientras vive ese proceso. Si termina (cierre normal, error, caída del
    supervisor: el grupo de procesos de Windows lo cierra), Tailscale quita la publicación; al reiniciar Windows o
    Tailscale no se recupera (tailscaled descarta las sesiones de primer plano sin proceso). Nunca se usa «--bg»
    (configuración guardada que sobrevive a una caída) ni «funnel reset» (borraría también configuraciones ajenas).
  - Antes de abrir: si hay CUALQUIER configuración de Serve o Funnel en la PC, no se abre nada ni se toca nada.
  - Después de abrir y mientras está abierto: «funnel status --json» tiene que mostrar exactamente UNA sesión de
    primer plano, siempre la misma, con exactamente la configuración esperada (lista cerrada de claves: el nombre
    de la PC en el puerto 443 -> http://127.0.0.1:<puerto>, nada más). Cualquier otra cosa cierra todo.

Programa: solo el tailscale.exe del instalador oficial (Archivos de programa\\Tailscale), con firma Authenticode
válida de «Tailscale Inc.». No hay ningún ajuste para cambiarlo.

Identidad: el nombre público sale de «tailscale status --json» (Self.DNSName), solo si coincide con el dominio
MagicDNS de la red (*.ts.net), figura entre los certificados HTTPS y Funnel está permitido en el puerto 443. De esa
respuesta no se guarda ni se muestra nada más (trae el correo de la cuenta y datos de los otros equipos).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

from app.core import procesos
from app.core.config import PUERTO_SERMAR

FIRMANTE = "Tailscale Inc."
PUERTO_PUBLICO = 443
SUFIJO_TAILSCALE = ".ts.net"
CAP_FUNNEL = "funnel"
CAP_PUERTOS = "https://tailscale.com/cap/funnel-ports?ports="
ESPERA_COMANDO = 20                 # segundos máximos de una consulta a tailscale
MAXIMO_SALIDA = 4 * 1024 * 1024     # una respuesta más grande no se procesa
CONSULTAS = {("status", "--json", "--peers=false"), ("funnel", "status", "--json")}   # las ÚNICAS (solo lectura)

_ETIQUETA = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMINIO = re.compile(rf"^(?=.{{4,253}}$)(?:{_ETIQUETA}\.)+ts\.net$")
_NOMBRE = re.compile(rf"^(?=.{{1,253}}$)({_ETIQUETA})\.((?:{_ETIQUETA}\.)+ts\.net)$")


class ErrorTailscale(Exception):
    """Algo impide usar Tailscale. El mensaje es para el usuario (sin datos de la cuenta)."""


# ---------------------------------------------------------------- programa (no configurable)

def ubicaciones_confiables() -> list[Path]:
    """Donde lo deja el instalador oficial: carpetas que solo modifica un administrador."""
    vistas, salida = set(), []
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if base:
            ruta = Path(base) / "Tailscale" / "tailscale.exe"
            clave = os.path.normcase(str(ruta))
            if clave not in vistas:
                vistas.add(clave)
                salida.append(ruta)
    return salida


def instalado() -> bool:
    """Solo para mostrar en pantalla (no verifica la firma)."""
    return any(p.is_file() for p in ubicaciones_confiables())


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
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        datos = json.loads(r.stdout.decode("utf-8", "replace").strip() or "null")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if not isinstance(datos, dict):
        return None
    m = re.search(r'(?:^|,\s*)O=(?:"([^"]*)"|([^,]*))', datos.get("sujeto") or "")
    resultado = {"estado": datos.get("estado"), "firmante": (m.group(1) or m.group(2)).strip() if m else None}
    _CACHE_FIRMAS[clave] = resultado
    return resultado


def verificar_programa(ruta: Path) -> list[str]:
    """Problemas que impiden ejecutar ese archivo como Tailscale (vacío = es el oficial instalado)."""
    if not procesos.ES_WINDOWS:
        return ["La recepción digital solo funciona en Windows."]
    confiables = {os.path.normcase(str(p)) for p in ubicaciones_confiables()}
    if os.path.normcase(os.path.abspath(str(ruta))) not in confiables:
        return [f"{ruta} no es la ubicación del instalador oficial de Tailscale (Archivos de programa)."]
    if not ruta.is_file() or ruta.is_symlink():
        return [f"No está instalado Tailscale en {ruta.parent}."]
    firma = firma_authenticode(ruta)
    if firma is None:
        return ["No se pudo verificar la firma digital de tailscale.exe."]
    if firma["estado"] != "Valid":
        return [f"La firma digital de tailscale.exe no es válida ({firma['estado']})."]
    if firma["firmante"] != FIRMANTE:
        return [f"tailscale.exe está firmado por «{firma['firmante']}», no por {FIRMANTE}."]
    return []


def resolver() -> tuple[list[str] | None, list[str]]:
    """-> (comando para ejecutar tailscale, problemas). El comando es [ruta de tailscale.exe]."""
    candidatos = [p for p in ubicaciones_confiables() if p.is_file()]
    if not candidatos:
        return None, ["Tailscale no está instalado en esta PC (Archivos de programa\\Tailscale). Ver README, "
                      "«Publicación con Tailscale Funnel»."]
    problemas = []
    for ruta in candidatos:
        p = verificar_programa(ruta)
        if not p:
            return [str(ruta)], []
        problemas += p
    return None, problemas


def entorno() -> dict:
    """Sin variables TS_* / TAILSCALE*: no pueden cambiar a qué servicio de Tailscale se conecta el programa."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("TS_", "TAILSCALE"))}


# ---------------------------------------------------------------- consultas (solo lectura)

def _sin_duplicados(pares):
    datos = {}
    for clave, valor in pares:
        if clave in datos:
            raise ValueError(f"clave repetida: {clave}")
        datos[clave] = valor
    return datos


def leer_json(texto: str | bytes):
    """JSON estricto: sin claves repetidas ni valores no estándar (NaN, Infinity). ValueError si no se puede leer
    sin ambigüedad."""
    if isinstance(texto, bytes):
        texto = texto.decode("utf-8")
    def constante(valor):
        raise ValueError(f"valor no permitido: {valor}")
    return json.loads(texto, object_pairs_hook=_sin_duplicados, parse_constant=constante)


def consultar(comando: list[str], *argumentos: str):
    """Ejecuta una consulta de SOLO LECTURA de tailscale y devuelve su JSON. ErrorTailscale si no responde bien."""
    if tuple(argumentos) not in CONSULTAS:
        raise ErrorTailscale("consulta de Tailscale no permitida")
    try:
        r = subprocess.run([*comando, *argumentos], capture_output=True, timeout=ESPERA_COMANDO, env=entorno(),
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ErrorTailscale("Tailscale no respondió a tiempo.") from None
    except OSError:
        raise ErrorTailscale("No se pudo ejecutar Tailscale.") from None
    if r.returncode != 0:
        raise ErrorTailscale("Tailscale no pudo informar su estado (¿está abierto el servicio de Tailscale?).")
    if len(r.stdout) > MAXIMO_SALIDA:
        raise ErrorTailscale("Tailscale dio una respuesta demasiado grande.")
    try:
        return leer_json(r.stdout)
    except (ValueError, UnicodeDecodeError):
        raise ErrorTailscale("Tailscale dio una respuesta que no se puede verificar.") from None


# ---------------------------------------------------------------- identidad de la PC

def hostname_valido(valor) -> str | None:
    """Nombre de una PC en Tailscale (NOMBRE.RED.ts.net), en minúsculas, o None si no lo es."""
    if not isinstance(valor, str):
        return None
    host = valor.strip()
    host = (host[:-1] if host.endswith(".") else host).lower()
    return host if _NOMBRE.match(host) else None


def url_formulario(hostname: str) -> str:
    """La dirección del QR, armada desde un nombre ya validado."""
    host = hostname_valido(hostname)
    if host is None:
        raise ValueError("nombre de Tailscale inválido")
    return f"https://{host}/recepcion"


def _puertos_funnel(capacidades: dict) -> set[int]:
    puertos = set()
    for clave in capacidades:
        if isinstance(clave, str) and clave.startswith(CAP_PUERTOS):
            for parte in clave[len(CAP_PUERTOS):].split(","):
                if parte.strip().isdigit():
                    puertos.add(int(parte))
    return puertos


def identidad(datos) -> str:
    """Valida «tailscale status --json» y devuelve el nombre público de esta PC. ErrorTailscale con un mensaje simple
    si Tailscale no está listo para publicar. No devuelve ni muestra ningún otro dato."""
    if not isinstance(datos, dict):
        raise ErrorTailscale("Tailscale dio una respuesta que no se puede verificar.")
    estado = datos.get("BackendState")
    if estado == "NeedsLogin":
        raise ErrorTailscale("Tailscale no tiene una sesión iniciada en esta PC. Ábralo e inicie sesión.")
    if estado in ("Stopped", "NoState", "Starting", "NeedsMachineAuth"):
        raise ErrorTailscale("Tailscale está desconectado en esta PC. Ábralo y conéctelo («Connect»).")
    if estado != "Running":
        raise ErrorTailscale("Tailscale no está conectado en esta PC.")
    yo, red = datos.get("Self"), datos.get("CurrentTailnet")
    if not isinstance(yo, dict) or not isinstance(red, dict):
        raise ErrorTailscale("Tailscale dio una respuesta que no se puede verificar.")
    if yo.get("Online") is not True:
        raise ErrorTailscale("Esta PC figura sin conexión en Tailscale. Revise la conexión a Internet.")
    if red.get("MagicDNSEnabled") is not True:
        raise ErrorTailscale("MagicDNS no está habilitado en la red de Tailscale (consola de Tailscale, DNS).")
    sufijo = red.get("MagicDNSSuffix")
    if not isinstance(sufijo, str) or not _DOMINIO.match(sufijo) or datos.get("MagicDNSSuffix") != sufijo:
        raise ErrorTailscale("El dominio de la red de Tailscale no es válido o no se puede verificar.")
    host = hostname_valido(yo.get("DNSName"))
    m = _NOMBRE.match(host or "")
    if host is None or m is None or m.group(2) != sufijo:
        raise ErrorTailscale("El nombre de esta PC en Tailscale no es válido o no corresponde a su red.")
    certificados = datos.get("CertDomains")
    if not isinstance(certificados, list) or host not in [c.lower() for c in certificados if isinstance(c, str)]:
        raise ErrorTailscale("Los certificados HTTPS no están habilitados en la red de Tailscale (consola de "
                             "Tailscale, DNS → HTTPS Certificates).")
    capacidades = yo.get("CapMap")
    if not isinstance(capacidades, dict) or CAP_FUNNEL not in capacidades:
        raise ErrorTailscale("Funnel no está permitido para esta PC (consola de Tailscale, Access controls).")
    if PUERTO_PUBLICO not in _puertos_funnel(capacidades):
        raise ErrorTailscale(f"Funnel no está permitido en el puerto {PUERTO_PUBLICO} para esta PC.")
    return host


def detectar(comando: list[str]) -> str:
    """Nombre público verificado de esta PC (consulta de solo lectura)."""
    return identidad(consultar(comando, "status", "--json", "--peers=false"))


# ---------------------------------------------------------------- configuración de Serve / Funnel

def destino(puerto: int) -> str:
    """Lo ÚNICO que se publica: el formulario en esta PC. Nunca el puerto de SERMAR."""
    if isinstance(puerto, bool) or not isinstance(puerto, int) or not 1024 <= puerto <= 65535 \
            or puerto == PUERTO_SERMAR:
        raise ValueError("puerto no permitido para publicar")
    return f"http://127.0.0.1:{puerto}"


def comando_funnel(comando: list[str], puerto: int) -> list[str]:
    """Funnel en PRIMER PLANO (sin --bg): la publicación dura lo que dura este proceso."""
    return [*comando, "funnel", destino(puerto)]


def _vacio(valor) -> bool:
    return valor is None or valor == {} or valor == [] or valor == "" or valor is False


def sin_configuracion(datos) -> bool:
    """¿«funnel status --json» dice que NO hay ninguna configuración de Serve ni Funnel (de nadie)?
    Solo un objeto JSON sin nada configurado cuenta como «sin configuración». Una respuesta «null» (o cualquier otra
    cosa que no sea un objeto) NO se puede verificar: devuelve False y quien llama la trata como error
    (ver respuesta_verificable)."""
    return isinstance(datos, dict) and all(_vacio(v) for v in datos.values())


def respuesta_verificable(datos) -> bool:
    """«funnel status --json» tiene que ser un objeto JSON; «null», listas o textos no se pueden verificar."""
    return isinstance(datos, dict)


def configuracion_esperada(hostname: str, puerto: int) -> dict:
    """La sesión de primer plano que crea «tailscale funnel http://127.0.0.1:<puerto>» (formato de Tailscale)."""
    sitio = f"{hostname}:{PUERTO_PUBLICO}"
    return {"TCP": {str(PUERTO_PUBLICO): {"HTTPS": True}},
            "Web": {sitio: {"Handlers": {"/": {"Proxy": destino(puerto)}}}},
            "AllowFunnel": {sitio: True}}


def _proxies(valor) -> list[str]:
    """Todos los destinos «Proxy» que aparezcan en cualquier parte (para explicar el problema)."""
    if isinstance(valor, dict):
        salida = [valor["Proxy"]] if isinstance(valor.get("Proxy"), str) else []
        for v in valor.values():
            salida += _proxies(v)
        return salida
    if isinstance(valor, list):
        return [p for v in valor for p in _proxies(v)]
    return []


def _explicar(datos) -> str:
    destinos = _proxies(datos)
    if any(re.search(rf":{PUERTO_SERMAR}\b", d) for d in destinos):
        return f"intenta publicar el puerto {PUERTO_SERMAR} (SERMAR)"
    if destinos:
        return "publica otro destino o tiene otras reglas"
    return "tiene una configuración distinta de la de SERMAR"


def _identicos(a, b) -> bool:
    """Igualdad estricta (true no vale 1, ni "443" vale 443)."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def sesion_sermar(datos, hostname: str, puerto: int, sesion: str | None = None) -> tuple[str | None, str]:
    """Verifica «funnel status --json» con la publicación de SERMAR abierta -> (id de la sesión, problema).
    Válido SOLO si hay exactamente una sesión de primer plano (la misma «sesion», si se indica), con exactamente la
    configuración esperada, y nada más (ni configuración de segundo plano ni otras sesiones)."""
    if not respuesta_verificable(datos):
        return None, "Tailscale dio una respuesta que no se puede verificar"
    otras = sorted(k for k, v in datos.items() if k != "Foreground" and not _vacio(v))
    if otras:
        return None, "hay otra configuración de Tailscale Serve/Funnel en esta PC (" + _explicar(datos) + ")"
    sesiones = datos.get("Foreground")
    if not isinstance(sesiones, dict) or not sesiones:
        return None, "Tailscale no informa la publicación de SERMAR"
    if len(sesiones) != 1:
        return None, "hay más de una publicación de Tailscale abierta en esta PC"
    (clave, config), = sesiones.items()
    if not isinstance(clave, str) or not re.fullmatch(r"[0-9a-fA-F]{8,64}", clave):
        return None, "Tailscale informa una publicación que no se puede verificar"
    if sesion is not None and clave != sesion:
        return None, "la publicación de Tailscale cambió (ya no es la que abrió SERMAR)"
    try:
        esperada = configuracion_esperada(hostname, puerto)
    except ValueError:
        return None, "no se puede verificar la publicación"
    if not _identicos(config, esperada):
        return None, "la publicación de Tailscale " + _explicar(config)
    return clave, ""


SESION_PRESENTE, SESION_CERRADA, NO_VERIFICABLE = "presente", "cerrada", "no_verificable"


def estado_sesion(datos, sesion: str) -> str:
    """Para confirmar el cierre: ¿qué dice «funnel status --json» de la sesión de primer plano de SERMAR?
      - «presente»: la sesión exacta figura;
      - «cerrada»: la respuesta es verificable (un objeto, sin «Foreground» o con «Foreground» objeto) y la sesión
        ya no figura;
      - «no_verificable»: «null», una lista, un texto, o un «Foreground» que no es un objeto (incluido null).
    Solo «cerrada» confirma el cierre; «no_verificable» no dice ni que se cerró ni que sigue publicada."""
    if not respuesta_verificable(datos):
        return NO_VERIFICABLE
    if "Foreground" not in datos:
        return SESION_CERRADA
    sesiones = datos["Foreground"]
    if not isinstance(sesiones, dict):
        return NO_VERIFICABLE
    return SESION_PRESENTE if sesion in sesiones else SESION_CERRADA
