"""Auditoría final de la recepción digital: M-1 (comparación estricta de la configuración de Cloudflare) y M-2 (carrera
entre iniciar y detener).

Las pruebas de procesos usan el supervisor REAL con el túnel SIMULADO (tests/ayudantes) y PAUSAS reproducibles en
puntos fijos del arranque (--pausa): la prueba espera a que el supervisor llegue al punto, hace lo que corresponda
(detener, otro arranque) y recién entonces lo deja seguir. No dependen de demoras ni de la suerte. Nunca usan data\\
ni los puertos 8000/8001/8002."""
import copy
import json
import subprocess
import time
from pathlib import Path

import pytest

from app.core import procesos
from app.services import servicio_recepcion as svc
from tests.ayudantes.tunel_falso import ORIGEN
from tests.test_servicio_recepcion import (SCRIPT, SUPERVISOR_PRUEBA, TUNEL_ID, cerrar, correr, efectiva, entorno,  # noqa: F401
                                           esperar, lanzar, listo, pids_registrados, plan_base, responde,
                                           solo_windows, todo_cerrado)


# ================================================================== M-1. configuración efectiva: comparación estricta

def real(plan) -> dict:
    """Lo que informa cloudflared en /config para la configuración de SERMAR (formato completo, como el real)."""
    def regla(host, servicio):
        return {"hostname": host, "path": None, "service": servicio, "originRequest": copy.deepcopy(ORIGEN)}
    return {"version": -1, "config": {
        "ingress": [regla(plan["hostname"], f"http://127.0.0.1:{plan['puerto']}"), regla("", "http_status:404")],
        "warp-routing": {}, "originRequest": copy.deepcopy(ORIGEN)}}


def con(plan, cambio) -> dict:
    datos = real(plan)
    cambio(datos)
    return datos


def test_m1_la_configuracion_exacta_se_acepta(entorno):
    plan = plan_base(entorno)
    assert svc.verificar_config_efectiva(real(plan), plan) == []
    assert svc.verificar_config_efectiva(efectiva(plan), plan) == []          # versión que omite opciones de fábrica


FORMATOS_LEGITIMOS = {
    "tiempos_como_texto": lambda d: d["config"]["originRequest"].update(connectTimeout="30s", keepAliveTimeout="1m30s"),
    "tiempos_con_decimales": lambda d: d["config"]["ingress"][0]["originRequest"].update(tlsTimeout=10.0),
    "listas_vacias": lambda d: d["config"]["originRequest"].update(ipRules=[]),
    "access_nulo": lambda d: d["config"]["ingress"][1]["originRequest"].update(access=None),
    "sin_origin_request": lambda d: d["config"].pop("originRequest"),
    "warp_nulo": lambda d: d["config"].update({"warp-routing": None}),
    "warp_apagado_explicito": lambda d: d["config"]["warp-routing"].update(enabled=False),
    "nombre_en_mayusculas": lambda d: d["config"]["ingress"][0].update(hostname=d["config"]["ingress"][0]["hostname"].upper()),
    "ruta_vacia": lambda d: d["config"]["ingress"][0].update(path=""),
    "mismo_tunel": lambda d: d["config"].update(tunnel=TUNEL_ID.upper()),
}


@pytest.mark.parametrize("caso", sorted(FORMATOS_LEGITIMOS))
def test_m1_diferencias_de_formato_conocidas_no_cuentan(entorno, caso):
    plan = plan_base(entorno)
    assert svc.verificar_config_efectiva(con(plan, FORMATOS_LEGITIMOS[caso]), plan) == []


def test_m1_el_mismo_archivo_de_credenciales_se_acepta(entorno):
    plan = plan_base(entorno)
    datos = con(plan, lambda d: d["config"].update({"credentials-file": plan["credenciales"].upper()}))
    assert svc.verificar_config_efectiva(datos, plan) == []


def _origen(indice, **cambios):
    """Cambia originRequest global (indice None) o de la regla «indice»."""
    def cambio(d):
        destino = d["config"]["originRequest"] if indice is None else d["config"]["ingress"][indice]["originRequest"]
        destino.update(cambios)
    return cambio


DISTINTAS = {
    # originRequest global inesperado
    "global_host_header": _origen(None, httpHostHeader="panel.ejemplo.invalid"),
    "global_clave_desconocida": _origen(None, nuevaOpcion=True),
    "global_no_tls_verify": _origen(None, noTLSVerify=True),
    "global_ip_rules": _origen(None, ipRules=[{"prefix": "0.0.0.0/0", "ports": [], "allow": True}]),
    "global_access": _origen(None, access={"required": True, "teamName": "x", "audTag": ["y"]}),
    "global_access_clave_extra": _origen(None, access={"required": False, "teamName": "", "audTag": [], "x": 1}),
    "global_no_es_objeto": lambda d: d["config"].update(originRequest=["x"]),
    # bastión / proxy
    "bastion_regla_1": _origen(0, bastionMode=True),
    "bastion_regla_404": _origen(1, bastionMode=True),
    "bastion_global": _origen(None, bastionMode=True),
    "proxy_socks": _origen(0, proxyType="socks"),
    "proxy_direccion": _origen(0, proxyAddress="0.0.0.0", proxyPort=1080),
    # otras opciones y tipos
    "host_header_regla": _origen(0, httpHostHeader="127.0.0.1:8000"),
    "server_name": _origen(0, originServerName="otro.ejemplo.invalid"),
    "tiempo_cambiado": _origen(0, connectTimeout=31),
    "tiempo_texto_sin_unidad": _origen(0, connectTimeout="30"),
    "booleano_como_numero": _origen(0, noHappyEyeballs=0),
    "numero_como_booleano": _origen(0, keepAliveConnections=True),
    "regla_clave_desconocida": lambda d: d["config"]["ingress"][0].update(location="x"),
    # túnel y credenciales
    "tunel_distinto": lambda d: d["config"].update(tunnel="33333333-3333-4333-a333-333333333333"),
    "tunel_vacio": lambda d: d["config"].update(tunnel=""),
    "credenciales_distintas": lambda d: d["config"].update({"credentials-file": str(Path.home() / "otra.json")}),
    "credenciales_no_texto": lambda d: d["config"].update({"credentials-file": 5}),
    # claves globales adicionales
    "clave_global_socks": lambda d: d["config"].update(socks5={"enabled": True}),
    "clave_global_logfile": lambda d: d["config"].update(logfile="C:\\x.log"),
    "clave_raiz_extra": lambda d: d.update(extra=1),
    "warp_activado": lambda d: d["config"].update({"warp-routing": {"enabled": True}}),
    "warp_clave_desconocida": lambda d: d["config"].update({"warp-routing": {"otra": 1}}),
    "warp_flujos": lambda d: d["config"].update({"warp-routing": {"maxActiveFlows": 10}}),
    # reglas de ingress adicionales o distintas
    "regla_adicional": lambda d: d["config"]["ingress"].insert(1, copy.deepcopy(d["config"]["ingress"][0])),
    "regla_al_final": lambda d: d["config"]["ingress"].append(copy.deepcopy(d["config"]["ingress"][1])),
    "sin_reglas": lambda d: d["config"].update(ingress=[]),
    "reglas_invertidas": lambda d: d["config"]["ingress"].reverse(),
    "con_ruta": lambda d: d["config"]["ingress"][0].update(path="^/admin"),
    "otro_destino": lambda d: d["config"]["ingress"][0].update(service="http://127.0.0.1:8000"),
    # versión
    "remota": lambda d: d.update(version=2),
    "version_texto": lambda d: d.update(version="-1"),
    "sin_version": lambda d: d.pop("version"),
}


@pytest.mark.parametrize("caso", sorted(DISTINTAS))
def test_m1_cualquier_diferencia_se_rechaza(entorno, caso):
    plan = plan_base(entorno)
    problemas = svc.verificar_config_efectiva(con(plan, DISTINTAS[caso]), plan)
    assert problemas, caso
    assert all(isinstance(p, str) and p for p in problemas)


@pytest.mark.parametrize("raro", [None, [], "texto", 5, {}, {"version": -1}, {"version": -1, "config": None},
                                  {"version": -1, "config": {"ingress": "x"}},
                                  {"version": -1, "config": {"ingress": [None, None]}},
                                  {"version": -1, "config": {"ingress": [{}, {}], "originRequest": "x"}}])
def test_m1_json_incompleto_o_invalido_se_rechaza(entorno, raro):
    assert svc.verificar_config_efectiva(raro, plan_base(entorno))


def test_m1_plan_sin_datos_no_valida_nada(entorno):
    """Sin el túnel o las credenciales en el plan, un /config que los informe no se puede dar por bueno."""
    plan = plan_base(entorno)
    incompleto = {"puerto": plan["puerto"], "hostname": plan["hostname"]}
    assert svc.verificar_config_efectiva(con(plan, lambda d: d["config"].update(tunnel=TUNEL_ID)), incompleto)


def test_m1_la_esperada_sale_del_plan(entorno):
    plan = plan_base(entorno)
    esperada = svc.config_esperada(plan)["config"]
    assert esperada["tunnel"] == TUNEL_ID and esperada["ingress"][0]["service"] == f"http://127.0.0.1:{plan['puerto']}"
    assert [r["hostname"] for r in esperada["ingress"]] == [plan["hostname"], ""]
    assert esperada["ingress"][1]["service"] == "http_status:404"
    assert esperada["originRequest"]["bastionMode"] is False and esperada["warp-routing"]["enabled"] is False


@solo_windows
@pytest.mark.parametrize("modo", ["bastion", "origen_global", "tunel_distinto", "credenciales_distintas",
                                  "clave_global", "config_incompleta", "config_invalida"])
def test_m1_cloudflared_con_otra_configuracion_no_abre(entorno, modo):
    entorno["modo"].write_text(modo, encoding="utf-8")
    sup = lanzar()
    salida = sup.communicate(timeout=90)[0]
    assert sup.returncode == 6, salida
    assert "SE CERRÓ EL TÚNEL" in salida
    assert not responde(entorno["puerto"]) and not responde(entorno["metricas"], "/ready")
    assert not procesos.instancia_abierta(svc.nombre_instancia())


@solo_windows
@pytest.mark.parametrize("modo", ["bastion", "origen_global", "config_invalida"])
def test_m1_configuracion_que_cambia_despues_de_iniciar_cierra_todo(entorno, modo):
    sup = lanzar()
    assert esperar(lambda: listo(entorno)), "no arrancó"
    assert svc.estado_procesos()["tunel"] == "conectado"
    pids = pids_registrados()
    entorno["modo"].write_text(modo, encoding="utf-8")
    salida = sup.communicate(timeout=40)[0]
    assert sup.returncode == 6 and "SE CERRÓ EL TÚNEL" in salida, salida
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


# ================================================================== M-2. carrera entre iniciar y detener

@pytest.fixture()
def pausas(entorno, tmp_path, monkeypatch):
    carpeta = tmp_path / "pausas"
    carpeta.mkdir()
    monkeypatch.setenv("SERMAR_PRUEBA_PAUSAS", str(carpeta))
    return carpeta


def llego(carpeta: Path, punto: str, sup: subprocess.Popen) -> None:
    assert esperar(lambda: (carpeta / f"llego_{punto}").exists() or sup.poll() is not None, 60)
    assert sup.poll() is None, sup.communicate()[0]


def seguir(carpeta: Path, punto: str) -> None:
    (carpeta / f"seguir_{punto}").write_text("", encoding="utf-8")


def detener_en_paralelo() -> subprocess.Popen:
    return lanzar("detener", script=SCRIPT)


def nada_abierto(e) -> bool:
    return todo_cerrado(e, []) and svc.leer_estado() == {}


def sin_tunel_lanzado(e) -> bool:
    return not e["registro"].exists()                      # el túnel simulado anota cuando se lo lanza


@solo_windows
def test_m2_1_detener_justo_antes_de_crear_el_mutex(entorno, pausas):
    sup = lanzar("--pausa", "antes_instancia")
    llego(pausas, "antes_instancia", sup)
    assert not procesos.instancia_abierta(svc.nombre_instancia())      # todavía no existe nada
    r = correr("detener")
    assert r.returncode == 0 and "no estaba abierta" in r.stdout and "se detiene sola" in r.stdout
    seguir(pausas, "antes_instancia")
    salida = sup.communicate(timeout=40)[0]
    assert sup.returncode == 0 and "antes de terminar de iniciar" in salida, salida
    assert nada_abierto(entorno) and sin_tunel_lanzado(entorno) and not responde(entorno["puerto"])


@solo_windows
def test_m2_2_detener_mientras_se_prepara_el_grupo(entorno, pausas):
    sup = lanzar("--pausa", "grupo")
    llego(pausas, "grupo", sup)
    assert procesos.instancia_abierta(svc.nombre_instancia())          # mutex tomado, grupo todavía no
    d = detener_en_paralelo()
    time.sleep(1.5)
    assert d.poll() is None                                             # espera el arbitraje: no se intercala
    seguir(pausas, "grupo")
    salida_d = d.communicate(timeout=60)[0]
    salida = sup.communicate(timeout=40)[0]
    assert d.returncode == 0 and "Cerrando" in salida_d and "Listo" in salida_d, salida_d
    # El cierre entra apenas el supervisor suelta el arbitraje: lo ve en el control siguiente (al terminar de crear
    # la instancia o antes de lanzar el servidor). En los dos casos no se lanza nada.
    assert sup.returncode == 0 and "Se pidió cerrar" in salida, salida
    assert "Iniciando el servidor público" not in salida
    assert nada_abierto(entorno) and sin_tunel_lanzado(entorno)


@solo_windows
def test_m2_3_detener_justo_antes_de_lanzar_el_servidor(entorno, pausas):
    sup = lanzar("--pausa", "antes_servidor")
    llego(pausas, "antes_servidor", sup)
    d = detener_en_paralelo()
    assert esperar(lambda: svc.leer_pedido_cierre() is not None, 30)
    seguir(pausas, "antes_servidor")
    salida_d, salida = d.communicate(timeout=60)[0], sup.communicate(timeout=40)[0]
    assert d.returncode == 0, salida_d
    assert sup.returncode == 0 and "no se abrió el servidor público" in salida, salida
    assert "Iniciando el servidor público" not in salida
    assert nada_abierto(entorno) and sin_tunel_lanzado(entorno)


@solo_windows
def test_m2_4_detener_entre_el_servidor_y_cloudflared(entorno, pausas):
    sup = lanzar("--pausa", "antes_tunel")
    llego(pausas, "antes_tunel", sup)
    assert svc.servidor_funcionando(entorno["puerto"])                  # el servidor ya está arriba
    pids = pids_registrados()
    d = detener_en_paralelo()
    assert esperar(lambda: svc.leer_pedido_cierre() is not None, 30)
    seguir(pausas, "antes_tunel")
    salida_d, salida = d.communicate(timeout=60)[0], sup.communicate(timeout=40)[0]
    assert d.returncode == 0, salida_d
    assert sup.returncode == 0 and "no se abrió el túnel" in salida, salida
    assert sin_tunel_lanzado(entorno)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15) and svc.leer_estado() == {}


@solo_windows
def test_m2_5_doble_inicio_durante_el_arranque(entorno, pausas):
    a = lanzar("--pausa", "grupo")
    llego(pausas, "grupo", a)
    b = lanzar()                                     # llega mientras «a» crea la instancia (tiene el arbitraje)
    time.sleep(1.5)
    assert b.poll() is None
    seguir(pausas, "grupo")
    salida_b = b.communicate(timeout=60)[0]
    assert b.returncode == 2 and "ya está abierta" in salida_b, salida_b
    assert esperar(lambda: listo(entorno)), "el primero no arrancó"
    token = svc.leer_estado()["token"]
    c = correr(script=SUPERVISOR_PRUEBA)             # un tercero, con la instancia ya funcionando
    assert c.returncode == 2 and svc.leer_estado()["token"] == token     # no tocó el estado ajeno
    pids = pids_registrados()
    salida = cerrar(a)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15), salida
    assert svc.leer_estado() == {}


@solo_windows
def test_m2_5b_dos_inicios_simultaneos_abren_uno_solo(entorno):
    a, b = lanzar(), lanzar()
    assert esperar(lambda: a.poll() is not None or b.poll() is not None, 60)
    perdedor, ganador = (a, b) if a.poll() is not None else (b, a)
    assert perdedor.returncode == 2 and "ya está abierta" in perdedor.communicate(timeout=10)[0]
    assert esperar(lambda: listo(entorno)) and ganador.poll() is None
    pids = pids_registrados()
    cerrar(ganador)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


@solo_windows
def test_m2_6_nuevo_arranque_despues_de_un_cierre_correcto(entorno):
    for vuelta in (1, 2, 3):
        sup = lanzar()
        assert esperar(lambda: listo(entorno)), f"no arrancó en la vuelta {vuelta}"
        assert svc.estado_procesos()["tunel"] == "conectado"
        pids = pids_registrados()
        salida = cerrar(sup)
        assert sup.returncode == 0, salida
        assert esperar(lambda: todo_cerrado(entorno, pids), 15) and svc.leer_estado() == {}
        assert svc.leer_pedido_cierre() is not None                  # el pedido viejo queda… y no impide arrancar


@solo_windows
def test_m2_6b_un_detener_sin_nada_abierto_no_impide_arrancar_despues(entorno):
    assert correr("detener").returncode == 0
    time.sleep(0.2)
    sup = lanzar()
    try:
        assert esperar(lambda: listo(entorno)), "un pedido de cierre viejo impidió arrancar"
    finally:
        pids = pids_registrados()
        cerrar(sup)
    assert esperar(lambda: todo_cerrado(entorno, pids), 15)


def test_m2_pedido_de_cierre_solo_vale_si_es_posterior_al_lanzamiento(entorno):
    sup = svc.Supervisor()
    sup._lanzado = 1000
    assert not sup._cierre_pedido()                                   # no hay pedido
    for valor, vale in ((999, False), (1000, True), (5000, True)):
        svc._archivo_pedido_cierre().parent.mkdir(parents=True, exist_ok=True)
        svc._archivo_pedido_cierre().write_text(json.dumps({"pedido": valor}), encoding="utf-8")
        assert sup._cierre_pedido() is vale, valor
    for raro in ("no es json", json.dumps({"pedido": "5000"}), json.dumps({"pedido": True}), json.dumps([1])):
        svc._archivo_pedido_cierre().write_text(raro, encoding="utf-8")
        assert svc.leer_pedido_cierre() is None and not sup._cierre_pedido()


@solo_windows
def test_m2_los_pedidos_siempre_avanzan_y_el_inicio_es_anterior(entorno):
    base = svc.nombre_instancia()
    with procesos.Arbitraje(base):
        primero = svc.registrar_pedido_cierre()
    with procesos.Arbitraje(base):
        segundo = svc.registrar_pedido_cierre()
    assert segundo > primero and svc.leer_pedido_cierre() == segundo
    assert procesos.momento_de_inicio() < procesos.ahora()


@solo_windows
def test_m2_el_arbitraje_es_exclusivo_y_vence(entorno):
    import threading
    base = svc.nombre_instancia()
    tomado, soltar = threading.Event(), threading.Event()

    def otro():
        with procesos.Arbitraje(base):
            tomado.set()
            soltar.wait(10)
    hilo = threading.Thread(target=otro)
    hilo.start()
    assert tomado.wait(10)
    with pytest.raises(TimeoutError):
        with procesos.Arbitraje(base, 0.3):
            pass
    soltar.set()
    hilo.join()
    with procesos.Arbitraje(base, 5):                 # liberado: se obtiene
        pass
