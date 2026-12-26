"""app.js en un navegador de verdad (Edge sin ventana): confirmaciones y aviso de cambios sin guardar.
Página mínima servida en un puerto libre de esta PC, con la misma CSP de SERMAR. No usa datos ni la aplicación."""
import http.server
import json
import os
import re
import subprocess
import threading
from html import unescape
from pathlib import Path

import pytest

from app.main import CSP
from app.services import pagos
from tests.conftest import hacer_login
from tests.test_cobranzas import crear

JS = Path(__file__).resolve().parents[1] / "app/static/js/app.js"
EDGE = next((p for v in ("ProgramFiles(x86)", "ProgramFiles")
             if (p := Path(os.environ.get(v, "C:/")) / "Microsoft/Edge/Application/msedge.exe").is_file()), None)
pytestmark = pytest.mark.skipif(EDGE is None, reason="Hace falta Microsoft Edge")

PAGINA = """<!doctype html><meta charset="utf-8"><body>
<form id="trabajo" data-cuidar><textarea>guardado</textarea><select><option>A<option selected>B</select><button>Guardar</button></form>
<form id="simple"><button>Seguir</button></form>
<form id="en_form" data-confirmar="¿Pregunta del formulario?"><button>Terminar</button></form>
<form id="en_boton"><button data-confirmar="¿Pregunta del botón?">Anular</button></form>
<a id="enlace" href="/otra"><b>Certificado</b></a> <a id="nueva" href="/otra" target="_blank">Imprimir</a>
<script src="/app.js"></script><script src="/prueba.js"></script>"""

PRUEBA = """
var r = {}, respuesta, dijo;
window.confirm = function (m) { dijo = m; return respuesta; };
function apretar(nombre, selector, acepta) {
  respuesta = acepta; dijo = null;
  var sigue = null, ver = function (e) { sigue = !e.defaultPrevented; e.preventDefault(); };
  var tipo = selector.indexOf("button") < 0 ? "click" : "submit";
  window.addEventListener(tipo, ver);
  document.querySelector(selector).click();
  window.removeEventListener(tipo, ver);
  r[nombre] = [dijo, sigue];
}
var texto = document.querySelector("textarea"), lista = document.querySelector("select");
apretar("simple", "#simple button", false);
apretar("enlace", "#enlace b", false);
apretar("formulario_no", "#en_form button", false);
apretar("formulario_si", "#en_form button", true);
apretar("boton_no", "#en_boton button", false);
apretar("boton_si", "#en_boton button", true);
texto.value = "sin guardar";
apretar("guardar_con_cambios", "#trabajo button", false);
apretar("simple_con_cambios", "#simple button", false);
apretar("boton_con_cambios", "#en_boton button", true);
apretar("enlace_con_cambios", "#enlace b", false);
apretar("enlace_con_cambios_si", "#enlace b", true);
apretar("nueva_con_cambios", "#nueva", false);
texto.value = "guardado"; lista.selectedIndex = 0;
apretar("lista_con_cambios", "#enlace b", false);
var p = document.createElement("pre"); p.id = "RES"; p.textContent = JSON.stringify(r); document.body.appendChild(p);
"""


def abrir(paginas: dict, carpeta: Path, *opciones) -> dict:
    """Abre «/» en Edge y devuelve lo que la página dejó (JSON) en el elemento RES."""
    class Servidor(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            tipo, cuerpo = paginas.get(self.path, ("text/plain", b""))
            self.send_response(200)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servidor) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            salida = subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run",
                                     "--inprivate",          # sin iniciar sesión con la cuenta de Windows
                                     f"--user-data-dir={carpeta}", "--dump-dom", *opciones,
                                     f"http://127.0.0.1:{srv.server_port}/"], capture_output=True, timeout=120)
        finally:
            srv.shutdown()
    html = salida.stdout.decode("utf-8", "replace")
    res = re.search(r'<pre id="RES">(.*?)</pre>', html, re.S)
    assert res, html[-500:] + salida.stderr.decode("utf-8", "replace")[-500:]
    return json.loads(unescape(res[1]))


def test_confirmaciones_y_cambios_sin_guardar(tmp_path):
    paginas = {"/": ("text/html", PAGINA.encode()), "/app.js": ("text/javascript", JS.read_bytes()),
               "/prueba.js": ("text/javascript", PRUEBA.encode())}

    r = abrir(paginas, tmp_path / "edge")
    assert r["simple"] == r["enlace"] == r["guardar_con_cambios"] == [None, True]       # sin motivo no pregunta
    assert r["formulario_no"] == ["¿Pregunta del formulario?", False]
    assert r["formulario_si"] == ["¿Pregunta del formulario?", True]
    assert r["boton_no"] == ["¿Pregunta del botón?", False] and r["boton_si"] == ["¿Pregunta del botón?", True]
    for clave, sigue in {"simple_con_cambios": False, "boton_con_cambios": True, "enlace_con_cambios": False,
                         "enlace_con_cambios_si": True, "lista_con_cambios": False}.items():
        assert "no guardó" in r[clave][0] and "se pierden" in r[clave][0] and r[clave][1] is sigue, clave
    assert "¿Pregunta del botón?" in r["boton_con_cambios"][0]                          # las dos cosas en un solo aviso
    assert "no van a aparecer ahí" in r["nueva_con_cambios"][0] and r["nueva_con_cambios"][1] is False


MEDIR = """
var c = document.querySelector(".tabla-caja"), p = document.createElement("pre");
p.id = "RES"; p.textContent = JSON.stringify({ventana: innerWidth, tabla: c.scrollWidth, lugar: c.clientWidth,
  estilos: getComputedStyle(document.querySelector("td.corrido")).whiteSpace});
document.body.appendChild(p);
"""


def test_cobranzas_entra_completa_en_una_pantalla_angosta(client, admin, db, tmp_path):
    for nombre, hace in (("Maximiliano", 64), ("Ana", None)):
        o = crear(db, admin, nombre, precio="1.250.000", hace=hace, trabajo="Se cambió la fuente de alimentación " * 4)
        pagos.registrar(db, orden_id=o.id, monto="1.000.000", forma_pago="efectivo", actor=admin)
    db.commit()
    hacer_login(client)
    html = client.get("/cobranzas").text.replace("</body>", '<script src="/medir.js"></script></body>')
    css = re.search(r'href="(/static/css/app\.css[^"]*)"', html)[1]
    r = abrir({"/": ("text/html", html.encode()), css: ("text/css", client.get(css).content),
               "/medir.js": ("text/javascript", MEDIR.encode())}, tmp_path / "edge", "--window-size=1024,700")
    assert r["estilos"] == "nowrap" and r["ventana"] <= 1024 and r["tabla"] <= r["lugar"], r
