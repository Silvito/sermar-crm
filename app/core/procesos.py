"""Procesos de Windows sin dependencias, para la recepción digital.

Identidad y cierre SIN usar PID (un PID se recicla: no identifica a nadie):
  - Mutex con nombre «Local\\SERMAR-Recepcion-<id>-instancia»: lo toma el supervisor al empezar y lo conserva hasta
    terminar. Garantiza una sola instancia (exclusión mutua real) y dice si hay una abierta. Si el supervisor
    muere, Windows lo libera solo («abandonado»).
  - Evento con nombre «...-detener»: stop_recepcion.bat lo activa; el supervisor propietario lo ve y cierra él mismo
    a sus hijos, en orden. Funciona también durante el arranque.
  - Mutex con nombre «...-arbitraje»: lo toman, por un instante, el supervisor (mientras crea la instancia y escribe
    su estado) y stop_recepcion.bat (mientras decide si hay instancia, deja su pedido de cierre y, si corresponde,
    limpia un estado viejo). Así esas operaciones nunca se intercalan (ver servicio_recepcion.detener).
  - Job Object con nombre «...-grupo», con KILL_ON_JOB_CLOSE: el supervisor se mete adentro antes de lanzar nada,
    así que todo lo que lance (incluido el intérprete real detrás del lanzador python.exe del .venv) queda en el
    grupo. Si el supervisor termina de cualquier forma, Windows cierra el grupo entero. El cierre forzado de último
    recurso es TerminateJobObject: solo alcanza a los procesos de ESE grupo, nunca a uno ajeno.
Si al crear la instancia el evento o el grupo todavía existen (un stop_recepcion.bat los tiene abiertos un instante,
o el supervisor anterior está terminando) se reintenta unos segundos: un evento viejo NUNCA se adopta (podría estar
activado y cerraría la instancia nueva); si siguen existiendo, no se arranca.
Los objetos son del espacio «Local\\» (la sesión del usuario) y usan la seguridad por defecto del creador: los puede
abrir ese usuario, SYSTEM y los administradores.

Solo Windows: en otro sistema la recepción digital no se inicia (las pruebas de procesos se omiten).
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

ES_WINDOWS = sys.platform == "win32"

if ES_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _H = wintypes.HANDLE
    for _nombre, _res, _args in (
        ("OpenProcess", _H, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)),
        ("CloseHandle", wintypes.BOOL, (_H,)),
        ("GetExitCodeProcess", wintypes.BOOL, (_H, ctypes.POINTER(wintypes.DWORD))),
        ("QueryFullProcessImageNameW", wintypes.BOOL, (_H, wintypes.DWORD, wintypes.LPWSTR,
                                                       ctypes.POINTER(wintypes.DWORD))),
        ("GetProcessTimes", wintypes.BOOL, (_H,) + (ctypes.POINTER(wintypes.FILETIME),) * 4),
        ("CreateMutexW", _H, (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)),
        ("OpenMutexW", _H, (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)),
        ("ReleaseMutex", wintypes.BOOL, (_H,)),
        ("CreateEventW", _H, (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)),
        ("OpenEventW", _H, (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)),
        ("SetEvent", wintypes.BOOL, (_H,)),
        ("WaitForSingleObject", wintypes.DWORD, (_H, wintypes.DWORD)),
        ("CreateJobObjectW", _H, (wintypes.LPVOID, wintypes.LPCWSTR)),
        ("OpenJobObjectW", _H, (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)),
        ("SetInformationJobObject", wintypes.BOOL, (_H, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)),
        ("AssignProcessToJobObject", wintypes.BOOL, (_H, _H)),
        ("TerminateJobObject", wintypes.BOOL, (_H, wintypes.UINT)),
        ("GetCurrentProcess", _H, ()),
        ("GetSystemTimePreciseAsFileTime", None, (ctypes.POINTER(wintypes.FILETIME),)),
    ):
        _f = getattr(_k32, _nombre)
        _f.restype, _f.argtypes = _res, _args

    _CONSULTAR = 0x1000                 # PROCESS_QUERY_LIMITED_INFORMATION
    _SINCRONIZAR = 0x00100000           # SYNCHRONIZE
    _MODIFICAR_EVENTO = 0x0002          # EVENT_MODIFY_STATE
    _TERMINAR_GRUPO = 0x0008            # JOB_OBJECT_TERMINATE
    _YA_EXISTE = 183                    # ERROR_ALREADY_EXISTS
    _SIGUE_ACTIVO = 259                 # STILL_ACTIVE
    _ESPERA_OK, _ESPERA_ABANDONADO, _ESPERA_VENCIDA = 0x0, 0x80, 0x102

    class _BASICO(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                    "OtherOperationCount", "ReadTransferCount",
                                                    "WriteTransferCount", "OtherTransferCount")]

    class _EXTENDIDO(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BASICO), ("IoInfo", _IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]


# ---------------------------------------------------------------- información de un proceso (solo para mostrar)

def vivo(pid: int | None) -> bool:
    if not pid or not ES_WINDOWS:
        return False
    h = _k32.OpenProcess(_CONSULTAR, False, int(pid))
    if not h:
        return False
    try:
        codigo = wintypes.DWORD()
        return bool(_k32.GetExitCodeProcess(h, ctypes.byref(codigo))) and codigo.value == _SIGUE_ACTIVO
    finally:
        _k32.CloseHandle(h)


def identidad(pid: int | None) -> dict | None:
    """{pid, ruta completa del ejecutable, momento de creación} de un proceso vivo. El par (pid, creación) identifica
    a UN proceso: si el PID se recicla, la creación es otra."""
    if not pid or not ES_WINDOWS:
        return None
    h = _k32.OpenProcess(_CONSULTAR, False, int(pid))
    if not h:
        return None
    try:
        largo = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(32768)
        if not _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(largo)):
            return None
        t = [wintypes.FILETIME() for _ in range(4)]
        if not _k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
            return None
        creado = (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
        return {"pid": int(pid), "ruta": os.path.normcase(os.path.abspath(buf.value)), "creado": creado}
    finally:
        _k32.CloseHandle(h)


def propietario_puerto(puerto: int) -> int | None:
    """PID del proceso que ESCUCHA en 127.0.0.1:puerto (IPv4), según la tabla TCP de Windows. None si nadie."""
    if not ES_WINDOWS:
        return None
    ip = ctypes.WinDLL("iphlpapi")

    class _FILA(ctypes.Structure):
        _fields_ = [("estado", wintypes.DWORD), ("dir_local", wintypes.DWORD), ("puerto_local", wintypes.DWORD),
                    ("dir_remota", wintypes.DWORD), ("puerto_remoto", wintypes.DWORD), ("pid", wintypes.DWORD)]
    tamanio = wintypes.DWORD(0)
    ip.GetExtendedTcpTable(None, ctypes.byref(tamanio), False, 2, 3, 0)    # AF_INET, TCP_TABLE_OWNER_PID_LISTENER
    for _ in range(3):
        buf = ctypes.create_string_buffer(tamanio.value + 4096)
        tamanio = wintypes.DWORD(ctypes.sizeof(buf))
        if ip.GetExtendedTcpTable(buf, ctypes.byref(tamanio), False, 2, 3, 0) == 0:
            break
    else:
        return None
    cantidad = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0]
    filas = ctypes.cast(ctypes.addressof(buf) + ctypes.sizeof(wintypes.DWORD), ctypes.POINTER(_FILA))
    for i in range(cantidad):
        f = filas[i]
        p = ((f.puerto_local & 0xFF) << 8) | ((f.puerto_local >> 8) & 0xFF)            # orden de red
        if p == int(puerto) and f.dir_local in (0x0100007F, 0):                       # 127.0.0.1 o todas
            return int(f.pid)
    return None


def ahora() -> int:
    """Hora actual de Windows en el MISMO formato que la creación de un proceso (FILETIME: 100 ns desde 1601, UTC)."""
    t = wintypes.FILETIME()
    _k32.GetSystemTimePreciseAsFileTime(ctypes.byref(t))
    return (t.dwHighDateTime << 32) | t.dwLowDateTime


def momento_de_inicio() -> int:
    """Cuándo se lanzó este programa (FILETIME). Con el python.exe del .venv, que es un lanzador que crea al
    intérprete real como hijo, se toma la creación del LANZADOR (lo que abrió run_recepcion.bat). El padre se acepta
    solo si corre el python.exe del .venv y fue creado antes que este proceso (un PID reciclado sería posterior)."""
    propia = identidad(os.getpid())
    if propia is None:
        raise OSError("No se pudo leer la información de este proceso")
    padre = identidad(os.getppid())
    lanzador = os.path.normcase(os.path.abspath(sys.executable))
    if padre and padre["ruta"] == lanzador != propia["ruta"] and padre["creado"] <= propia["creado"]:
        return padre["creado"]
    return propia["creado"]


# ---------------------------------------------------------------- objetos con nombre de la instancia

def _nombres(base: str) -> tuple[str, str, str]:
    return f"Local\\{base}-instancia", f"Local\\{base}-detener", f"Local\\{base}-grupo"


class Arbitraje:
    """Exclusión mutua breve entre el arranque del supervisor y stop_recepcion.bat (with Arbitraje(base): ...).
    TimeoutError si no se obtiene a tiempo. Si quien la tenía murió, Windows la entrega igual («abandonada»)."""

    def __init__(self, base: str, segundos: float = 30):
        self.nombre, self.segundos, self._h = f"Local\\{base}-arbitraje", segundos, None

    def __enter__(self):
        if not ES_WINDOWS:
            raise OSError("La recepción digital solo funciona en Windows")
        h = _k32.CreateMutexW(None, False, self.nombre)
        if not h:
            raise OSError("No se pudo crear el control de arranque y cierre de la recepción digital")
        if _k32.WaitForSingleObject(h, int(self.segundos * 1000)) not in (_ESPERA_OK, _ESPERA_ABANDONADO):
            _k32.CloseHandle(h)
            raise TimeoutError("Otra ventana de la recepción digital está iniciando o cerrando; intente de nuevo.")
        self._h = h
        return self

    def __exit__(self, *_):
        _k32.ReleaseMutex(self._h)
        _k32.CloseHandle(self._h)
        self._h = None


class Instancia:
    """Lo que posee el supervisor mientras está abierto: mutex (una sola instancia), evento de cierre y grupo de
    procesos. crear() devuelve False si otra instancia ya los tiene (y entonces no se toca nada)."""

    def __init__(self, base: str):
        self.base = base
        self._mutex = self._evento = self._grupo = None

    def crear(self, punto=None, reintentar: float = 5) -> bool:
        """punto: SOLO para las pruebas (pausa reproducible mientras se prepara el grupo de procesos)."""
        if not ES_WINDOWS:
            raise OSError("La recepción digital solo funciona en Windows")
        nombre_mutex, nombre_evento, nombre_grupo = _nombres(self.base)
        limite = time.monotonic() + reintentar
        while True:
            mutex = _k32.CreateMutexW(None, True, nombre_mutex)
            if not mutex:
                raise OSError("No se pudo crear el bloqueo de la recepción digital")
            if ctypes.get_last_error() == _YA_EXISTE:
                _k32.CloseHandle(mutex)                 # la tiene otra instancia: no somos dueños de nada
                return False
            evento = _k32.CreateEventW(None, True, False, nombre_evento)
            existia_evento = ctypes.get_last_error() == _YA_EXISTE
            if punto is not None:
                punto("grupo")
                punto = None
            grupo = _k32.CreateJobObjectW(None, nombre_grupo)
            existia_grupo = ctypes.get_last_error() == _YA_EXISTE
            if evento and grupo and not existia_evento and not existia_grupo:
                break
            for h in (evento, grupo):
                if h:
                    _k32.CloseHandle(h)
            _k32.ReleaseMutex(mutex)
            _k32.CloseHandle(mutex)
            if not evento or not grupo or time.monotonic() >= limite:
                raise OSError("Los controles de la recepción digital ya existen (otra instancia o un programa "
                              "ajeno). Reinicie la sesión de Windows si persiste.")
            time.sleep(0.2)                             # quedan de un cierre que está terminando: reintentar
        info = _EXTENDIDO()
        info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not _k32.SetInformationJobObject(grupo, 9, ctypes.byref(info), ctypes.sizeof(info)) or \
                not _k32.AssignProcessToJobObject(grupo, _k32.GetCurrentProcess()):
            # Este proceso NO quedó en el grupo: se puede cerrar todo sin riesgo y los nombres quedan libres.
            for h in (grupo, evento):
                _k32.CloseHandle(h)
            _k32.ReleaseMutex(mutex)
            _k32.CloseHandle(mutex)
            raise OSError("No se pudo preparar el grupo de procesos de Windows")
        self._mutex, self._evento, self._grupo = mutex, evento, grupo
        return True

    def cierre_pedido(self) -> bool:
        return bool(self._evento) and _k32.WaitForSingleObject(self._evento, 0) == _ESPERA_OK

    def liberar(self) -> None:
        """Al final (hijos ya cerrados). El grupo NO se cierra a mano: cerrarlo terminaría este mismo proceso;
        se cierra solo al salir."""
        if self._evento:
            _k32.CloseHandle(self._evento)
            self._evento = None
        if self._mutex:
            _k32.ReleaseMutex(self._mutex)
            _k32.CloseHandle(self._mutex)
            self._mutex = None


def instancia_abierta(base: str) -> bool:
    if not ES_WINDOWS:
        return False
    h = _k32.OpenMutexW(_SINCRONIZAR, False, _nombres(base)[0])
    if h:
        _k32.CloseHandle(h)
    return bool(h)


def pedir_cierre_instancia(base: str) -> bool:
    """Activa el evento de cierre del supervisor propietario. False si no hay ninguno."""
    if not ES_WINDOWS:
        return False
    h = _k32.OpenEventW(_MODIFICAR_EVENTO, False, _nombres(base)[1])
    if not h:
        return False
    try:
        return bool(_k32.SetEvent(h))
    finally:
        _k32.CloseHandle(h)


def esperar_fin_instancia(base: str, segundos: float) -> bool:
    """True cuando el supervisor terminó (liberó o abandonó el mutex). No toca ningún proceso."""
    if not ES_WINDOWS:
        return True
    h = _k32.OpenMutexW(_SINCRONIZAR, False, _nombres(base)[0])
    if not h:
        return True
    try:
        r = _k32.WaitForSingleObject(h, int(segundos * 1000))
        if r in (_ESPERA_OK, _ESPERA_ABANDONADO):
            _k32.ReleaseMutex(h)
            return True
        return False
    finally:
        _k32.CloseHandle(h)


def terminar_grupo_instancia(base: str) -> bool:
    """Último recurso: termina el grupo de procesos de la instancia (el supervisor y SUS hijos; nadie más)."""
    if not ES_WINDOWS:
        return False
    h = _k32.OpenJobObjectW(_TERMINAR_GRUPO, False, _nombres(base)[2])
    if not h:
        return False
    try:
        return bool(_k32.TerminateJobObject(h, 1))
    finally:
        _k32.CloseHandle(h)


# ---------------------------------------------------------------- hijos del supervisor

def opciones_de_hijo() -> dict:
    """Popen: grupo de consola propio (así Ctrl+C lo maneja solo el supervisor, que cierra en orden)."""
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if ES_WINDOWS else {"start_new_session": True}


def pedir_cierre(proceso: subprocess.Popen) -> None:
    """Cierre ordenado de un hijo propio: Ctrl+Break (Uvicorn y cloudflared lo atienden)."""
    import signal
    try:
        proceso.send_signal(signal.CTRL_BREAK_EVENT if ES_WINDOWS else signal.SIGINT)
    except (OSError, ValueError):
        pass


def terminar_hijo(proceso: subprocess.Popen) -> None:
    """Cierre forzado de un hijo PROPIO y sus descendientes. Seguro frente al reciclaje de PID: mientras el objeto
    Popen no recogió la salida, conserva abierto el proceso y Windows no puede reutilizar ese PID."""
    if proceso.poll() is not None:
        return
    if ES_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proceso.pid), "/T", "/F"], capture_output=True, check=False)
    else:
        proceso.kill()
