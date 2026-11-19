"""Tailscale SIMULADO para las pruebas (no se conecta a nada ni toca el Tailscale real de la PC).

Imita la línea de comandos de Tailscale 1.104 en lo que usa SERMAR:
  status --json --peers=false     identidad de la PC (formato real, con datos FICTICIOS)
  funnel status --json            configuración de Serve/Funnel («Foreground»: una entrada por sesión de primer plano)
  funnel http://127.0.0.1:P       publicación en PRIMER PLANO: crea su sesión y la quita al cerrarse (Ctrl+Break /
                                  Ctrl+C), como tailscaled; si el proceso muere, la sesión desaparece sola.

Todo el estado vive en la carpeta SERMAR_PRUEBA_TS_DIR (la crea cada prueba):
  modo_status   normal | desconectado | sin_sesion | offline | sin_funnel | sin_puerto_443 | sin_https |
                sin_magicdns | json_invalido | json_duplicado | json_lista | host_invalido | otro_dominio | falla
  host          nombre de la PC (por defecto HOST)
  modo_estado   normal | falla | json_invalido | json_duplicado | json_null | null_con_sesion | null_al_cerrar
                (para «funnel status --json»; null_con_sesion: responde «null» solo con una sesión abierta;
                null_al_cerrar: responde «null» solo cuando ya se abrió una sesión y se cerró)
  modo_sesion   normal | destino_8000 | destino_otro | regla_extra | otra_sesion | otro_id | segundo_plano |
                http_extra (cambia lo que se INFORMA de la sesión: así se simula un cambio mientras está abierta)
  modo_funnel   normal | falla | no_registra | no_limpia                 (para «funnel <destino>»)
  previa.json   configuración de Serve/Funnel que ya existía (ajena a SERMAR)
  sesiones/     una sesión por archivo
  llamadas.jsonl  cada ejecución: argumentos y variables TS_* / TAILSCALE* recibidas
"""
import json
import os
import secrets
import signal
import sys
import threading
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from app.core import procesos  # noqa: E402

HOST = "sermar-prueba.tailzz0000.ts.net"          # ficticio
CARPETA = Path(os.environ.get("SERMAR_PRUEBA_TS_DIR") or ".")   # la exige main(); importar solo HOST no
ARGS = sys.argv[1:]


def leer(nombre: str, defecto: str = "normal") -> str:
    try:
        return (CARPETA / nombre).read_text(encoding="utf-8").strip() or defecto
    except OSError:
        return defecto


def host() -> str:
    return leer("host", HOST)


def anotar() -> None:
    with open(CARPETA / "llamadas.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": ARGS, "entorno": sorted(k for k in os.environ
                                                             if k.upper().startswith(("TS_", "TAILSCALE")))}) + "\n")


def status() -> int:
    modo = leer("modo_status")
    if modo == "falla":
        print("failed to connect to local tailscaled", file=sys.stderr)
        return 1
    if modo == "json_invalido":
        print('{"BackendState": "Running", "Self": {')
        return 0
    if modo == "json_lista":
        print("[]")
        return 0
    nombre = host()
    sufijo = nombre.split(".", 1)[1]
    capacidades = {"funnel": None, "https": None, "https://tailscale.com/cap/funnel-ports?ports=443,8443,10000": None}
    datos = {"Version": "1.104.7-prueba", "BackendState": "Running", "MagicDNSSuffix": sufijo,
             "CertDomains": [nombre],
             "CurrentTailnet": {"Name": "persona.ficticia@ejemplo.invalid", "MagicDNSSuffix": sufijo,
                                "MagicDNSEnabled": True},
             "Self": {"DNSName": nombre + ".", "HostName": "PC-PRUEBA", "Online": True, "OS": "windows",
                      "TailscaleIPs": ["100.64.0.99"], "CapMap": capacidades},
             "User": {"1": {"LoginName": "persona.ficticia@ejemplo.invalid", "DisplayName": "Persona Ficticia"}}}
    if modo == "desconectado":
        datos["BackendState"] = "Stopped"
    elif modo == "sin_sesion":
        datos["BackendState"] = "NeedsLogin"
    elif modo == "offline":
        datos["Self"]["Online"] = False
    elif modo == "sin_funnel":
        del capacidades["funnel"]
    elif modo == "sin_puerto_443":
        del capacidades["https://tailscale.com/cap/funnel-ports?ports=443,8443,10000"]
        capacidades["https://tailscale.com/cap/funnel-ports?ports=8443"] = None
    elif modo == "sin_https":
        datos["CertDomains"] = None
    elif modo == "sin_magicdns":
        datos["CurrentTailnet"]["MagicDNSEnabled"] = False
    elif modo == "host_invalido":
        datos["Self"]["DNSName"] = "panel.ejemplo.invalid."
    elif modo == "otro_dominio":
        datos["Self"]["DNSName"] = "sermar-prueba.tailotra.ts.net."
    texto = json.dumps(datos)
    if modo == "json_duplicado":                       # dos «DNSName»: ¿cuál vale? -> no se acepta
        texto = texto.replace('"DNSName"', '"DNSName": "panel.ejemplo.invalid.", "DNSName"', 1)
    print(texto)
    return 0


def sesiones() -> dict:
    """Sesiones de primer plano vivas (como tailscaled: la de un proceso que ya no existe, no figura)."""
    salida = {}
    carpeta = CARPETA / "sesiones"
    for archivo in sorted(carpeta.glob("*.json")) if carpeta.is_dir() else []:
        try:
            s = json.loads(archivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        vivo = procesos.identidad(s["pid"])
        if s.get("persistente") or (vivo and vivo["creado"] == s["creado"]):
            salida[archivo.stem] = s
    return salida


def config_sesion(destino: str) -> dict:
    sitio = f"{host()}:443"
    return {"TCP": {"443": {"HTTPS": True}}, "Web": {sitio: {"Handlers": {"/": {"Proxy": destino}}}},
            "AllowFunnel": {sitio: True}}


def funnel_status() -> int:
    modo = leer("modo_estado")
    if modo == "falla":
        print("failed to connect to local tailscaled", file=sys.stderr)
        return 1
    if modo == "json_invalido":
        print('{"Foreground": {')
        return 0
    abierta_antes = (CARPETA / "sesiones").is_dir()          # la crea el primer «funnel <destino>»
    nulo = (modo == "json_null" or (modo == "null_con_sesion" and sesiones())
            or (modo == "null_al_cerrar" and abierta_antes and not sesiones()))
    if nulo:
        print("null")
        return 0
    try:
        datos = json.loads((CARPETA / "previa.json").read_text(encoding="utf-8"))
    except OSError:
        datos = {}
    vivas = sesiones()
    if vivas:
        primer_plano = datos.setdefault("Foreground", {})
        cambio = leer("modo_sesion")
        for clave, s in vivas.items():
            config = config_sesion(s["destino"])
            sitio = f"{host()}:443"
            if cambio == "destino_8000":
                config["Web"][sitio]["Handlers"]["/"]["Proxy"] = "http://127.0.0.1:8000"
            elif cambio == "destino_otro":
                config["Web"][sitio]["Handlers"]["/"]["Proxy"] = "http://192.168.0.10:8001"
            elif cambio == "regla_extra":
                config["Web"][sitio]["Handlers"]["/panel"] = {"Proxy": "http://127.0.0.1:8000"}
            elif cambio == "http_extra":
                config["TCP"]["80"] = {"HTTP": True}
            elif cambio == "otro_id":
                clave = "ffffffffffffffff"
            primer_plano[clave] = config
            if cambio == "otra_sesion":
                primer_plano["eeeeeeeeeeeeeeee"] = config_sesion("http://127.0.0.1:8000")
            if cambio == "segundo_plano":
                datos["TCP"] = {"8443": {"HTTPS": True}}
    if not datos:
        print('{"Foreground": {}, "Foreground": {}}' if modo == "json_duplicado" else "{}")   # sin configuración
        return 0
    texto = json.dumps(datos, indent=2)
    if modo == "json_duplicado":
        texto = texto.replace('"Foreground"', '"Foreground": {}, "Foreground"', 1)
    print(texto)
    return 0


def funnel(destino: str) -> int:
    modo = leer("modo_funnel")
    if modo == "falla":
        print("error: Funnel not available", file=sys.stderr)
        return 1
    fin = threading.Event()
    for nombre in ("SIGINT", "SIGBREAK", "SIGTERM"):
        if hasattr(signal, nombre):
            signal.signal(getattr(signal, nombre), lambda *_: fin.set())
    archivo = None
    if modo != "no_registra":
        (CARPETA / "sesiones").mkdir(exist_ok=True)
        archivo = CARPETA / "sesiones" / f"{secrets.token_hex(8)}.json"
        yo = procesos.identidad(os.getpid())
        archivo.write_text(json.dumps({"pid": os.getpid(), "creado": yo["creado"], "destino": destino,
                                       "persistente": modo == "no_limpia"}), encoding="utf-8")
        print(f"Available on the internet:\n\nhttps://{host()}/\n|-- proxy {destino}\n\nPress Ctrl+C to exit.",
              flush=True)
    while not fin.wait(0.2):
        pass
    if archivo is not None and modo != "no_limpia":
        archivo.unlink(missing_ok=True)
    return 0


def main() -> int:
    if not os.environ.get("SERMAR_PRUEBA_TS_DIR"):
        print("tailscale simulado: falta SERMAR_PRUEBA_TS_DIR", file=sys.stderr)
        return 2
    anotar()
    if ARGS[:1] == ["status"] and "--json" in ARGS:
        return status()
    if ARGS == ["funnel", "status", "--json"]:
        return funnel_status()
    if len(ARGS) == 2 and ARGS[0] == "funnel" and not ARGS[1].startswith("-"):
        return funnel(ARGS[1])
    print(f"tailscale simulado: argumentos no esperados {ARGS}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
