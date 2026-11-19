"""Auditoría final de la recepción digital: M-2 (carrera entre iniciar y detener), con Tailscale Funnel.

Las pruebas de procesos usan el supervisor REAL con Tailscale SIMULADO (tests/ayudantes) y PAUSAS reproducibles en
puntos fijos del arranque (--pausa): la prueba espera a que el supervisor llegue al punto, hace lo que corresponda
(detener, otro arranque) y recién entonces lo deja seguir. No dependen de demoras ni de la suerte. Nunca usan data\
ni los puertos 8000/8001, ni el Tailscale real."""
import json
import subprocess
import time
from pathlib import Path

import pytest

from app.core import procesos
from app.services import servicio_recepcion as svc
from tests.test_servicio_recepcion import (SCRIPT, SUPERVISOR_PRUEBA, cerrar, correr, entorno, esperar,  # noqa: F401
                                           funnel_lanzado, lanzar, listo, pids_registrados, publicacion_abierta,
                                           responde, solo_windows, todo_cerrado)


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
    return not funnel_lanzado(e) and not publicacion_abierta(e)     # Tailscale simulado anota cada ejecución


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
def test_m2_4_detener_entre_el_servidor_y_funnel(entorno, pausas):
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
        assert svc.estado_procesos()["tunel"] == "activo"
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
