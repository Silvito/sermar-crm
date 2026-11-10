"""Backup, verificación y restauración.

- La base se copia con la API de respaldo de SQLite (sqlite3.Connection.backup): da una
  foto CONSISTENTE aunque la base esté en uso. Nunca se copia el archivo .db "en caliente".
- El ZIP contiene: database/sermar.db, uploads/**, config/settings.json y manifest.json
  (con SHA-256 de cada archivo). NO incluye la clave de sesiones (secret.key).
- Destinos: carpeta local (data/backups) y, si está configurada y disponible, una carpeta
  externa (pendrive / disco USB). Si no hay unidad externa se avisa que quedó solo en la notebook.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sqlite3
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from app.core.config import APP_VERSION, cargar_settings, get_rutas
from app.core.db import reset_engine
from app.core.errores import ErrorBackup
from app.core.migraciones import revisiones_conocidas, upgrade_to_head

FORMATO_BACKUP = 1
PREFIJOS = {
    "manual": "sermar_backup",
    "auto": "sermar_auto",
    "prerestore": "sermar_prerestore",      # red de seguridad antes de restaurar
    "premigracion": "sermar_premigracion",  # red de seguridad antes de migrar el esquema
    "preimportacion": "sermar_preimportacion",  # red de seguridad antes de importar el Excel
}
_TIPO_POR_PREFIJO = {v: k for k, v in PREFIJOS.items()}
_CHUNK = 1024 * 1024


# ----------------------------------------------------------------- utilidades

def _sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(_CHUNK), b""):
            h.update(bloque)
    return h.hexdigest()


def _integridad_ok(ruta_db: Path) -> tuple[bool, str]:
    con = sqlite3.connect(str(ruta_db))
    try:
        resultado = con.execute("PRAGMA integrity_check").fetchall()
    except sqlite3.DatabaseError as exc:
        return False, str(exc)
    finally:
        con.close()
    ok = len(resultado) == 1 and resultado[0][0] == "ok"
    return ok, "; ".join(str(r[0]) for r in resultado[:3])


def _nombre_seguro(nombre: str) -> bool:
    p = PurePosixPath(nombre)
    return not (p.is_absolute() or ".." in p.parts or "\\" in nombre or ":" in nombre)


@dataclass
class InfoBackup:
    nombre: str
    ruta: Path
    ubicacion: str          # "local" | "externo"
    tipo: str
    bytes: int
    fecha: datetime


@dataclass
class EstadoExterno:
    configurado: bool
    disponible: bool
    ruta: Path | None
    mensaje: str | None


@dataclass
class ResultadoBackup:
    archivo_local: Path
    archivo_externo: Path | None
    externo: EstadoExterno
    advertencias: list[str] = field(default_factory=list)

    @property
    def solo_local(self) -> bool:
        return self.archivo_externo is None


@dataclass
class ResultadoVerificacion:
    ok: bool
    errores: list[str]
    manifest: dict | None = None


@dataclass
class ResultadoRestauracion:
    backup_seguridad: ResultadoBackup | None
    revision: str | None
    archivos: int


# ----------------------------------------------------------------- destino externo

def estado_destino_externo() -> EstadoExterno:
    valor = (cargar_settings().get("backup_dir_externo") or "").strip()
    if not valor:
        return EstadoExterno(False, False, None,
                             "No hay carpeta externa configurada: el backup queda solamente en la notebook.")
    ruta = Path(valor)
    if not ruta.exists():
        # Solo se crea la carpeta final si su unidad/carpeta madre existe (pendrive conectado).
        try:
            if ruta.parent.exists():
                ruta.mkdir()
        except OSError:
            pass
    if ruta.is_dir() and os.access(ruta, os.W_OK):
        return EstadoExterno(True, True, ruta, None)
    return EstadoExterno(True, False, ruta,
                         f"No se encontró la unidad o carpeta externa ({ruta}). "
                         "Conecte el pendrive/disco: el backup quedó solamente en la notebook.")


# ----------------------------------------------------------------- listado

def _info(ruta: Path, ubicacion: str) -> InfoBackup | None:
    if ruta.suffix != ".zip":
        return None
    prefijo = next((p for p in _TIPO_POR_PREFIJO if ruta.name.startswith(p + "_")), None)
    if prefijo is None:
        return None
    st = ruta.stat()
    return InfoBackup(ruta.name, ruta, ubicacion, _TIPO_POR_PREFIJO[prefijo], st.st_size,
                      datetime.fromtimestamp(st.st_mtime))


def listar_backups() -> list[InfoBackup]:
    rutas = get_rutas()
    items: list[InfoBackup] = []
    carpetas = [(rutas.backups, "local")]
    externo = estado_destino_externo()
    if externo.disponible and externo.ruta:
        carpetas.append((externo.ruta, "externo"))
    for carpeta, ubicacion in carpetas:
        if carpeta.is_dir():
            for archivo in carpeta.iterdir():
                info = _info(archivo, ubicacion)
                if info:
                    items.append(info)
    return sorted(items, key=lambda i: i.fecha, reverse=True)


def fecha_ultimo_backup() -> datetime | None:
    locales = [i for i in listar_backups() if i.ubicacion == "local" and i.tipo in ("manual", "auto")]
    return locales[0].fecha if locales else None


def resolver_backup_por_nombre(nombre: str) -> Path:
    """Busca un backup conocido por nombre (local o externo). Impide rutas arbitrarias."""
    if "/" in nombre or "\\" in nombre:
        raise ErrorBackup("Nombre de backup inválido")
    for info in listar_backups():
        if info.nombre == nombre:
            return info.ruta
    raise ErrorBackup("No se encontró ese backup")


# ----------------------------------------------------------------- crear

def _snapshot_base(destino: Path) -> str | None:
    """Foto consistente de la base activa. Devuelve la revisión de esquema (Alembic)."""
    origen_ruta = get_rutas().db_file
    if not origen_ruta.exists():
        raise ErrorBackup("No existe la base de datos: no hay nada que respaldar")
    origen = sqlite3.connect(str(origen_ruta), timeout=30)
    copia = sqlite3.connect(str(destino))
    try:
        origen.backup(copia)
        copia.execute("PRAGMA journal_mode=DELETE")  # un único archivo autocontenido
        try:
            fila = copia.execute("SELECT version_num FROM alembic_version").fetchone()
            revision = fila[0] if fila else None
        except sqlite3.OperationalError:
            revision = None
    finally:
        copia.close()
        origen.close()
    ok, detalle = _integridad_ok(destino)
    if not ok:
        raise ErrorBackup(f"La base de datos activa tiene problemas de integridad: {detalle}")
    return revision


def _nombre_libre(carpeta: Path, base: str) -> str:
    candidato, n = f"{base}.zip", 1
    while (carpeta / candidato).exists():
        n += 1
        candidato = f"{base}_{n}.zip"
    return candidato


def create_backup(tipo: str = "manual") -> ResultadoBackup:
    if tipo not in PREFIJOS:
        raise ErrorBackup("Tipo de backup inválido")
    rutas = get_rutas()
    rutas.asegurar()
    marca = datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre = _nombre_libre(rutas.backups, f"{PREFIJOS[tipo]}_{marca}")
    trabajo = rutas.tmp / f"bk_{marca}_{os.getpid()}_{id(object())}"
    trabajo.mkdir(parents=True)
    parcial = rutas.backups / (nombre + ".part")
    final = rutas.backups / nombre
    try:
        snapshot = trabajo / "sermar.db"
        revision = _snapshot_base(snapshot)

        archivos: list[dict] = []
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as zf:
            def agregar(origen: Path, destino_zip: str) -> None:
                h, total = hashlib.sha256(), 0
                with open(origen, "rb") as fin, zf.open(destino_zip, "w", force_zip64=True) as fout:
                    for bloque in iter(lambda: fin.read(_CHUNK), b""):
                        h.update(bloque)
                        total += len(bloque)
                        fout.write(bloque)
                archivos.append({"ruta": destino_zip, "sha256": h.hexdigest(), "bytes": total})

            agregar(snapshot, "database/sermar.db")
            if rutas.uploads.is_dir():
                for archivo in sorted(p for p in rutas.uploads.rglob("*") if p.is_file()):
                    try:
                        agregar(archivo, "uploads/" + archivo.relative_to(rutas.uploads).as_posix())
                    except FileNotFoundError:
                        continue  # se borró durante el backup
            if rutas.settings_file.is_file():
                agregar(rutas.settings_file, "config/settings.json")

            manifest = {
                "formato": FORMATO_BACKUP, "aplicacion": "SERMAR", "version_app": APP_VERSION,
                "tipo": tipo, "creado_en": datetime.now().isoformat(timespec="seconds"),
                "equipo": platform.node(), "schema_revision": revision, "archivos": archivos,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        os.replace(parcial, final)
    except Exception:
        parcial.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(trabajo, ignore_errors=True)

    externo = estado_destino_externo()
    advertencias: list[str] = []
    copia_externa: Path | None = None
    if externo.disponible and externo.ruta:
        try:
            copia_externa = _copiar_verificado(final, externo.ruta)
        except OSError as exc:
            advertencias.append(f"No se pudo copiar al destino externo ({exc}). "
                                "El backup quedó solamente en la notebook.")
    elif externo.mensaje:
        advertencias.append(externo.mensaje)

    if tipo == "auto":
        retencion = int(cargar_settings()["backup_retencion_auto"])
        _aplicar_retencion(rutas.backups, retencion)
        if copia_externa:
            _aplicar_retencion(externo.ruta, retencion)

    return ResultadoBackup(final, copia_externa, externo, advertencias)


def _copiar_verificado(origen: Path, carpeta: Path) -> Path:
    destino = carpeta / origen.name
    parcial = carpeta / (origen.name + ".part")
    try:
        shutil.copyfile(origen, parcial)
        if _sha256_archivo(parcial) != _sha256_archivo(origen):
            raise OSError("la copia no coincide con el original")
        os.replace(parcial, destino)
    except Exception:
        parcial.unlink(missing_ok=True)
        raise
    return destino


def _aplicar_retencion(carpeta: Path, mantener: int) -> None:
    """Conserva los últimos N backups automáticos. Nunca toca manuales ni de seguridad."""
    autos = sorted((p for p in carpeta.glob(PREFIJOS["auto"] + "_*.zip")), key=lambda p: p.stat().st_mtime,
                   reverse=True)
    for viejo in autos[mantener:]:
        viejo.unlink(missing_ok=True)


# ----------------------------------------------------------------- verificar

def verificar_backup(ruta: Path | str) -> ResultadoVerificacion:
    ruta = Path(ruta)
    errores: list[str] = []
    if not ruta.is_file() or not zipfile.is_zipfile(ruta):
        return ResultadoVerificacion(False, ["El archivo no existe o no es un ZIP válido"])
    try:
        with zipfile.ZipFile(ruta) as zf:
            malo = zf.testzip()
            if malo:
                return ResultadoVerificacion(False, [f"Archivo dañado dentro del ZIP: {malo}"])
            nombres = set(zf.namelist())
            if "manifest.json" not in nombres:
                return ResultadoVerificacion(False, ["Falta manifest.json: no es un backup de SERMAR"])
            try:
                manifest = json.loads(zf.read("manifest.json"))
            except json.JSONDecodeError:
                return ResultadoVerificacion(False, ["manifest.json ilegible"])
            if manifest.get("aplicacion") != "SERMAR":
                return ResultadoVerificacion(False, ["El archivo no es un backup de SERMAR"])
            if manifest.get("formato", 0) > FORMATO_BACKUP:
                errores.append("Backup creado con una versión más nueva de SERMAR")
            revision = manifest.get("schema_revision")
            if revision is None or revision not in revisiones_conocidas():
                errores.append("La base del backup pertenece a una versión de SERMAR desconocida o más nueva")

            declarados = {a["ruta"]: a for a in manifest.get("archivos", [])}
            if "database/sermar.db" not in declarados:
                errores.append("El backup no contiene la base de datos")
            for nombre in nombres - {"manifest.json"}:
                if nombre not in declarados:
                    errores.append(f"Archivo no declarado en el manifest: {nombre}")
            for nombre, dato in declarados.items():
                if not _nombre_seguro(nombre):
                    errores.append(f"Ruta insegura en el backup: {nombre}")
                    continue
                if nombre not in nombres:
                    errores.append(f"Falta el archivo: {nombre}")
                    continue
                h, total = hashlib.sha256(), 0
                with zf.open(nombre) as f:
                    for bloque in iter(lambda: f.read(_CHUNK), b""):
                        h.update(bloque)
                        total += len(bloque)
                if total != dato["bytes"] or h.hexdigest() != dato["sha256"]:
                    errores.append(f"El contenido no coincide con el manifest: {nombre}")

            if not errores:
                temporal = get_rutas().tmp / f"verif_{datetime.now():%H%M%S%f}.db"
                get_rutas().tmp.mkdir(parents=True, exist_ok=True)
                try:
                    with zf.open("database/sermar.db") as fin, open(temporal, "wb") as fout:
                        shutil.copyfileobj(fin, fout, _CHUNK)
                    ok, detalle = _integridad_ok(temporal)
                    if not ok:
                        errores.append(f"La base del backup está dañada: {detalle}")
                finally:
                    temporal.unlink(missing_ok=True)
    except (zipfile.BadZipFile, OSError, KeyError) as exc:
        return ResultadoVerificacion(False, [f"No se pudo leer el backup: {exc}"])
    return ResultadoVerificacion(not errores, errores, manifest)


# ----------------------------------------------------------------- restaurar

def _mover(origen: Path, destino: Path, hechos: list[tuple[Path, Path]]) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origen), str(destino))
    hechos.append((origen, destino))


def _revertir(hechos: list[tuple[Path, Path]]) -> None:
    for origen, destino in reversed(hechos):
        if destino.exists():
            origen.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(destino), str(origen))


def restaurar_backup(ruta: Path | str, *, confirmar: bool,
                     con_configuracion: bool = False) -> ResultadoRestauracion:
    """Reemplaza la base y los archivos actuales por los del backup.

    Requiere confirmar=True. Antes de tocar nada verifica el backup y genera un backup de
    seguridad de lo actual. Si algo falla, deja todo como estaba.
    Recomendado: ejecutar con el sistema web detenido (scripts\\sermar.bat restaurar ...).
    """
    if confirmar is not True:
        raise ErrorBackup("La restauración reemplaza los datos actuales y requiere confirmación explícita")
    ruta = Path(ruta)
    verificacion = verificar_backup(ruta)
    if not verificacion.ok:
        raise ErrorBackup("El backup no es válido: " + "; ".join(verificacion.errores))

    rutas = get_rutas()
    rutas.asegurar()
    seguridad = create_backup("prerestore") if rutas.db_file.exists() else None

    marca = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    staging, antes = rutas.tmp / f"restore_{marca}", rutas.tmp / f"antes_{marca}"
    hechos: list[tuple[Path, Path]] = []
    manifest = verificacion.manifest or {}
    try:
        staging.mkdir(parents=True)
        with zipfile.ZipFile(ruta) as zf:
            for dato in manifest["archivos"]:
                destino = staging / dato["ruta"]
                destino.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(dato["ruta"]) as fin, open(destino, "wb") as fout:
                    shutil.copyfileobj(fin, fout, _CHUNK)

        reset_engine()  # liberar el archivo de base antes de reemplazarlo
        antes.mkdir(parents=True)
        rutas.database.mkdir(parents=True, exist_ok=True)
        for nombre in ("sermar.db", "sermar.db-wal", "sermar.db-shm"):
            actual = rutas.database / nombre
            if actual.exists():
                _mover(actual, antes / "database" / nombre, hechos)
        if rutas.uploads.exists():
            _mover(rutas.uploads, antes / "uploads", hechos)
        if con_configuracion and rutas.settings_file.exists():
            _mover(rutas.settings_file, antes / "config" / "settings.json", hechos)

        _mover(staging / "database" / "sermar.db", rutas.database / "sermar.db", hechos)
        if (staging / "uploads").exists():
            _mover(staging / "uploads", rutas.uploads, hechos)
        else:
            rutas.uploads.mkdir(parents=True, exist_ok=True)
        if con_configuracion and (staging / "config" / "settings.json").exists():
            rutas.config.mkdir(parents=True, exist_ok=True)
            _mover(staging / "config" / "settings.json", rutas.settings_file, hechos)

        upgrade_to_head()  # si el backup es de un esquema anterior, se actualiza
        reset_engine()
        ok, detalle = _integridad_ok(rutas.db_file)
        if not ok:
            raise ErrorBackup(f"La base restaurada no pasó la verificación: {detalle}")
    except Exception as exc:
        reset_engine()
        _revertir(hechos)
        if isinstance(exc, ErrorBackup):
            raise
        raise ErrorBackup(f"No se pudo restaurar; los datos actuales se conservaron. Detalle: {exc}") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(antes, ignore_errors=True)
    reset_engine()
    return ResultadoRestauracion(seguridad, manifest.get("schema_revision"), len(manifest["archivos"]))
