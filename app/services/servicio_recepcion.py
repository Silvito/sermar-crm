"""Recepción digital como servicio: habilitación administrativa, dirección pública, estado de los procesos y supervisor.

Dos controles INDEPENDIENTES:
  1. Administrativo (desde SERMAR, solo administradores): tabla recepcion_habilitacion de la base (una fila), fuente
     ÚNICA de verdad. Se cambia en la MISMA transacción que su registro de actividad: si algo falla, no cambia nada.
     El proceso público la lee en CADA solicitud y la confirmación de una recepción toma antes el bloqueo de
     escritura de esa fila (una deshabilitación ya confirmada nunca deja pasar una recepción nueva). Si no se puede
     leer, se considera deshabilitada (falla cerrada). No borra ni modifica recepciones.
  2. Proceso (desde Windows): run_recepcion.bat inicia el servidor público (127.0.0.1:<puerto>) y la publicación en
     Internet con Tailscale Funnel; stop_recepcion.bat (o Ctrl+C) los cierra. Sin el proceso no hay formulario:
     SERMAR (run.bat) no lo sirve ni lo publica.

Publicación (detalle en app/services/tailscale.py): «tailscale funnel http://127.0.0.1:<puerto>» EN PRIMER PLANO,
como hijo del supervisor (nunca --bg ni reset). Solo el tailscale.exe oficial con firma de «Tailscale Inc.». Antes de
abrir: ninguna configuración de Serve/Funnel en la PC (si hay una, no se toca y no se abre nada). Después y cada 2 s:
exactamente una sesión, la misma, con exactamente la configuración esperada; si no, se cierra todo.

Dirección pública (QR permanente): el nombre de la PC en Tailscale (NOMBRE.RED.ts.net), verificado por un
administrador desde SERMAR (verificar_direccion). Se guarda SOLO ese nombre (settings.json, recepcion_hostname); la
dirección https://NOMBRE/recepcion se arma desde él. Si la identidad de Tailscale cambia, no se reemplaza sola: el
supervisor no abre y el administrador tiene que confirmar el cambio. La dirección guardada NO significa que el
formulario esté disponible: eso lo dice el estado verificado del túnel (estado_procesos).

Procesos (app/core/procesos.py): mutex con nombre (una sola instancia), evento con nombre (pedido de cierre) y grupo
de procesos con nombre (si el supervisor termina, Windows cierra a sus hijos, incluido Funnel). Nunca se cierra un
proceso por PID.

Arranque y cierre casi simultáneos (protocolo; ver detener() y Supervisor.iniciar()):
  - stop_recepcion.bat SIEMPRE deja un pedido de cierre con su hora (data/tmp/recepcion_detener.json), tomada con
    el mutex de arbitraje en la mano. Haya o no instancia: así no se pierde aunque el supervisor todavía no haya
    creado nada (por ejemplo, mientras Python carga).
  - El supervisor obedece un pedido cuya hora es POSTERIOR al momento en que se lanzó run_recepcion.bat (la creación
    de su proceso, según Windows). Uno anterior es de un cierre viejo y no impide arrancar. El archivo no se borra
    nunca (no hay carreras al borrarlo): cada pedido nuevo lo reemplaza, siempre con una hora mayor.
  - El supervisor revisa el pedido (y el evento) al crear la instancia, antes de lanzar el servidor, antes de lanzar
    Funnel, mientras espera que Funnel confirme y después en cada vuelta de vigilancia.
  - Crear la instancia + escribir su estado, y (en el cierre) mirar si hay instancia + dejar el pedido + borrar un
    estado viejo, se hacen con el mutex de arbitraje: el cierre nunca borra el estado de una instancia que se está
    creando, y si la instancia ya existe, además se activa su evento (cierre inmediato).
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import procesos
from app.core.config import BASE_DIR, cargar_settings, get_rutas, guardar_settings, problemas_de_puertos
from app.core.errores import ErrorValidacion
from app.models import RegistroActividad, Usuario
from app.services import auditoria, tailscale

log = logging.getLogger(__name__)

ACCION_HABILITAR = "recepcion.habilitar"
ACCION_DESHABILITAR = "recepcion.deshabilitar"
ACCION_DIRECCION = "recepcion.direccion"
RUTA_SALUD = "/recepcion/salud"
IDENTIFICACION = "sermar-recepcion"
VIGENCIA_VERIFICACION = 15      # segundos: una verificación más vieja ya no cuenta como «túnel activo»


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


# ---------------------------------------------------------------- dirección pública (nombre de Tailscale)

def direccion_guardada() -> str | None:
    """Nombre de Tailscale guardado y VÁLIDO (settings.json puede venir de un backup o editarse a mano)."""
    return tailscale.hostname_valido(cargar_settings().get("recepcion_hostname"))


def estado_direccion() -> dict:
    """Para mostrar: {'hostname', 'url'} si hay un nombre válido guardado; 'invalida' si lo guardado no sirve."""
    guardado = (cargar_settings().get("recepcion_hostname") or "")
    host = tailscale.hostname_valido(guardado)
    return {"hostname": host, "url": tailscale.url_formulario(host) if host else None,
            "invalida": bool(str(guardado).strip()) and host is None}


def verificar_direccion(db: Session, actor: Usuario, reemplazar: str | None = None) -> dict:
    """Consulta a Tailscale (solo lectura) el nombre de ESTA PC y lo compara con el guardado.
      - sin nombre guardado: guarda el detectado ('guardada');
      - igual: no cambia nada ('coincide');
      - distinto: NO lo reemplaza ('cambio', con los dos nombres) salvo que el administrador lo confirme pasando
        reemplazar = el nombre detectado ('reemplazada'). Nunca se guarda un valor que no informó Tailscale.
    Guarda el nombre Y confirma (commit) su registro de actividad. ErrorValidacion con un mensaje simple.

    settings.json y la base son dos almacenamientos distintos: NO hay una transacción que abarque a los dos. Se usa
    COMPENSACIÓN: 1) se escribe el nombre nuevo en settings.json (reemplazo atómico del archivo); 2) se registra la
    actividad y se hace commit; 3) si el registro o el commit fallan, se revierte la base y se vuelve a escribir el
    nombre anterior. Nunca se informa un éxito sin el registro confirmado. Límites: si el programa se corta (corte de
    luz, proceso terminado) entre 1 y 2, o si al compensar tampoco se puede escribir settings.json, el nombre nuevo
    queda sin registro; en el segundo caso se avisa y se deja constancia en el log. Por eso el nombre se escribe
    ANTES del commit: el caso inverso (registro confirmado de un cambio que no se guardó) no se podría deshacer, porque
    el registro de actividad no se borra."""
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede verificar la dirección pública.")
    comando, problemas = tailscale.resolver()
    if comando is None:
        raise ErrorValidacion(" ".join(problemas))
    try:
        detectado = tailscale.detectar(comando)
    except tailscale.ErrorTailscale as exc:
        raise ErrorValidacion(str(exc)) from None
    anterior = direccion_guardada()
    habia_algo = bool(str(cargar_settings().get("recepcion_hostname") or "").strip())
    if anterior == detectado:
        return {"resultado": "coincide", "hostname": detectado}
    if habia_algo and tailscale.hostname_valido(reemplazar) != detectado:
        return {"resultado": "cambio", "anterior": anterior, "detectado": detectado}
    guardar_settings({"recepcion_hostname": detectado})
    try:
        auditoria.registrar(db, accion=ACCION_DIRECCION, usuario=actor, entidad_tipo="configuracion",
                            detalle={"antes": anterior, "despues": detectado})
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            guardar_settings({"recepcion_hostname": anterior or ""})          # compensación
        except Exception:
            log.error("No se pudo volver a la dirección pública anterior después de un error al registrar el "
                      "cambio: settings.json quedó con la dirección nueva y sin registro de actividad.")
            raise ErrorValidacion(
                "No se pudo registrar el cambio y tampoco se pudo volver a la dirección anterior. La dirección "
                "guardada puede haber cambiado sin quedar registrada: vuelva a «Verificar con Tailscale».") from exc
        raise
    return {"resultado": "reemplazada" if habia_algo else "guardada", "anterior": anterior, "hostname": detectado}


# ---------------------------------------------------------------- puertos y consultas locales

def puerto_formulario() -> int:
    """Puerto del formulario. Si settings.json trae un valor inválido (editado o restaurado), el de fábrica para
    CONSULTAR; el supervisor no arranca con él (problemas_de_puertos)."""
    s = cargar_settings()
    if problemas_de_puertos(s):
        return 8001
    return int(s["recepcion_puerto"])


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
    puerto = puerto or puerto_formulario()
    r = _consultar(f"http://127.0.0.1:{puerto}{RUTA_SALUD}")
    if not r or r[0] != 200:
        return False
    try:
        return json.loads(r[1]).get("servicio") == IDENTIFICACION
    except (ValueError, AttributeError):
        return False


def _misma_identidad(a: dict | None, b: dict | None) -> bool:
    return bool(a) and bool(b) and all(a.get(k) == b.get(k) for k in ("pid", "creado", "ruta"))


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


# Windows no deja reemplazar un archivo mientras otro proceso lo tiene abierto (Python abre sin FILE_SHARE_DELETE):
# si leer_estado() (el panel, stop_recepcion.bat, las pruebas) lo está leyendo justo en ese instante, os.replace da
# WinError 5 (acceso denegado) o 32 (uso compartido). La lectura dura muy poco: se reintenta pocas veces.
_ERRORES_TRANSITORIOS = {5, 32}
_ESPERAS_REEMPLAZO = (0.05, 0.15)          # entre el 1.º y el 2.º intento, y entre el 2.º y el 3.º


def _reemplazar(temporal: Path, archivo: Path, reemplazar=os.replace, dormir=time.sleep) -> None:
    """os.replace (atómico: el archivo definitivo es el anterior o el nuevo completo, nunca uno a medias) con hasta
    3 intentos SOLO ante un bloqueo momentáneo de Windows. Nunca borra el destino para forzarlo. Cualquier otro
    error, o el bloqueo que sigue en el 3.er intento, se registra y se propaga (el temporal propio se borra)."""
    for intento in range(1, len(_ESPERAS_REEMPLAZO) + 2):
        try:
            reemplazar(temporal, archivo)
            return
        except OSError as exc:
            codigo = getattr(exc, "winerror", None)
            transitorio = isinstance(exc, PermissionError) and codigo in _ERRORES_TRANSITORIOS
            if not transitorio or intento > len(_ESPERAS_REEMPLAZO):
                log.error("No se pudo guardar el estado de la recepción digital (%s): %s, WinError %s, intento %d",
                          archivo.name, type(exc).__name__, codigo, intento)
                try:
                    temporal.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            dormir(_ESPERAS_REEMPLAZO[intento - 1])


def leer_estado() -> dict:
    try:
        datos = json.loads(_archivo_estado().read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


TEXTOS_TUNEL = {
    "activo": "Túnel activo", "abriendo": "Abriendo el túnel", "sin_conexion": "Túnel sin conexión",
    "sin_verificar": "Túnel sin verificar", "sin_tunel": "Sin túnel (prueba local)", "detenido": "Túnel detenido",
}


def estado_tunel(estado: dict, abierta: bool, hostname: str | None) -> str:
    """Estado del túnel para mostrar. «activo» SOLO si: hay una instancia abierta (mutex), su proceso de Funnel es el
    mismo que registró (PID + creación + ruta), el supervisor lo verificó hace menos de VIGENCIA_VERIFICACION
    segundos y publica el nombre guardado. Todo lo demás NO es activo (falla cerrada)."""
    if not abierta:
        return "detenido"
    if estado.get("sin_tunel"):
        return "sin_tunel"
    tunel = estado.get("tunel")
    if not isinstance(tunel, dict):
        return "abriendo" if estado.get("fase") == "iniciando" else "detenido"
    proceso = tunel.get("proceso")
    if not isinstance(proceso, dict) or not _misma_identidad(procesos.identidad(proceso.get("pid")), proceso):
        return "detenido"
    fase = tunel.get("estado")
    if fase == "abriendo":
        return "abriendo"
    if fase == "sin_conexion":
        return "sin_conexion"
    verificado = tunel.get("verificado")
    if fase == "activo" and hostname and tunel.get("hostname") == hostname and \
            isinstance(verificado, (int, float)) and not isinstance(verificado, bool) and \
            0 <= time.time() - verificado <= VIGENCIA_VERIFICACION:
        return "activo"
    return "sin_verificar"


def estado_procesos() -> dict:
    """Para la pantalla de SERMAR. No ejecuta Tailscale: usa lo que verificó el supervisor de la instancia abierta
    (si no hay instancia abierta, no se cree a nadie)."""
    puerto = puerto_formulario()
    abierta = procesos.instancia_abierta(nombre_instancia())
    estado = leer_estado() if abierta else {}
    direccion = estado_direccion()
    tunel = estado_tunel(estado, abierta, direccion["hostname"])
    return {"servidor": servidor_funcionando(puerto), "tunel": tunel, "tunel_texto": TEXTOS_TUNEL[tunel],
            "supervisor": abierta, "fase": estado.get("fase"), "puerto": puerto, "desde": estado.get("inicio"),
            "sin_tunel": bool(estado.get("sin_tunel")), "problemas_puertos": problemas_de_puertos(cargar_settings()),
            "direccion": direccion}


def _puerto_libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", puerto))
            return True
        except OSError:
            return False


# ---------------------------------------------------------------- supervisor (run_recepcion.bat)

def comando_servidor(puerto: int) -> list[str]:
    """Solo en esta PC (127.0.0.1) y sin que Uvicorn crea en cabeceras de proxy (--no-proxy-headers): la IP del
    visitante la decide api/recepcion_publica._ip con reglas propias."""
    return [sys.executable, "-m", "uvicorn", "app.main:crear_app_publica", "--factory", "--host", "127.0.0.1",
            "--port", str(int(puerto)), "--no-server-header", "--no-proxy-headers", "--log-level", "warning"]


class Supervisor:
    """Abre el servidor público y Funnel, los vigila y los cierra en orden. Una sola instancia (mutex).

    Los parámetros con guion bajo existen SOLO para las pruebas automáticas (tests/ayudantes/supervisor_prueba.py):
    no se pueden activar desde la línea de comandos, settings.json ni un backup."""
    ESPERA_CIERRE = 8          # segundos de cierre ordenado de cada hijo antes de forzar
    ESPERA_FUNNEL = 30         # segundos para que Tailscale confirme la publicación
    CADA_VERIFICACION = 2      # segundos entre verificaciones de la publicación
    CADA_IDENTIDAD = 10        # segundos entre verificaciones de la identidad de la PC
    FALLAS_TOLERADAS = 3       # consultas seguidas sin respuesta de Tailscale antes de cerrar

    def __init__(self, sin_tunel: bool = False, salida=print, *, _tailscale_prueba: list[str] | None = None,
                 _demora_arranque: float = 0, _ignorar_cierre: bool = False, _punto=None):
        self.sin_tunel, self.salida = sin_tunel, salida
        self._tailscale_prueba, self._demora, self._ignorar_cierre = _tailscale_prueba, _demora_arranque, _ignorar_cierre
        self._punto = _punto or (lambda nombre: None)          # pausas reproducibles, solo pruebas
        self._lanzado: int | None = None                       # cuándo se lanzó este programa (FILETIME)
        self.servidor: subprocess.Popen | None = None
        self.tunel: subprocess.Popen | None = None
        self.instancia: procesos.Instancia | None = None
        self.token = secrets.token_hex(16)
        self._detener = False
        self._ultimo = None
        self._estado: dict = {}
        self._ident_tunel: dict | None = None
        self._plan: dict | None = None
        self._sesion: str | None = None                        # sesión de Funnel verificada (la de SERMAR)
        self._tunel_estado = "abriendo"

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
        _reemplazar(temporal, archivo)

    def _borrar_estado_propio(self) -> None:
        if leer_estado().get("token") == self.token:
            _archivo_estado().unlink(missing_ok=True)

    def _estado_tunel(self, estado: str) -> None:
        self._tunel_estado = estado
        self._guardar_estado(tunel={"proceso": self._ident_tunel, "estado": estado,
                                    "hostname": (self._plan or {}).get("hostname"),
                                    "verificado": time.time() if estado == "activo" else None})

    # -- comprobaciones previas: si algo falla no se inicia nada
    def _comando_tailscale(self) -> tuple[list[str] | None, str | None, list[str]]:
        """-> (comando, ejecutable que tiene que quedar corriendo, problemas)."""
        if self._tailscale_prueba is not None:
            return list(self._tailscale_prueba), os.path.normcase(os.path.abspath(self._tailscale_prueba[0])), []
        comando, problemas = tailscale.resolver()
        if comando is None:
            return None, None, problemas
        return comando, os.path.normcase(os.path.abspath(comando[0])), []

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
        puerto = int(ajustes["recepcion_puerto"])
        plan["puerto"] = puerto
        if not _puerto_libre(puerto):
            problemas.append(f"El puerto {puerto} está ocupado (¿quedó abierto otro programa?).")
        if self.sin_tunel:
            return problemas, plan
        comando, exe, errores = self._comando_tailscale()
        if comando is None:
            return problemas + errores, plan
        try:
            detectado = tailscale.detectar(comando)
        except tailscale.ErrorTailscale as exc:
            return problemas + [str(exc)], plan
        guardado = direccion_guardada()
        if guardado is None:
            problemas.append("Todavía no se verificó la dirección pública de esta PC. En SERMAR: Recepciones → "
                             "Recepción digital → «Verificar con Tailscale».")
        elif guardado != detectado:
            problemas.append(f"La identidad de Tailscale de esta PC cambió: ahora es {detectado} y la dirección "
                             f"guardada para el QR es {guardado}. No se reemplaza sola: verifíquela en SERMAR "
                             "(Recepciones → Recepción digital).")
        problema = self._sin_configuracion_previa(comando)
        if problema:
            problemas.append(problema)
        plan.update(hostname=detectado, comando=comando, exe=exe)
        return problemas, plan

    @staticmethod
    def _sin_configuracion_previa(comando: list[str]) -> str | None:
        """None si en la PC no hay ninguna configuración de Serve/Funnel. Si hay una, NO se toca."""
        try:
            datos = tailscale.consultar(comando, "funnel", "status", "--json")
        except tailscale.ErrorTailscale as exc:
            return f"No se pudo verificar la configuración de Funnel: {exc}"
        if not tailscale.respuesta_verificable(datos):
            return ("No se pudo verificar la configuración de Funnel: Tailscale dio una respuesta que no se puede "
                    "verificar.")
        if not tailscale.sin_configuracion(datos):
            return ("Ya hay una configuración de Tailscale Serve o Funnel en esta PC (por ejemplo, un «tailscale "
                    "funnel» abierto en otra ventana). SERMAR no la modifica ni la cierra: ciérrela usted y vuelva a "
                    "intentar. Para verla: tailscale funnel status.")
        return None

    def _lanzar(self, comando: list[str], env: dict | None = None, **opciones) -> subprocess.Popen:
        return subprocess.Popen(comando, cwd=str(BASE_DIR), env=env if env is not None else os.environ.copy(),
                                **procesos.opciones_de_hijo(), **opciones)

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
            self._guardar_estado(fase="cerrando", tunel=None)       # el panel deja de mostrarlo activo YA
            self._cerrar_hijos()
            confirmada = self._confirmar_publicacion_cerrada()
            self._borrar_estado_propio()
            self.instancia.liberar()
            if confirmada:
                self._decir("Recepción digital cerrada: servidor público y túnel detenidos.")
            else:
                self._decir("Recepción digital cerrada: servidor público y programa del túnel detenidos, pero "
                            "Tailscale no confirmó que la publicación haya terminado (vea el aviso anterior).")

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
        puerto = plan["puerto"]
        self._decir(f"Iniciando el servidor público en 127.0.0.1:{puerto} (solo esta PC)...")
        # Con túnel el formulario solo se usa por HTTPS: la cookie de sesión del público va con «Secure».
        entorno = {**os.environ, "SERMAR_RECEPCION_HTTPS": "0" if self.sin_tunel else "1"}
        self.servidor = self._lanzar(comando_servidor(puerto), env=entorno)
        self._guardar_estado(servidor=procesos.identidad(self.servidor.pid), puerto=puerto)
        if not self._esperar(lambda: servidor_funcionando(puerto) or self.servidor.poll() is not None, 40):
            if self._cierre_pedido():
                self._decir("Se pidió cerrar durante el arranque.")
                return 0
        if self.servidor.poll() is not None or not servidor_funcionando(puerto):
            self._decir("NO SE INICIÓ: el servidor público no respondió.")
            return 3
        self._plan = plan
        if not self.sin_tunel:
            error = self._abrir_tunel(plan)
            if error is not None:
                return error
        self._guardar_estado(fase="funcionando")
        self._decir("Listo. Para cerrar: Ctrl+C en esta ventana o stop_recepcion.bat.")
        return self._vigilar(plan)

    def _abrir_tunel(self, plan: dict) -> int | None:
        self._punto("antes_tunel")
        if self._cierre_pedido():
            self._decir("Se pidió cerrar durante el arranque: no se abrió el túnel.")
            return 0
        problema = self._sin_configuracion_previa(plan["comando"])     # otra vez, justo antes de lanzar
        if problema:
            self._decir(f"NO SE ABRIÓ EL TÚNEL: {problema}")
            return 7
        self._decir("Abriendo la publicación en Internet con Tailscale Funnel (solo el formulario)...")
        self.tunel = self._lanzar(tailscale.comando_funnel(plan["comando"], plan["puerto"]), env=tailscale.entorno(),
                                  stdin=subprocess.DEVNULL)
        ident = procesos.identidad(self.tunel.pid)
        if ident is None or ident["ruta"] != plan["exe"]:
            self._decir("NO SE ABRIÓ EL TÚNEL: el programa que quedó corriendo no es el Tailscale verificado.")
            return 6
        self._ident_tunel = ident
        self._estado_tunel("abriendo")
        limite, fallas = time.monotonic() + self.ESPERA_FUNNEL, 0
        while True:
            if self._cierre_pedido():
                self._decir("Se pidió cerrar durante el arranque.")
                return 0
            if self.tunel.poll() is not None:
                self._decir("NO SE ABRIÓ EL TÚNEL: Tailscale Funnel se cerró al iniciar (revise que Tailscale esté "
                            "conectado y que Funnel esté permitido para esta PC).")
                return 5
            try:
                datos = tailscale.consultar(plan["comando"], "funnel", "status", "--json")
                fallas, respondio = 0, True
            except tailscale.ErrorTailscale as exc:
                fallas, respondio = fallas + 1, False
                if fallas >= self.FALLAS_TOLERADAS:
                    self._decir(f"SE CERRÓ EL TÚNEL: no se pudo verificar la publicación ({exc}).")
                    return 6
            # Una respuesta «null» no es «todavía sin configuración»: no se puede verificar y cierra (sesion_sermar).
            if respondio and not tailscale.sin_configuracion(datos):
                sesion, problema = tailscale.sesion_sermar(datos, plan["hostname"], plan["puerto"])
                if sesion is None:
                    self._decir(f"SE CERRÓ EL TÚNEL: {problema}.")
                    return 6
                self._sesion = sesion
                break
            if time.monotonic() >= limite:
                self._decir("SE CERRÓ EL TÚNEL: Tailscale no confirmó la publicación a tiempo.")
                return 6
            time.sleep(0.25)
        self._estado_tunel("activo")
        self._decir(f"Publicado en Internet (verificado): {tailscale.url_formulario(plan['hostname'])}")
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

    def _verificar_publicacion(self, plan: dict, fallas: int, revisar_identidad: bool) -> tuple[int | None, int]:
        """Una vuelta de verificación del túnel -> (código para cerrar o None, fallas seguidas)."""
        try:
            datos = tailscale.consultar(plan["comando"], "funnel", "status", "--json")
        except tailscale.ErrorTailscale as exc:
            fallas += 1
            self._estado_tunel("sin_verificar")
            if fallas >= self.FALLAS_TOLERADAS:
                self._decir(f"SE CERRÓ EL TÚNEL: no se puede verificar la publicación ({exc}).")
                return 6, fallas
            return None, fallas
        sesion, problema = tailscale.sesion_sermar(datos, plan["hostname"], plan["puerto"], self._sesion)
        if sesion is None:
            self._decir(f"SE CERRÓ EL TÚNEL: {problema}.")
            return 6, 0
        estado = "activo"
        if revisar_identidad:
            try:
                if tailscale.detectar(plan["comando"]) != plan["hostname"]:
                    self._decir("SE CERRÓ EL TÚNEL: cambió la identidad de Tailscale de esta PC.")
                    return 6, 0
            except tailscale.ErrorTailscale:
                estado = "sin_conexion"                 # desconectado: no figura activo, pero no se cierra
        elif self._tunel_estado == "sin_conexion":
            estado = "sin_conexion"
        self._estado_tunel(estado)
        return None, 0

    def _vigilar(self, plan: dict) -> int:
        vuelta, fallas, puerto = 0, 0, plan["puerto"]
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
            if self.tunel is not None and vuelta % self.CADA_VERIFICACION == 0:
                codigo, fallas = self._verificar_publicacion(
                    plan, fallas, vuelta % self.CADA_IDENTIDAD == 0 and vuelta > 0)
                if codigo is not None:
                    return codigo
            if vuelta % 3 == 0:
                self._informar(puerto)
            if vuelta % 30 == 0:
                try:
                    os.utime(_archivo_estado())          # que la limpieza de data/tmp no lo borre
                except OSError:
                    pass
            vuelta += 1
            time.sleep(1)

    def _informar(self, puerto: int) -> None:
        tunel = None if self.sin_tunel else self._tunel_estado
        actual = (servidor_funcionando(puerto), tunel, habilitada())
        if actual == self._ultimo:
            return
        self._ultimo = actual
        servidor, tunel, admin = actual
        textos = {"activo": "ACTIVO y verificado (publica solo el formulario)", "abriendo": "abriendo",
                  "sin_conexion": "SIN CONEXIÓN (Tailscale desconectado)", "sin_verificar": "SIN VERIFICAR",
                  None: "no se usa (solo prueba local)"}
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

    def _confirmar_publicacion_cerrada(self) -> bool:
        """Después de cerrar Funnel: Tailscale tiene que dejar de mostrar la sesión de SERMAR. True solo si una
        respuesta VERIFICABLE lo confirma (estado «cerrada»). Mientras la respuesta no se pueda verificar (null, otro
        formato, Tailscale que no contesta) se sigue consultando hasta el límite. No se toca nada (nunca reset): si al
        final la sesión figura, se avisa que sigue; si lo último no se pudo verificar, se avisa SOLO que no se pudo
        confirmar el cierre (sin afirmar que sigue publicada)."""
        if self._sesion is None or not self._plan:
            return True                                          # no se abrió ninguna publicación
        limite = time.monotonic() + 8
        ultimo = tailscale.NO_VERIFICABLE
        while time.monotonic() < limite:
            try:
                ultimo = tailscale.estado_sesion(
                    tailscale.consultar(self._plan["comando"], "funnel", "status", "--json"), self._sesion)
            except tailscale.ErrorTailscale:
                ultimo = tailscale.NO_VERIFICABLE
            if ultimo == tailscale.SESION_CERRADA:
                return True
            time.sleep(0.5)
        if ultimo == tailscale.SESION_PRESENTE:
            self._decir("ATENCIÓN: Tailscale todavía muestra la publicación de SERMAR. Revise con «tailscale funnel "
                        "status» (SERMAR no modifica la configuración de Tailscale).")
        else:
            self._decir("ATENCIÓN: No se pudo confirmar que la publicación de SERMAR esté cerrada (Tailscale no respondió o "
                        "su respuesta no se puede verificar). Revise con «tailscale funnel status» (SERMAR no "
                        "modifica la configuración de Tailscale).")
        return False


# ---------------------------------------------------------------- detener (stop_recepcion.bat)

def _quitar_estado_viejo(base: str) -> bool:
    """Con el arbitraje tomado: si no hay instancia, el archivo de estado es de una que ya no existe."""
    if procesos.instancia_abierta(base) or not _archivo_estado().exists():
        return False
    _archivo_estado().unlink(missing_ok=True)
    return True


def detener(salida=print, espera: float = 30) -> int:
    """Pide el cierre al supervisor PROPIETARIO, que cierra a sus hijos (Funnel primero). Si no responde, termina su
    grupo de procesos (solo los suyos). Nunca cierra procesos por PID ni por lo que diga el archivo de estado, y no
    toca la configuración de Tailscale. Protocolo frente a un arranque simultáneo: ver el comienzo de este módulo.
    -> 0 si quedó todo cerrado."""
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
    puerto = puerto_formulario()
    limite = time.monotonic() + 10
    while time.monotonic() < limite and servidor_funcionando(puerto):
        time.sleep(0.5)
    if servidor_funcionando(puerto):
        salida("ATENCIÓN: algo sigue respondiendo en el puerto del formulario.")
        return 1
    salida("Listo: el formulario público y el túnel están cerrados.")
    return 0


def ip_valida(valor: str | None) -> str | None:
    try:
        return str(ipaddress.ip_address((valor or "").strip()))
    except ValueError:
        return None
