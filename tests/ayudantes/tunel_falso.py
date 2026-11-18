"""Túnel SIMULADO para las pruebas del supervisor (no se conecta a Internet).

Acepta los argumentos que el supervisor le pasa a cloudflared («tunnel --config X --metrics 127.0.0.1:P ... run»),
lee la configuración GENERADA por SERMAR y responde como cloudflared en el puerto de métricas:
  /ready  -> 200
  /config -> la configuración efectiva, con el mismo formato que cloudflared ({"version": -1, "config": {"ingress",
             "warp-routing", "originRequest"}}, cada regla y el global con TODAS las opciones de fábrica)
Termina ordenadamente con Ctrl+Break / Ctrl+C.

Para las pruebas de seguridad, el archivo indicado en SERMAR_PRUEBA_TUNEL_MODO elige qué responde /config:
  normal | remota (configuración del panel de Cloudflare) | puerto8000 | regla_extra | warp | sin_config |
  ready_invalido (200 sin JSON) | sin_conexiones (503, 0 conexiones) | bastion | origen_global (opción global
  cambiada) | tunel_distinto | credenciales_distintas | clave_global (clave global desconocida) |
  config_incompleta ({"version": -1}) | config_invalida (no es JSON)
y en SERMAR_PRUEBA_TUNEL_REGISTRO anota con qué argumentos lo lanzaron.
"""
import json
import os
import re
import signal
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARGS = sys.argv[1:]
CONECTOR = "22222222-2222-4222-a222-222222222222"     # ficticio
ORIGEN = {"connectTimeout": 30, "tlsTimeout": 10, "tcpKeepAlive": 30, "noHappyEyeballs": False,
          "keepAliveTimeout": 90, "keepAliveConnections": 100, "httpHostHeader": "", "originServerName": "",
          "matchSNItoHost": False, "caPool": "", "noTLSVerify": False, "disableChunkedEncoding": False,
          "bastionMode": False, "proxyAddress": "127.0.0.1", "proxyPort": 0, "proxyType": "", "ipRules": None,
          "http2Origin": False, "access": {"required": False, "teamName": "", "audTag": None}}


def _origen() -> dict:
    return json.loads(json.dumps(ORIGEN))


def _config_generada() -> list[dict]:
    texto = open(ARGS[ARGS.index("--config") + 1], encoding="utf-8").read()
    reglas, actual = [], None
    for linea in texto.splitlines():
        m = re.match(r"^\s*(-\s*)?(hostname|service):\s*(\".*\")\s*$", linea)
        if not m:
            continue
        if m.group(1) or actual is None:
            actual = {"hostname": "", "path": None, "service": None, "originRequest": _origen()}
            reglas.append(actual)
        actual[m.group(2)] = json.loads(m.group(3))
    return reglas


def _modo() -> str:
    archivo = os.environ.get("SERMAR_PRUEBA_TUNEL_MODO")
    try:
        return open(archivo, encoding="utf-8").read().strip() if archivo else "normal"
    except OSError:
        return "normal"


class Metricas(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        modo = _modo()
        if self.path == "/ready":
            if modo == "ready_invalido":
                return self._responder(200, "OK", crudo=True)
            if modo == "sin_conexiones":
                return self._responder(503, {"status": 503, "readyConnections": 0, "connectorId": CONECTOR})
            return self._responder(200, {"status": 200, "readyConnections": 4, "connectorId": CONECTOR})
        if self.path != "/config" or modo == "sin_config":
            return self._responder(404, {})
        if modo == "config_incompleta":
            return self._responder(200, {"version": -1})
        if modo == "config_invalida":
            return self._responder(200, '{"version": -1, "config": {', crudo=True)
        reglas = _config_generada()
        version = -1
        config = {"ingress": reglas, "warp-routing": {}, "originRequest": _origen()}
        if modo == "remota":
            version = 3
        elif modo == "puerto8000":
            reglas[0]["service"] = "http://127.0.0.1:8000"
        elif modo == "regla_extra":
            reglas.insert(1, {"hostname": "panel.ejemplo.invalid", "path": None, "service": "http://127.0.0.1:8000",
                              "originRequest": _origen()})
        elif modo == "warp":
            config["warp-routing"]["enabled"] = True
        elif modo == "bastion":
            reglas[0]["originRequest"]["bastionMode"] = True
        elif modo == "origen_global":
            config["originRequest"]["httpHostHeader"] = "panel.ejemplo.invalid"
        elif modo == "tunel_distinto":
            config["tunnel"] = "33333333-3333-4333-a333-333333333333"
        elif modo == "credenciales_distintas":
            config["credentials-file"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "otra.json")
        elif modo == "clave_global":
            config["socks5"] = {"enabled": True}
        self._responder(200, {"version": version, "config": config})

    def _responder(self, codigo, datos, crudo=False):
        cuerpo = datos.encode() if crudo else json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *_):
        pass


def main() -> None:
    registro = os.environ.get("SERMAR_PRUEBA_TUNEL_REGISTRO")
    if registro:
        with open(registro, "w", encoding="utf-8") as f:
            json.dump({"args": ARGS, "entorno_tunnel": sorted(k for k in os.environ if k.upper().startswith("TUNNEL"))}, f)
    host, puerto = ARGS[ARGS.index("--metrics") + 1].rsplit(":", 1)
    servidor = ThreadingHTTPServer((host, int(puerto)), Metricas)
    fin = threading.Event()
    for nombre in ("SIGINT", "SIGBREAK", "SIGTERM"):
        if hasattr(signal, nombre):
            signal.signal(getattr(signal, nombre), lambda *_: fin.set())
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    while not fin.wait(0.2):
        pass
    servidor.shutdown()


if __name__ == "__main__":
    main()
