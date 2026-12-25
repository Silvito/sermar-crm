"""Tailscale Funnel como publicación de la recepción digital.

Todo con Tailscale SIMULADO (tests/ayudantes/tailscale_falso.py): ninguna prueba ejecuta, consulta ni modifica el
Tailscale real de la PC (conftest.sin_tailscale_real lo impide en este proceso; los supervisores de prueba reciben el
simulado desde código). Datos ficticios: nombre sermar-prueba.tailzz0000.ts.net, correo persona.ficticia@ejemplo.invalid.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.core import procesos
from app.core.config import cargar_settings, guardar_settings
from app.core.errores import ErrorValidacion
from app.models import RegistroActividad
from app.services import servicio_recepcion as svc, tailscale
from tests.ayudantes.tailscale_falso import HOST
from tests.conftest import hacer_login, token_csrf
from tests.test_servicio_recepcion import (COMANDO_FALSO, Http, cerrar, correr, entorno, esperar,  # noqa: F401
                                           funnel_lanzado, lanzar, listo, llamadas, modo, pids_registrados,
                                           publicacion_abierta, responde, solo_windows, todo_cerrado)

CORREO = "persona.ficticia@ejemplo.invalid"           # lo trae el status simulado: nunca se tiene que ver
URL = f"https://{HOST}/recepcion"
CIERRE_LIMPIO = "Recepción digital cerrada: servidor público y túnel detenidos."


def status_real_simulado(**cambios) -> dict:
    """Un «tailscale status --json» completo, con el formato real (datos ficticios)."""
    sufijo = HOST.split(".", 1)[1]
    datos = {"BackendState": "Running", "MagicDNSSuffix": sufijo, "CertDomains": [HOST],
             "CurrentTailnet": {"Name": CORREO, "MagicDNSSuffix": sufijo, "MagicDNSEnabled": True},
             "Self": {"DNSName": HOST + ".", "Online": True,
                      "CapMap": {"funnel": None, "https": None,
                                 "https://tailscale.com/cap/funnel-ports?ports=443,8443,10000": None}}}
    for clave, valor in cambios.items():
        valor(datos)
    return datos


def comprobar(e, sin_tunel=False) -> list[str]:
    """Las comprobaciones previas del supervisor, en este proceso (con el Tailscale simulado)."""
    return svc.Supervisor(sin_tunel=sin_tunel, salida=lambda t: None)._comprobar()[0]


def no_toco_tailscale_ajeno(e) -> bool:
    """SERMAR nunca usa reset, --bg, serve ni nada que no sea consultar o abrir SU Funnel en primer plano."""
    for c in llamadas(e):
        a = c["args"]
        if a in (["funnel", "status", "--json"], ["status", "--json", "--peers=false"]):
            continue
        if len(a) == 2 and a[0] == "funnel" and a[1].startswith("http://127.0.0.1:"):
            continue
        return False
    return True


# ================================================================== identidad (7, 8, 9)

def test_7_nombre_valido_de_la_pc():
    assert tailscale.identidad(status_real_simulado()) == HOST
    assert tailscale.url_formulario(HOST) == URL
    assert tailscale.hostname_valido("SERMAR-PRUEBA.tailzz0000.ts.net.") == HOST       # como lo informa Tailscale


@pytest.mark.parametrize("valor", [
    "panel.ejemplo.invalid", "x.ts.net", "ts.net", "-x.tailzz0000.ts.net", "x-.tailzz0000.ts.net",
    "a b.tailzz0000.ts.net", "x.tailzz0000.ts.net/otra", "https://x.tailzz0000.ts.net", "x..tailzz0000.ts.net",
    "x.tailzz0000.ts.net:443", "127.0.0.1", "localhost", "x.tailzz0000.ts.net.evil.com", "", None, 5, ["x"],
    "a" * 64 + ".tailzz0000.ts.net"])
def test_8_nombres_invalidos(valor):
    assert tailscale.hostname_valido(valor) is None
    if isinstance(valor, str) and valor:
        with pytest.raises(ErrorValidacion):
            guardar_settings({"recepcion_hostname": valor})


CAMBIOS_INVALIDOS = {
    "desconectado": (lambda d: d.update(BackendState="Stopped"), "desconectado"),
    "sin_sesion": (lambda d: d.update(BackendState="NeedsLogin"), "sesión iniciada"),
    "estado_raro": (lambda d: d.update(BackendState="Algo"), "no está conectado"),
    "offline": (lambda d: d["Self"].update(Online=False), "sin conexión"),
    "online_texto": (lambda d: d["Self"].update(Online="true"), "sin conexión"),
    "sin_magicdns": (lambda d: d["CurrentTailnet"].update(MagicDNSEnabled=False), "MagicDNS"),
    "dominio_no_tailscale": (lambda d: (d.update(MagicDNSSuffix="ejemplo.invalid"),
                                        d["CurrentTailnet"].update(MagicDNSSuffix="ejemplo.invalid")), "dominio"),
    "sufijos_distintos": (lambda d: d.update(MagicDNSSuffix="tailotra.ts.net"), "dominio"),
    "nombre_de_otra_red": (lambda d: d["Self"].update(DNSName="sermar-prueba.tailotra.ts.net."), "no corresponde"),
    "nombre_ajeno": (lambda d: d["Self"].update(DNSName="panel.ejemplo.invalid."), "no corresponde"),
    "nombre_con_dos_niveles": (lambda d: d["Self"].update(DNSName="a.sermar-prueba.tailzz0000.ts.net."),
                               "no corresponde"),
    "sin_nombre": (lambda d: d["Self"].pop("DNSName"), "no es válido"),
    "sin_certificado": (lambda d: d.update(CertDomains=[]), "HTTPS"),
    "certificado_de_otro": (lambda d: d.update(CertDomains=["otra.tailzz0000.ts.net"]), "HTTPS"),
    "sin_funnel": (lambda d: d["Self"]["CapMap"].pop("funnel"), "Funnel no está permitido"),
    "sin_capmap": (lambda d: d["Self"].pop("CapMap"), "Funnel no está permitido"),
    "funnel_sin_443": (lambda d: (d["Self"]["CapMap"].pop("https://tailscale.com/cap/funnel-ports?ports=443,8443,10000"),
                                  d["Self"]["CapMap"].update({"https://tailscale.com/cap/funnel-ports?ports=8443": None})),
                       "puerto 443"),
    "sin_self": (lambda d: d.pop("Self"), "no se puede verificar"),
}


@pytest.mark.parametrize("caso", sorted(CAMBIOS_INVALIDOS))
def test_8_identidad_que_no_se_puede_usar(caso):
    cambio, mensaje = CAMBIOS_INVALIDOS[caso]
    with pytest.raises(tailscale.ErrorTailscale) as error:
        tailscale.identidad(status_real_simulado(x=cambio))
    assert mensaje in str(error.value) and CORREO not in str(error.value)


@pytest.mark.parametrize("texto", ['{"a": 1, "a": 2}', '{"BackendState": "Running", "Self": {', "[1, 2",
                                   '{"x": NaN}', '{"x": Infinity}', "", b"\xff\xfe"])
def test_9_json_malformado_o_ambiguo_no_se_acepta(texto):
    with pytest.raises((ValueError, UnicodeDecodeError)):
        tailscale.leer_json(texto)


@pytest.mark.parametrize("raro", [None, [], "texto", 1, {}])
def test_9_respuesta_que_no_es_un_objeto(raro):
    with pytest.raises(tailscale.ErrorTailscale):
        tailscale.identidad(raro)


@pytest.mark.parametrize("modo_status, mensaje", [
    ("json_invalido", "no se puede verificar"), ("json_duplicado", "no se puede verificar"),
    ("json_lista", "no se puede verificar"), ("falla", "no pudo informar")])
def test_9_status_simulado_malformado(entorno, modo_status, mensaje):
    modo(entorno, "modo_status", modo_status)
    with pytest.raises(tailscale.ErrorTailscale, match=mensaje):
        tailscale.detectar(COMANDO_FALSO)


def test_solo_se_permiten_consultas_de_lectura():
    for argumentos in (("funnel", "reset"), ("funnel", "--bg", "8001"), ("serve", "status", "--json"),
                       ("funnel", "reset", "--json"), ("up", "--json"), ("funnel", "--bg", "status", "--json")):
        with pytest.raises(tailscale.ErrorTailscale, match="no permitida"):
            tailscale.consultar(COMANDO_FALSO, *argumentos)


# ================================================================== configuración de Funnel (10, 11, 17)

def test_10_11_el_destino_es_solo_el_formulario_en_esta_pc():
    assert tailscale.destino(8001) == "http://127.0.0.1:8001"
    assert tailscale.comando_funnel(["tailscale.exe"], 8001) == ["tailscale.exe", "funnel", "http://127.0.0.1:8001"]
    for malo in (8000, 80, 443, 70000, "8001", True, None):
        with pytest.raises(ValueError):
            tailscale.destino(malo)
        with pytest.raises(ValueError):
            tailscale.comando_funnel(["tailscale.exe"], malo)
    comando = tailscale.comando_funnel(["tailscale.exe"], 8001)
    assert "--bg" not in comando and "reset" not in comando and "serve" not in comando


def sesion(destino="http://127.0.0.1:8001", host=HOST) -> dict:
    sitio = f"{host}:443"
    return {"TCP": {"443": {"HTTPS": True}}, "Web": {sitio: {"Handlers": {"/": {"Proxy": destino}}}},
            "AllowFunnel": {sitio: True}}


def test_10_la_sesion_exacta_se_acepta():
    assert tailscale.sesion_sermar({"Foreground": {"8fd2f35f18f879a4": sesion()}}, HOST, 8001) == \
        ("8fd2f35f18f879a4", "")
    assert tailscale.sesion_sermar({"Foreground": {"8fd2f35f18f879a4": sesion()}}, HOST, 8001, "8fd2f35f18f879a4")[0]


def _con(cambio):
    datos = {"Foreground": {"8fd2f35f18f879a4": sesion()}}
    cambio(datos)
    return datos


SESIONES_INVALIDAS = {
    "puerto_8000": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"]["/"].update(
        Proxy="http://127.0.0.1:8000"), "8000"),
    "localhost_8000": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"]["/"].update(
        Proxy="http://localhost:8000"), "8000"),
    "otro_puerto": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"]["/"].update(
        Proxy="http://127.0.0.1:8002"), "otro destino"),
    "red_local": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"]["/"].update(
        Proxy="http://192.168.0.10:8001"), "otro destino"),
    "todas_las_interfaces": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"]["/"].update(
        Proxy="http://0.0.0.0:8001"), "otro destino"),
    "ruta_extra": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"].update(
        {"/panel": {"Proxy": "http://127.0.0.1:8000"}}), "8000"),
    "archivos": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["Web"][f"{HOST}:443"]["Handlers"].update(
        {"/x": {"Path": "C:\\"}}), "otro destino"),
    "otro_nombre": (lambda d: d["Foreground"].update({"8fd2f35f18f879a4": sesion(host="otra.tailzz0000.ts.net")}),
                    "otro destino"),
    "sin_funnel": (lambda d: d["Foreground"]["8fd2f35f18f879a4"].pop("AllowFunnel"), "otro destino"),
    "otro_puerto_publico": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["TCP"].update({"8443": {"HTTPS": True}}),
                            "otro destino"),
    "tcp_crudo": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["TCP"]["443"].update(TCPForward="127.0.0.1:8000"),
                  "otro destino"),
    "verdadero_como_numero": (lambda d: d["Foreground"]["8fd2f35f18f879a4"]["TCP"]["443"].update(HTTPS=1),
                              "otro destino"),
    "clave_desconocida": (lambda d: d["Foreground"]["8fd2f35f18f879a4"].update(Services={"x": 1}), "otro destino"),
    "dos_sesiones": (lambda d: d["Foreground"].update({"eeeeeeeeeeeeeeee": sesion()}), "más de una"),
    "segundo_plano": (lambda d: d.update(TCP={"443": {"HTTPS": True}}), "otra configuración"),
    "servicios": (lambda d: d.update(Services={"svc:x": {}}), "otra configuración"),
    "sin_sesiones": (lambda d: d.update(Foreground={}), "no informa"),
    "clave_rara": (lambda d: d.update(Foreground={"no-hex!": sesion()}), "no se puede verificar"),
}


@pytest.mark.parametrize("caso", sorted(SESIONES_INVALIDAS))
def test_10_11_cualquier_otra_publicacion_se_rechaza(caso):
    cambio, mensaje = SESIONES_INVALIDAS[caso]
    clave, problema = tailscale.sesion_sermar(_con(cambio), HOST, 8001)
    assert clave is None and mensaje in problema, problema


def test_10_la_sesion_tiene_que_ser_siempre_la_misma():
    assert tailscale.sesion_sermar({"Foreground": {"aaaaaaaaaaaaaaaa": sesion()}}, HOST, 8001,
                                   "8fd2f35f18f879a4")[0] is None


@pytest.mark.parametrize("datos, vacio", [
    (None, False), ({}, True), ({"Foreground": {}}, True), ({"TCP": None, "Web": {}}, True),
    ({"Foreground": {"8fd2f35f18f879a4": sesion()}}, False), ({"TCP": {"443": {"HTTPS": True}}}, False),
    ({"Services": {"svc:x": {}}}, False), ([], False), ("x", False)])
def test_17_configuracion_previa(datos, vacio):
    assert tailscale.sin_configuracion(datos) is vacio


# ================================================================== programa (no configurable, firma)

@pytest.mark.parametrize("nombre", ["tailscale.py", "tailscale.exe", "cualquiera.exe"])
def test_programa_fuera_de_archivos_de_programa_se_rechaza(tmp_path, nombre):
    falso = tmp_path / nombre
    falso.write_bytes(b"MZ")
    assert tailscale.verificar_programa(falso)


@solo_windows
def test_programa_firmado_por_otro_se_rechaza(monkeypatch):
    """python.exe tiene una firma VÁLIDA (de la Python Software Foundation): no alcanza con estar firmado."""
    real = Path(getattr(sys, "_base_executable", sys.executable))
    monkeypatch.setattr(tailscale, "ubicaciones_confiables", lambda: [real])
    problemas = tailscale.verificar_programa(real)
    assert problemas and "Python Software Foundation" in problemas[0]


def _en_ubicacion_confiable(monkeypatch, ruta: Path) -> Path:
    monkeypatch.setattr(tailscale, "ubicaciones_confiables", lambda: [ruta])
    monkeypatch.setattr(tailscale, "_CACHE_FIRMAS", {})
    return ruta


@solo_windows
def test_programa_oficial_se_acepta(monkeypatch, tmp_path):
    """Con la respuesta de Windows simulada para la firma oficial. Si Tailscale está instalado en la PC, se comprueba
    además el archivo real: solo se LEE su firma, no se ejecuta."""
    for real in [p for p in tailscale.ubicaciones_confiables() if p.is_file()]:
        assert tailscale.verificar_programa(real) == []
    exe = _en_ubicacion_confiable(monkeypatch, tmp_path / "tailscale.exe")
    exe.write_bytes(b"MZ")

    def windows_dice(estado, sujeto):
        salida = json.dumps({"estado": estado, "sujeto": sujeto}).encode()
        monkeypatch.setattr(tailscale, "_CACHE_FIRMAS", {})
        monkeypatch.setattr(tailscale.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, salida, b""))
        return tailscale.verificar_programa(exe)

    oficial = "CN=Tailscale Inc., O=Tailscale Inc., L=Toronto, S=Ontario, C=CA"
    assert windows_dice("Valid", oficial) == []
    assert windows_dice("Valid", 'CN=x, O="Tailscale Inc.", C=CA') == []
    assert "no es válida" in windows_dice("HashMismatch", oficial)[0]                    # el nombre solo no alcanza
    assert "firmado por" in windows_dice("Valid", "CN=Tailscale Inc., O=Otra Empresa, C=CA")[0]
    assert windows_dice("Valid", None)


@solo_windows
def test_programa_alterado_se_rechaza(monkeypatch, tmp_path):
    """Un programa firmado al que le cambiaron el contenido: la firma la revisa Windows de verdad."""
    exe = _en_ubicacion_confiable(monkeypatch, tmp_path / "tailscale.exe")
    contenido = bytearray(Path(getattr(sys, "_base_executable", sys.executable)).read_bytes())
    contenido[len(contenido) // 2] ^= 0xFF
    exe.write_bytes(contenido)
    problemas = tailscale.verificar_programa(exe)
    assert problemas and "no es válida" in problemas[0], problemas


def test_2_tailscale_ausente(monkeypatch, tmp_path):
    """El resolver() de PRODUCCIÓN con Tailscale no instalado (sin ejecutar nada)."""
    resolver = _resolver_original()          # de una copia del módulo: no afecta al resto de las pruebas
    resolver.__globals__["ubicaciones_confiables"] = lambda: [tmp_path / "no" / "tailscale.exe"]
    comando, problemas = resolver()
    assert comando is None and "no está instalado" in problemas[0]


def _resolver_original():
    """El resolver() de producción (conftest lo reemplaza para que ninguna prueba encuentre el Tailscale real)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_tailscale_original", tailscale.__file__)
    copia = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copia)
    return copia.resolver


@solo_windows
def test_2_tailscale_ausente_no_abre_nada(entorno, monkeypatch):
    monkeypatch.setattr(tailscale, "resolver", lambda: (None, ["Tailscale no está instalado en esta PC."]))
    problemas = comprobar(entorno)
    assert any("no está instalado" in p for p in problemas)
    assert not funnel_lanzado(entorno) and not responde(entorno["puerto"])


# ================================================================== comprobaciones previas (2-6, 17, 18)

@pytest.mark.parametrize("modo_status, mensaje", [
    ("desconectado", "desconectado"), ("sin_sesion", "sesión iniciada"), ("offline", "sin conexión"),
    ("sin_funnel", "Funnel no está permitido"), ("sin_puerto_443", "puerto 443"), ("sin_https", "HTTPS"),
    ("sin_magicdns", "MagicDNS"), ("host_invalido", "no corresponde"), ("otro_dominio", "no corresponde"),
    ("json_invalido", "no se puede verificar"), ("json_duplicado", "no se puede verificar"),
    ("falla", "no pudo informar")])
def test_3_4_tailscale_que_no_puede_publicar_no_abre_nada(entorno, modo_status, mensaje):
    modo(entorno, "modo_status", modo_status)
    problemas = comprobar(entorno)
    assert problemas and mensaje in " ".join(problemas), problemas
    assert CORREO not in " ".join(problemas)
    assert not funnel_lanzado(entorno) and no_toco_tailscale_ajeno(entorno)


def test_comprobaciones_correctas(entorno):
    assert comprobar(entorno) == []


@pytest.mark.parametrize("modo_estado", ["falla", "json_invalido", "json_duplicado", "json_null"])
def test_6_si_no_se_puede_verificar_el_estado_de_funnel_no_abre(entorno, modo_estado):
    modo(entorno, "modo_estado", modo_estado)
    problemas = comprobar(entorno)
    assert any("No se pudo verificar la configuración de Funnel" in p for p in problemas), problemas


PREVIAS = {
    "funnel_manual_al_mismo_puerto": {"Foreground": {"8fd2f35f18f879a4": None}},     # se completa abajo
    "segundo_plano": {"TCP": {"443": {"HTTPS": True}},
                      "Web": {f"{HOST}:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}}},
    "serve_ajeno": {"TCP": {"8443": {"HTTPS": True}}},
    "servicio": {"Services": {"svc:otro": {"TCP": {"443": {"HTTPS": True}}}}},
}


def escribir_previa(e, caso) -> str:
    previa = json.loads(json.dumps(PREVIAS[caso]))
    if caso == "funnel_manual_al_mismo_puerto":
        previa["Foreground"]["8fd2f35f18f879a4"] = sesion(f"http://127.0.0.1:{e['puerto']}")
    texto = json.dumps(previa)
    (e["ts"] / "previa.json").write_text(texto, encoding="utf-8")
    return texto


@pytest.mark.parametrize("caso", sorted(PREVIAS))
def test_17_18_configuracion_previa_ajena_no_se_toca_ni_se_abre(entorno, caso):
    texto = escribir_previa(entorno, caso)
    problemas = comprobar(entorno)
    assert any("Ya hay una configuración de Tailscale Serve o Funnel" in p for p in problemas), problemas
    assert (entorno["ts"] / "previa.json").read_text(encoding="utf-8") == texto      # intacta
    assert not funnel_lanzado(entorno) and no_toco_tailscale_ajeno(entorno)


@solo_windows
def test_17_18_supervisor_con_funnel_ajeno_abierto_no_abre_y_no_lo_toca(entorno):
    """Como el Funnel manual en primer plano que hay ahora en la PC de desarrollo (apuntando al mismo puerto)."""
    texto = escribir_previa(entorno, "funnel_manual_al_mismo_puerto")
    r = correr(script=Path(__file__).parent / "ayudantes" / "supervisor_prueba.py")
    assert r.returncode == 2 and "Ya hay una configuración de Tailscale" in r.stdout, r.stdout
    assert (entorno["ts"] / "previa.json").read_text(encoding="utf-8") == texto
    assert not funnel_lanzado(entorno) and no_toco_tailscale_ajeno(entorno)
    assert not responde(entorno["puerto"]) and svc.leer_estado() == {}


@solo_windows
def test_17_configuracion_ajena_que_aparece_justo_antes_de_abrir(entorno, tmp_path, monkeypatch):
    """Otra publicación aparece entre las comprobaciones y el lanzamiento de Funnel: no se abre y no se toca."""
    pausas = tmp_path / "pausas"
    pausas.mkdir()
    monkeypatch.setenv("SERMAR_PRUEBA_PAUSAS", str(pausas))
    sup = lanzar("--pausa", "antes_tunel")
    assert esperar(lambda: (pausas / "llego_antes_tunel").exists() or sup.poll() is not None, 60)
    texto = escribir_previa(entorno, "segundo_plano")
    (pausas / "seguir_antes_tunel").write_text("", encoding="utf-8")
    salida = sup.communicate(timeout=60)[0]
    assert sup.returncode == 7 and "NO SE ABRIÓ EL TÚNEL" in salida, salida
    assert (entorno["ts"] / "previa.json").read_text(encoding="utf-8") == texto
    assert not funnel_lanzado(entorno) and not responde(entorno["puerto"]) and no_toco_tailscale_ajeno(entorno)


def test_identidad_cambiada_no_se_reemplaza_sola(entorno):
    modo(entorno, "host", "otra-pc.tailzz0000.ts.net")
    problemas = comprobar(entorno)
    assert any("cambió" in p and "otra-pc.tailzz0000.ts.net" in p for p in problemas), problemas
    assert cargar_settings()["recepcion_hostname"] == HOST                  # no se tocó


def test_sin_direccion_verificada_no_abre(entorno):
    guardar_settings({"recepcion_hostname": ""})
    assert any("Todavía no se verificó" in p for p in comprobar(entorno))


# ================================================================== ciclo de vida con procesos (1, 5, 10-13, 16, 21)

@solo_windows
def test_1_inicio_correcto_publica_solo_el_formulario_en_primer_plano(entorno, monkeypatch):
    monkeypatch.setenv("TS_DEBUG_FAKE", "x")
    monkeypatch.setenv("TAILSCALE_ALGO", "x")
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno)), "no arrancó"
        e = svc.estado_procesos()
        assert e["tunel"] == "activo" and e["direccion"]["url"] == URL
        abiertas = [c for c in llamadas(entorno) if c["args"][0] == "funnel" and c["args"][1] != "status"]
        assert [c["args"] for c in abiertas] == [["funnel", f"http://127.0.0.1:{entorno['puerto']}"]]
        assert all(c["entorno"] == [] for c in llamadas(entorno))            # sin variables TS_* / TAILSCALE*
        assert no_toco_tailscale_ajeno(entorno)
    finally:
        salida = cerrar(sup)
    assert f"Publicado en Internet (verificado): {URL}" in salida and CORREO not in salida


@solo_windows
def test_5_error_al_iniciar_funnel_cierra_todo(entorno):
    modo(entorno, "modo_funnel", "falla")
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 5 and "Tailscale Funnel se cerró al iniciar" in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, []), 15) and svc.leer_estado() == {}


@solo_windows
def test_5_funnel_que_no_confirma_la_publicacion_se_cierra(entorno, monkeypatch):
    modo(entorno, "modo_funnel", "no_registra")
    sup = lanzar()
    salida = sup.communicate(timeout=120)[0]
    assert sup.returncode == 6 and "no confirmó la publicación" in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, []), 15)


@solo_windows
@pytest.mark.parametrize("modo_sesion, mensaje", [
    ("destino_8000", "8000"), ("destino_otro", "otro destino"), ("regla_extra", "8000"), ("http_extra", "otro destino"),
    ("otra_sesion", "más de una"), ("segundo_plano", "otra configuración")])
def test_10_11_publicacion_distinta_al_abrir_cierra_todo(entorno, modo_sesion, mensaje):
    modo(entorno, "modo_sesion", modo_sesion)
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 6 and "SE CERRÓ EL TÚNEL" in salida and mensaje in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, []), 15) and no_toco_tailscale_ajeno(entorno)


@solo_windows
@pytest.mark.parametrize("modo_sesion, mensaje", [
    ("destino_8000", "8000"), ("otro_id", "ya no es la que abrió SERMAR"), ("otra_sesion", "más de una")])
def test_10_11_publicacion_que_cambia_mientras_esta_abierta_cierra_todo(entorno, modo_sesion, mensaje):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    pids = pids_registrados()
    modo(entorno, "modo_sesion", modo_sesion)
    salida = sup.communicate(timeout=60)[0]
    assert sup.returncode == 6 and mensaje in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


@solo_windows
def test_6_estado_de_funnel_que_deja_de_responder_cierra_todo(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    pids = pids_registrados()
    modo(entorno, "modo_estado", "falla")
    salida = sup.communicate(timeout=60)[0]
    assert sup.returncode == 6 and "no se puede verificar la publicación" in salida, salida
    modo(entorno, "modo_estado", "normal")                            # para poder comprobar que se cerró
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


@solo_windows
def test_identidad_que_cambia_mientras_esta_abierta_cierra_todo(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    pids = pids_registrados()
    modo(entorno, "host", "otra-pc.tailzz0000.ts.net")
    salida = sup.communicate(timeout=60)[0]
    # Lo detecta la verificación de la publicación (publica otro nombre) o la de identidad, la que llegue primero.
    assert sup.returncode == 6 and "SE CERRÓ EL TÚNEL" in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)
    assert cargar_settings()["recepcion_hostname"] == HOST


@solo_windows
def test_21_tailscale_desconectado_no_figura_activo_y_vuelve(entorno, admin, client):
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno)), "no arrancó"
        assert esperar(lambda: svc.estado_procesos()["tunel"] == "activo", 10)
        modo(entorno, "modo_status", "desconectado")
        assert esperar(lambda: svc.estado_procesos()["tunel"] == "sin_conexion", 30)
        hacer_login(client)
        pagina = client.get("/recepciones/servicio").text
        assert "Túnel sin conexión" in pagina and "Túnel activo" not in pagina
        modo(entorno, "modo_status", "normal")
        assert esperar(lambda: svc.estado_procesos()["tunel"] == "activo", 30)
        assert sup.poll() is None
    finally:
        cerrar(sup)


@solo_windows
def test_12_21_cierre_normal_deja_de_publicar_y_el_panel_lo_dice(entorno, admin, client):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    pids = pids_registrados()
    hacer_login(client)
    pagina = client.get("/recepciones/servicio").text
    assert "Túnel activo" in pagina and URL in pagina
    r = correr("detener")                                            # stop_recepcion.bat
    salida = sup.communicate(timeout=40)[0]
    assert r.returncode == 0 and "Listo" in r.stdout and sup.returncode == 0, r.stdout + salida
    assert esperar(lambda: todo_cerrado(entorno, pids), 15) and not publicacion_abierta(entorno)
    assert "ATENCIÓN" not in salida and no_toco_tailscale_ajeno(entorno)
    assert CIERRE_LIMPIO in salida and "No se pudo confirmar" not in salida, salida        # regresión
    pagina = client.get("/recepciones/servicio").text
    assert "Túnel detenido" in pagina and "Túnel activo" not in pagina and URL in pagina
    assert "no significa que el formulario esté disponible" in pagina
    qr = client.get("/recepciones/qr").text
    assert "Túnel detenido" in qr and "nadie puede entrar" in qr


@solo_windows
def test_13_si_tailscale_no_quita_la_publicacion_se_avisa_sin_tocarla(entorno):
    modo(entorno, "modo_funnel", "no_limpia")
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    salida = cerrar(sup)
    assert "ATENCIÓN: Tailscale todavía muestra la publicación de SERMAR" in salida, salida
    assert CIERRE_LIMPIO not in salida, salida
    assert no_toco_tailscale_ajeno(entorno)                         # nunca reset


@solo_windows
def test_13_respuesta_null_al_cerrar_no_confirma_el_cierre(entorno):
    modo(entorno, "modo_estado", "null_al_cerrar")                  # abre normal; «null» solo al confirmar el cierre
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    salida = cerrar(sup)
    assert "No se pudo confirmar que la publicación de SERMAR esté cerrada" in salida, salida
    assert CIERRE_LIMPIO not in salida, salida                      # no se afirma que se cerró...
    assert "todavía muestra la publicación" not in salida, salida   # ...ni que sigue publicada
    assert no_toco_tailscale_ajeno(entorno)


@solo_windows
def test_16_caida_del_supervisor_quita_la_publicacion(entorno):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    pids = pids_registrados()
    assert publicacion_abierta(entorno)
    subprocess.run(["taskkill", "/PID", str(sup.pid), "/F"], capture_output=True)    # sin cierre ordenado
    sup.communicate(timeout=20)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)          # el grupo de Windows cerró Funnel
    assert svc.estado_procesos()["tunel"] == "detenido"


@solo_windows
def test_19_sin_tunel_no_usa_tailscale(entorno):
    modo(entorno, "modo_status", "falla")                            # aunque Tailscale no funcione
    sup = lanzar("--sin-tunel")
    try:
        assert esperar(lambda: listo(entorno)), "no arrancó"
        assert svc.estado_procesos()["tunel"] == "sin_tunel"
        cliente = Http(entorno["puerto"])
        assert cliente.pedir("/recepcion")[0] in (200, 503)
        assert [c.secure for c in cliente.cookies if c.name == "sermar_recepcion"] in ([False], [])
    finally:
        cerrar(sup)
    assert llamadas(entorno) == []


def test_20_el_crm_no_ejecuta_tailscale_al_mostrar_el_panel(entorno, admin, client):
    hacer_login(client)
    for ruta in ("/recepciones/servicio", "/recepciones/qr", "/recepciones", "/"):
        assert client.get(ruta).status_code == 200, ruta
    assert llamadas(entorno) == []


# ================================================================== verificación de la dirección desde SERMAR

def verificar(client, **datos):
    return client.post("/recepciones/direccion", data={"csrf_token": token_csrf(client), **datos})


def test_direccion_se_verifica_y_se_guarda_la_primera_vez(entorno, admin, client, db, caplog):
    guardar_settings({"recepcion_hostname": ""})
    hacer_login(client)
    assert client.post("/recepciones/direccion", data={}).status_code == 403              # sin CSRF
    r = verificar(client)
    assert "verificada con Tailscale y guardada" in r.text and URL in r.text
    assert cargar_settings()["recepcion_hostname"] == HOST
    db.expire_all()
    registro = db.scalars(RegistroActividad.__table__.select().where(
        RegistroActividad.accion == svc.ACCION_DIRECCION)).all()
    assert len(registro) == 1
    r = verificar(client)
    assert "corresponde a esta PC" in r.text
    todo = json.dumps(cargar_settings()) + r.text + caplog.text + entorno["datos"].settings_file.read_text("utf-8")
    assert CORREO not in todo and "Persona Ficticia" not in todo and "100.64.0.99" not in todo


def test_direccion_cambiada_se_muestra_y_requiere_confirmacion(entorno, admin, client):
    hacer_login(client)
    modo(entorno, "host", "otra-pc.tailzz0000.ts.net")
    r = verificar(client)
    assert "La identidad de Tailscale de esta PC cambió" in r.text and "otra-pc.tailzz0000.ts.net" in r.text
    assert cargar_settings()["recepcion_hostname"] == HOST                              # no se reemplazó sola
    for falso in ("panel.ejemplo.invalid", "atacante.tailzz0000.ts.net", HOST, ""):
        verificar(client, reemplazar=falso)                                             # no es lo que informa Tailscale
        assert cargar_settings()["recepcion_hostname"] == HOST, falso
    r = verificar(client, reemplazar="otra-pc.tailzz0000.ts.net")
    assert "reemplazada" in r.text and cargar_settings()["recepcion_hostname"] == "otra-pc.tailzz0000.ts.net"


def test_direccion_con_tailscale_que_no_responde_informa_y_no_cambia(entorno, admin, client):
    hacer_login(client)
    for modo_status in ("desconectado", "json_duplicado", "sin_funnel"):
        modo(entorno, "modo_status", modo_status)
        r = verificar(client)
        assert "mensaje error" in r.text and cargar_settings()["recepcion_hostname"] == HOST, modo_status


def test_direccion_sin_tailscale_instalado(entorno, admin, client, monkeypatch):
    monkeypatch.setattr(tailscale, "resolver", lambda: (None, ["Tailscale no está instalado en esta PC."]))
    hacer_login(client)
    r = verificar(client)
    assert "no está instalado" in r.text and cargar_settings()["recepcion_hostname"] == HOST


def test_direccion_solo_la_verifica_un_administrador(entorno, operador, client, db):
    guardar_settings({"recepcion_hostname": ""})
    hacer_login(client, "operador")
    pagina = client.get("/recepciones/servicio").text
    assert "Verificar con Tailscale" not in pagina and "Solo un administrador puede verificarla" in pagina
    assert verificar(client).status_code == 403
    with pytest.raises(ErrorValidacion, match="administrador"):
        svc.verificar_direccion(db, operador)
    assert cargar_settings()["recepcion_hostname"] == "" and llamadas(entorno) == []


def test_direccion_si_falla_el_registro_no_cambia(entorno, admin, db, monkeypatch):
    guardar_settings({"recepcion_hostname": ""})

    def falla(*_a, **_k):
        raise RuntimeError("registro no disponible")
    monkeypatch.setattr(svc.auditoria, "registrar", falla)
    with pytest.raises(RuntimeError):
        svc.verificar_direccion(db, admin)
    assert cargar_settings()["recepcion_hostname"] == ""


def test_solo_se_guarda_el_nombre(entorno, admin, db):
    guardar_settings({"recepcion_hostname": ""})
    svc.verificar_direccion(db, admin)
    claves = {k for k, v in cargar_settings().items() if isinstance(v, str) and "ts.net" in v}
    assert claves == {"recepcion_hostname"} and cargar_settings()["recepcion_hostname"] == HOST
    texto = entorno["datos"].settings_file.read_text("utf-8")
    assert "Self" not in texto and "Tailnet" not in texto and CORREO not in texto


def test_estado_de_consola_muestra_la_direccion_y_el_tunel(entorno):
    r = correr("estado")
    assert r.returncode == 0 and URL in r.stdout and "Túnel detenido" in r.stdout
    assert llamadas(entorno) == []


# ================================================================== correcciones de la auditoría (H-1, H-2, H-3)

def _registros_direccion() -> list[dict]:
    """Registros de actividad de la dirección, leídos con una sesión NUEVA (solo lo confirmado en la base)."""
    from app.core import db as dbmod
    with dbmod.get_sessionmaker()() as s:
        return [dict(fila._mapping) for fila in s.execute(
            RegistroActividad.__table__.select().where(RegistroActividad.accion == svc.ACCION_DIRECCION))]


class CommitQueFalla:
    """Hace fallar Session.commit mientras está activo y lo restaura al salir (solo eso: no deshace los demás
    cambios de monkeypatch, como el Tailscale simulado o la carpeta de datos temporal)."""

    def __init__(self):
        self.n = 0

    def __enter__(self):
        from sqlalchemy.exc import OperationalError
        from sqlalchemy.orm import Session
        self._original = Session.commit

        def falla(_sesion):
            self.n += 1
            raise OperationalError("COMMIT", {}, Exception("disk I/O error"))
        Session.commit = falla
        return self

    def __exit__(self, *_):
        from sqlalchemy.orm import Session
        Session.commit = self._original
        return False


def test_h1_si_falla_el_commit_la_primera_vez_no_queda_nombre_ni_registro(entorno, admin, db):
    from sqlalchemy.exc import OperationalError
    guardar_settings({"recepcion_hostname": ""})
    with CommitQueFalla() as commits, pytest.raises(OperationalError):
        svc.verificar_direccion(db, admin)
    assert commits.n == 1
    assert cargar_settings()["recepcion_hostname"] == "" and _registros_direccion() == []


def test_h1_si_falla_el_commit_al_reemplazar_queda_el_nombre_anterior(entorno, admin, db):
    from sqlalchemy.exc import OperationalError
    nuevo = "otra-pc.tailzz0000.ts.net"
    modo(entorno, "host", nuevo)
    with CommitQueFalla(), pytest.raises(OperationalError):
        svc.verificar_direccion(db, admin, reemplazar=nuevo)
    assert cargar_settings()["recepcion_hostname"] == HOST and _registros_direccion() == []
    r = svc.verificar_direccion(db, admin, reemplazar=nuevo)                # recuperación: ahora sí
    assert r["resultado"] == "reemplazada" and cargar_settings()["recepcion_hostname"] == nuevo
    assert len(_registros_direccion()) == 1                                 # confirmado (visto desde otra sesión)


def test_h1_pantalla_con_commit_fallido_no_informa_exito(entorno, admin, client):
    guardar_settings({"recepcion_hostname": ""})
    hacer_login(client)
    csrf = token_csrf(client)
    with CommitQueFalla():
        r = client.post("/recepciones/direccion", data={"csrf_token": csrf})
    assert "No se pudo registrar el cambio" in r.text and "guardada" not in r.text
    assert cargar_settings()["recepcion_hostname"] == "" and _registros_direccion() == []
    r = verificar(client)                                                   # recuperación
    assert "verificada con Tailscale y guardada" in r.text and len(_registros_direccion()) == 1


def test_h1_si_tampoco_se_puede_compensar_se_avisa_sin_informar_exito(entorno, admin, db, monkeypatch, caplog):
    guardar_settings({"recepcion_hostname": ""})
    original = svc.guardar_settings
    escrituras = {"n": 0}

    def segunda_falla(cambios):
        escrituras["n"] += 1
        if escrituras["n"] > 1:
            raise PermissionError("settings.json en uso")
        return original(cambios)
    monkeypatch.setattr(svc, "guardar_settings", segunda_falla)
    with CommitQueFalla(), pytest.raises(ErrorValidacion, match="tampoco se pudo volver a la dirección anterior"):
        svc.verificar_direccion(db, admin)
    monkeypatch.setattr(svc, "guardar_settings", original)
    assert escrituras["n"] == 2 and _registros_direccion() == []
    # El límite documentado: el nombre nuevo quedó sin registro. Se avisa en pantalla y en el log (sin datos de cuenta).
    assert cargar_settings()["recepcion_hostname"] == HOST
    assert "No se pudo volver a la dirección pública anterior" in caplog.text and CORREO not in caplog.text


def test_h2_settings_viejo_de_cloudflare_no_cambia_la_cookie(sistema, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import crear_app_publica
    from tests.test_recepcion_publica import habilitar
    habilitar(True)
    archivo = sistema.settings_file
    archivo.parent.mkdir(parents=True, exist_ok=True)
    for viejo in (True, False):
        archivo.write_text(json.dumps({"recepcion_cookie_https": viejo}), encoding="utf-8")
        assert "recepcion_cookie_https" not in cargar_settings()
        for https, segura in (("0", False), ("1", True), (None, False)):
            if https is None:
                monkeypatch.delenv("SERMAR_RECEPCION_HTTPS", raising=False)
            else:
                monkeypatch.setenv("SERMAR_RECEPCION_HTTPS", https)
            with TestClient(crear_app_publica(), base_url="https://testserver") as c:
                cookie = c.get("/recepcion").headers.get("set-cookie", "")
            assert cookie.startswith("sermar_recepcion=") and ("secure" in cookie.lower()) is segura, (viejo, https)
    guardar_settings({"sesion_horas": 8})                                   # al guardar, el ajuste viejo se borra
    assert "recepcion_cookie_https" not in json.loads(archivo.read_text(encoding="utf-8"))


@solo_windows
@pytest.mark.parametrize("sin_tunel", [True, False])
def test_h2_el_supervisor_decide_secure_aunque_settings_diga_otra_cosa(entorno, sin_tunel):
    from tests.test_recepcion_publica import habilitar
    habilitar(True)
    archivo = entorno["datos"].settings_file
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    archivo.write_text(json.dumps({**datos, "recepcion_cookie_https": not sin_tunel}), encoding="utf-8")
    sup = lanzar("--sin-tunel") if sin_tunel else lanzar()
    try:
        assert esperar(lambda: listo(entorno)), "no arrancó"
        cliente = Http(entorno["puerto"])
        assert cliente.pedir("/recepcion")[0] == 200
        assert [c.secure for c in cliente.cookies if c.name == "sermar_recepcion"] == [not sin_tunel]
    finally:
        cerrar(sup)


@solo_windows
def test_h3_respuesta_null_al_abrir_funnel_cierra_todo(entorno):
    modo(entorno, "modo_estado", "null_con_sesion")         # antes de abrir: «{}»; con la sesión abierta: «null»
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 6 and "no se puede verificar" in salida, salida
    assert "no confirmó la publicación a tiempo" not in salida, salida      # no se la tomó como «todavía nada»
    modo(entorno, "modo_estado", "normal")
    assert esperar(lambda: todo_cerrado(entorno, []), 15)


def test_h3_null_no_es_sin_configuracion():
    assert tailscale.sin_configuracion(None) is False and tailscale.respuesta_verificable(None) is False
    clave, problema = tailscale.sesion_sermar(None, HOST, 8001)
    assert clave is None and "no se puede verificar" in problema


# ================================================================== confirmación del cierre (tres estados)

SESION_ID = "8fd2f35f18f879a4"


@pytest.mark.parametrize("datos, estado", [
    (None, "no_verificable"), ([], "no_verificable"), ("x", "no_verificable"),
    ({"Foreground": "raro"}, "no_verificable"), ({"Foreground": None}, "no_verificable"),
    ({"Foreground": []}, "no_verificable"),
    ({}, "cerrada"), ({"Foreground": {}}, "cerrada"), ({"Foreground": {"eeeeeeeeeeeeeeee": {}}}, "cerrada"),
    ({"Foreground": {SESION_ID: {}}}, "presente")])
def test_estado_de_la_sesion_al_cerrar(datos, estado):
    assert tailscale.estado_sesion(datos, SESION_ID) == estado
