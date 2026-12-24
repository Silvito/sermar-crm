"""Actualizador de SERMAR desde GitHub (lo usan actualizar.bat, scripts\\volver_atras.bat y scripts\\primera_vez.bat).

  actualizar.py actualizar              trae la última versión de main
  actualizar.py volver                  vuelve a la versión anterior a la última actualización
  actualizar.py primera-vez CARPETA     conecta con GitHub una instalación copiada a mano y la actualiza

Reglas: nunca toca data\\ (salvo crear backups y, al volver atrás, restaurar uno), .env ni .venv\\ (salvo instalar
dependencias); nunca usa «git clean»; no cierra programas; ante la duda se detiene sin cambiar nada.
Solo usa la biblioteca estándar y no importa la aplicación: se reemplaza a sí mismo mientras corre, y Python ya lo tiene
entero en memoria. El código de SERMAR instalado se ejecuta siempre en otro proceso."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

REPOSITORIO = "https://github.com/Silvito/sermar-crm.git"
RAMA = "main"
CARPETA_REGISTRO = "actualizaciones"           # registro.txt, ultima.json y copias; Git la ignora
PROGRAMA = ("app", "migrations", "scripts", "tests", "docs")           # lo que se copia antes de conectar (nunca data)
INTOCABLES = ("data", ".venv", ".env", CARPETA_REGISTRO)


class Detener(Exception):
    """Algo impide seguir. El texto se muestra tal cual a la persona."""


def buscar_git() -> str:
    candidatos = [shutil.which("git")]
    for variable, resto in (("ProgramFiles", "Git"), ("LOCALAPPDATA", "Programs/Git")):
        if os.environ.get(variable):
            candidatos.append(str(Path(os.environ[variable], resto, "cmd", "git.exe")))
    for c in candidatos:
        if c and Path(c).is_file():
            return c
    raise Detener("No se encontró Git en esta PC. Instálelo desde https://git-scm.com/download/win y vuelva a intentar.")


class Instalacion:
    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz.resolve()
        self.registro = self.raiz / CARPETA_REGISTRO
        self.exe = buscar_git()

    # ------------------------------------------------------------ Git
    def git(self, *args: str, tolerar: bool = False, entorno: dict | None = None) -> str | None:
        ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        ambiente.update({"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", **(entorno or {})})
        # safe.directory: la carpeta puede haberla creado otro usuario de Windows. Vale solo para este comando.
        orden = [self.exe, "-c", f"safe.directory={self.raiz.as_posix()}", "-c", "core.quotepath=false",
                 "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=30", *args]
        r = subprocess.run(orden, cwd=self.raiz, env=ambiente, capture_output=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            if tolerar:
                return None
            raise Detener(f"Git no pudo completar «{args[0]}»: {(r.stderr or r.stdout).strip()[-400:]}")
        return r.stdout.strip("\n")

    def lineas(self, *args: str, **kw) -> list[str]:
        return [linea for linea in (self.git(*args, **kw) or "").split("\n") if linea]

    def commit(self, ref: str = "HEAD") -> str:
        return self.git("rev-parse", "--verify", ref + "^{commit}")

    def version(self, ref: str) -> str:
        texto = self.git("show", f"{ref}:app/core/config.py", tolerar=True) or ""
        m = re.search(r'^APP_VERSION = "([^"]+)"', texto, re.M)
        return m.group(1) if m else "desconocida"

    def migraciones(self, ref: str) -> set[str]:
        archivos = self.lineas("ls-tree", "--name-only", ref, "migrations/versions/")
        return {m.group(1) for a in archivos if (m := re.match(r"migrations/versions/(\d{4})_.*\.py$", a))}

    def modificados(self) -> list[str]:
        return self.lineas("status", "--porcelain", "--untracked-files=no")

    def traer(self) -> str:
        """Descarga main (sin aplicarlo) y devuelve su commit."""
        try:
            self.git("fetch", "--no-tags", "origin", f"+refs/heads/{RAMA}:refs/remotes/origin/{RAMA}")
        except Detener as exc:
            raise Detener(f"No se pudo consultar GitHub. ¿Hay Internet?\n  Detalle: {exc}") from exc
        return self.commit(f"origin/{RAMA}")

    # ------------------------------------------------------------ programa instalado
    def python(self, *args: str, mostrar: bool = False) -> str:
        """Ejecuta el Python del entorno sobre el código instalado, en otro proceso."""
        r = subprocess.run([sys.executable, *args], cwd=self.raiz, env={**os.environ, "PYTHONUTF8": "1"},
                           stdout=None if mostrar else subprocess.PIPE, stderr=None if mostrar else subprocess.STDOUT,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            ultimos = (r.stdout or "").strip().split("\n")[-1].strip()        # el motivo, sin el volcado técnico
            raise Detener(ultimos[-600:] or "el programa terminó con un error (ver arriba)")
        return r.stdout or ""

    def codigo(self, texto: str) -> str:
        """Corre unas líneas con el código instalado; devuelve el último renglón que imprimen."""
        return self.python("-c", "import sys; sys.path.insert(0, '.')\n" + texto).strip().split("\n")[-1]

    def base(self) -> Path:
        return Path(self.codigo("from app.core.config import get_rutas; print(get_rutas().db_file)"))

    def revision_base(self) -> str | None:
        """Migración en la que está la base, leída sin escribir nada."""
        ruta = self.base()
        if not ruta.is_file():
            return None
        # Con SERMAR cerrado no queda nada en el -wal: así ni siquiera se tocan los archivos auxiliares de la base.
        wal = ruta.with_name(ruta.name + "-wal")
        modo = "mode=ro" if wal.is_file() and wal.stat().st_size else "mode=ro&immutable=1"
        con = sqlite3.connect(f"{ruta.as_uri()}?{modo}", uri=True, timeout=10)
        try:
            fila = con.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError as exc:
            raise Detener(f"No se pudo leer la base de datos ({exc}).") from exc
        finally:
            con.close()
        return fila[0] if fila else None

    def exigir_cerrado(self) -> None:
        puertos = {8000: "SERMAR (run.bat)", 8001: "la recepción digital (run_recepcion.bat)"}
        try:
            ajustes = json.loads((self.base().parents[1] / "config" / "settings.json").read_text(encoding="utf-8"))
            puerto = ajustes.get("recepcion_puerto")
            if type(puerto) is int and 0 < puerto < 65536:
                puertos.setdefault(puerto, puertos[8001])
        except (OSError, ValueError, AttributeError):
            pass
        abiertos = []
        for puerto, nombre in puertos.items():
            with socket.socket() as s:
                s.settimeout(1)
                if s.connect_ex(("127.0.0.1", puerto)) == 0:
                    abiertos.append(f"  - {nombre}, puerto {puerto}")
        if abiertos:
            raise Detener("Hay programas abiertos. Ciérrelos y vuelva a intentar (este programa no los cierra):\n"
                          + "\n".join(abiertos))

    def backup(self) -> dict:
        ruta = Path(self.codigo("from app.services.backup import create_backup\n"
                                "print(create_backup('manual').archivo_local)"))
        with zipfile.ZipFile(ruta) as z:
            revision = json.loads(z.read("manifest.json")).get("schema_revision")
        return {"ruta": str(ruta), "revision": revision}

    def dependencias(self, ref: str) -> None:
        """Instala las dependencias que pide esa versión (sin cambiar todavía el programa)."""
        with tempfile.TemporaryDirectory() as t:
            archivo = Path(t) / "requirements.txt"
            archivo.write_text(self.git("show", f"{ref}:requirements.txt") + "\n", encoding="utf-8")
            self.python("-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q", "-r", str(archivo),
                        mostrar=True)

    def anotar(self, texto: str) -> None:
        self.registro.mkdir(exist_ok=True)
        with open(self.registro / "registro.txt", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%d/%m/%Y %H:%M:%S}  {texto}\n")

    @property
    def ficha(self) -> Path:
        return self.registro / "ultima.json"

    def guardar_ficha(self, datos: dict) -> None:
        self.registro.mkdir(exist_ok=True)
        parcial = self.ficha.with_suffix(".part")
        parcial.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(parcial, self.ficha)

    def exigir_limpio(self) -> None:
        if not (self.raiz / ".git").exists():
            raise Detener("Esta carpeta todavía no está conectada con GitHub. Siga «La primera vez» en "
                          "docs/actualizar_notebook.md.")
        rama = self.git("symbolic-ref", "--short", "HEAD", tolerar=True)
        if rama != RAMA:
            raise Detener(f"Esta copia no está en «{RAMA}» (está en «{rama or 'ninguna rama'}»): parece una copia de "
                          "desarrollo. No se tocó nada.")
        cambios = self.modificados()
        if cambios:
            raise Detener("Hay archivos del programa modificados en esta PC:\n" + _lista(cambios)
                          + "\nNo se tocó nada. Avise a quien mantiene SERMAR antes de seguir.")


def _lista(cosas: list[str], maximo: int = 15) -> str:
    resto = len(cosas) - maximo
    return "\n".join(f"  {c}" for c in cosas[:maximo]) + (f"\n  … y {resto} más" if resto > 0 else "")


def confirmar(pregunta: str, palabra: str) -> bool:
    try:
        return input(f"{pregunta}\nEscriba {palabra} y presione Enter (cualquier otra cosa cancela): ").strip().upper() == palabra
    except EOFError:
        return False


# ---------------------------------------------------------------- actualizar

def actualizar(inst: Instalacion) -> None:
    inst.exigir_limpio()
    inst.exigir_cerrado()
    viejo = inst.commit()
    print("Buscando la última versión en GitHub…")
    nuevo = inst.traer()
    v_viejo, v_nuevo = inst.version(viejo), inst.version(nuevo)
    print(f"\n  Instalada:  {v_viejo}  ({viejo[:7]})\n  Disponible: {v_nuevo}  ({nuevo[:7]})")
    if viejo == nuevo:
        print("\nNo hay novedades: ya tiene la última versión. No se cambió nada.")
        return
    if inst.git("merge-base", "--is-ancestor", viejo, nuevo, tolerar=True) is None:
        raise Detener("La versión instalada no es anterior a la de GitHub. No se tocó nada.")
    cambian = inst.lineas("diff", "--no-renames", "--name-only", viejo, nuevo)
    if [a for a in cambian if a.split("/")[0] in INTOCABLES]:
        raise Detener("La versión nueva trae archivos dentro de data, .venv o .env. No se tocó nada.")
    nuevos = inst.lineas("diff", "--no-renames", "--diff-filter=A", "--name-only", viejo, nuevo)
    pisados = [a for a in nuevos if (inst.raiz / a).exists()]
    if pisados:
        raise Detener("Estos archivos ya existen en la carpeta y la versión nueva los traería:\n" + _lista(pisados)
                      + "\nNo se tocó nada.")
    revision = inst.revision_base()
    if revision and revision not in inst.migraciones(viejo):
        raise Detener(f"La base de datos (migración {revision}) no corresponde a la versión instalada ({v_viejo}). "
                      "No se tocó nada.")
    if revision and revision not in inst.migraciones(nuevo):
        raise Detener(f"La versión nueva no conoce la migración de la base ({revision}). No se tocó nada.")
    final = max(inst.migraciones(nuevo), default="")
    print(f"  Base de datos: migración {revision or 'sin base'}"
          + (f"; al abrir SERMAR pasará a la {final}." if revision and revision != final else "."))
    if "app/api/tarifadas.py" in inst.lineas("ls-tree", "--name-only", viejo, "app/api/") and \
            "app/api/tarifadas.py" not in inst.lineas("ls-tree", "--name-only", nuevo, "app/api/"):
        print("\n  ATENCIÓN: la versión nueva ya no muestra los certificados de tarifadas ni de precintado emitidos.\n"
              "  Siguen guardados en la base, pero sin pantalla para verlos. Si necesita algún PDF, cancele ahora,\n"
              "  abra SERMAR y descárguelo antes de actualizar.")
    if not confirmar("\n¿Actualizar ahora?", "SI"):
        print("Cancelado. No se cambió nada.")
        return

    print("\n1/4  Haciendo un backup de los datos…")
    try:
        copia = inst.backup()
    except Detener as exc:
        raise Detener(f"No se pudo hacer el backup. El programa no se cambió.\n  Detalle: {exc}") from exc
    print(f"     {copia['ruta']}")
    inst.anotar(f"Antes de actualizar: versión {v_viejo}, commit {viejo}, base en {copia['revision']}, "
                f"backup {copia['ruta']}")
    print("2/4  Instalando lo que necesita la versión nueva…")
    try:
        inst.dependencias(nuevo)
    except Detener as exc:
        inst.anotar("No se actualizó: falló la instalación de dependencias. El programa no se cambió.")
        raise Detener("No se pudieron instalar las dependencias. El programa sigue en la versión "
                      f"{v_viejo}.\n  Detalle: {exc}") from exc
    try:
        inst.exigir_cerrado()                     # por si alguien lo abrió mientras tanto
        inst.exigir_limpio()
    except Detener:
        inst.anotar("No se actualizó: se abrió un programa o cambió un archivo mientras tanto. El programa no se cambió.")
        raise
    print("3/4  Cambiando el programa…")
    ficha_previa = inst.ficha.read_text(encoding="utf-8") if inst.ficha.is_file() else None
    inst.guardar_ficha({"desde": viejo, "desde_version": v_viejo, "hasta": nuevo, "hasta_version": v_nuevo,
                        "backup": copia["ruta"], "revision": copia["revision"],
                        "fecha": datetime.now().isoformat(timespec="seconds"),
                        "anterior": json.loads(ficha_previa) if ficha_previa else None})     # para volver de a un paso
    try:
        inst.git("merge", "--ff-only", "--quiet", nuevo)
        print("4/4  Comprobando…")
        if inst.commit() != nuevo or inst.modificados():
            raise Detener("los archivos no quedaron como en GitHub")
        inst.codigo("import app.main; print('ok')")
    except (Exception, KeyboardInterrupt) as exc:
        _deshacer(inst, viejo, v_viejo, exc)
        if ficha_previa is None:
            inst.ficha.unlink(missing_ok=True)
        else:
            inst.ficha.write_text(ficha_previa, encoding="utf-8")
        raise Detener(f"La actualización falló y se volvió a dejar la versión {v_viejo}. Los datos no se tocaron.\n"
                      f"  Detalle: {exc}") from exc
    inst.anotar(f"ACTUALIZACIÓN TERMINADA: versión {v_nuevo}, commit {nuevo}")
    print(f"\nTERMINÓ BIEN: SERMAR quedó en la versión {v_nuevo}.\nYa puede abrir run.bat"
          + (" (la primera vez tarda un poco más: actualiza la base, con otro backup previo)."
             if revision and revision != final else "."))


def _deshacer(inst: Instalacion, commit: str, version: str, motivo) -> None:
    """Vuelve a dejar el programa como estaba. Antes se comprobó que no había cambios propios que se pudieran perder."""
    try:
        inst.git("reset", "--hard", "--quiet", commit)
        inst.dependencias(commit)
    except Detener as exc:
        inst.anotar(f"FALLÓ y no se pudo volver a {version} ({commit}): {motivo} / {exc}")
        raise Detener(f"FALLÓ y el programa puede haber quedado a medias. NO abra SERMAR y avise a quien lo mantiene.\n"
                      f"  Detalle: {motivo}\n  {exc}") from exc
    inst.anotar(f"Falló; se volvió a {version} ({commit}). Motivo: {motivo}")


# ---------------------------------------------------------------- volver atrás

def volver(inst: Instalacion) -> None:
    inst.exigir_limpio()
    inst.exigir_cerrado()
    try:
        ficha = json.loads(inst.ficha.read_text(encoding="utf-8"))
        destino, version, backup = ficha["desde"], ficha["desde_version"], Path(ficha["backup"])
    except (OSError, ValueError, KeyError) as exc:
        raise Detener("No hay una actualización anotada para deshacer. No se tocó nada.") from exc
    actual = inst.commit()
    if actual != ficha["hasta"]:
        raise Detener("La versión instalada no es la de la última actualización anotada. No se tocó nada.")
    revision = inst.revision_base()
    restaurar = revision is not None and revision not in inst.migraciones(destino)
    print(f"  Instalada:  {ficha['hasta_version']}  ({actual[:7]})\n  Se vuelve a: {version}  ({destino[:7]})")
    if restaurar:
        if not backup.is_file() or ficha["revision"] not in inst.migraciones(destino):
            raise Detener(f"Hace falta el backup anterior a la actualización y no está o no sirve:\n  {backup}\n"
                          "No se tocó nada.")
        print(f"\n  La base ya se actualizó (migración {revision}) y la versión {version} no puede abrirla.\n"
              f"  Se va a restaurar el backup hecho antes de actualizar ({ficha['fecha'].replace('T', ' ')}):\n    {backup}\n"
              "  ATENCIÓN: todo lo cargado en SERMAR después de ese momento SE PIERDE de la base (queda en otro backup).")
    else:
        print("\n  La base no cambió: se conserva tal como está, con todo lo cargado.")
    if not confirmar("\n¿Volver atrás?", "VOLVER"):
        print("Cancelado. No se cambió nada.")
        return
    print("\nHaciendo un backup de los datos actuales…")
    try:
        seguridad = inst.backup()
    except Detener as exc:
        raise Detener(f"No se pudo hacer el backup. No se cambió nada.\n  Detalle: {exc}") from exc
    print(f"  {seguridad['ruta']}")
    inst.anotar(f"Se pide volver de {ficha['hasta_version']} a {version}. Backup de lo actual: {seguridad['ruta']}")
    try:
        inst.dependencias(destino)
        inst.git("reset", "--hard", "--quiet", destino)
        if restaurar:
            print("Restaurando el backup…")
            inst.codigo("from app.services.backup import restaurar_backup\n"
                        f"restaurar_backup({str(backup)!r}, confirmar=True); print('ok')")
        inst.codigo("import app.main; print('ok')")
        if (final := inst.revision_base()) and final not in inst.migraciones(destino):
            raise Detener("la base restaurada no corresponde a esa versión")
    except (Exception, KeyboardInterrupt) as exc:
        _deshacer(inst, actual, ficha["hasta_version"], exc)
        raise Detener(f"No se pudo volver atrás; SERMAR sigue en la versión {ficha['hasta_version']}.\n"
                      f"  Backup de los datos de recién: {seguridad['ruta']}\n  Detalle: {exc}") from exc
    if (ficha.get("anterior") or {}).get("hasta") == destino:
        inst.guardar_ficha(ficha["anterior"])
    else:
        inst.ficha.unlink(missing_ok=True)
    inst.anotar(f"VUELTA ATRÁS TERMINADA: versión {version}, commit {destino}"
                + (f", restaurado {backup}" if restaurar else ", sin tocar la base"))
    print(f"\nTERMINÓ BIEN: SERMAR volvió a la versión {version}. Ya puede abrir run.bat.")
    if not (inst.raiz / "actualizar.bat").exists():
        print("Esa versión no trae actualizar.bat: para actualizar de nuevo use scripts\\primera_vez.bat de la carpeta\n"
              "de preparación.")


# ---------------------------------------------------------------- la primera vez

def _borrar_git(carpeta: Path) -> None:
    """Quita el .git que creó ESTE programa en esta misma corrida (sus archivos son de solo lectura en Windows)."""
    for ruta in carpeta.rglob("*"):
        if ruta.is_file():
            ruta.chmod(stat.S_IWRITE)
    shutil.rmtree(carpeta)


def _commit_instalado(inst: Instalacion, version: str) -> str:
    """El commit de main con la misma versión cuyos archivos más se parecen a los instalados."""
    mejor: tuple[int, str] | None = None
    with tempfile.TemporaryDirectory() as t:
        for n, c in enumerate(inst.lineas("rev-list", f"origin/{RAMA}")):
            if inst.version(c) != version:
                continue
            entorno = {"GIT_INDEX_FILE": str(Path(t) / f"indice{n}")}
            inst.git("read-tree", c, entorno=entorno)
            distintos = len(inst.lineas("diff", "--name-only", entorno=entorno))
            if mejor is None or distintos < mejor[0]:
                mejor = (distintos, c)
    if mejor is None:
        raise Detener(f"No se encontró la versión instalada ({version}) en GitHub.")
    return mejor[1]


def conectar(inst: Instalacion, repositorio: str) -> None:
    raiz = inst.raiz
    version = inst.codigo("from app.core.config import APP_VERSION; print(APP_VERSION)")
    inst.exigir_cerrado()
    revision = inst.revision_base()
    print(f"  Carpeta: {raiz}\n  Versión instalada: {version}\n  Base de datos: migración {revision or 'sin base'}")
    print("\nSe va a conectar esta carpeta con GitHub. Los datos (data), .env y .venv no se tocan.")
    if not confirmar("¿Es la carpeta correcta?", "SI"):
        raise Detener("Cancelado. No se cambió nada.")
    marca = f"{datetime.now():%Y%m%d_%H%M%S}"
    copia = inst.registro / f"programa_{version}_{marca}"
    copia.mkdir(parents=True)
    for nombre in PROGRAMA:
        if (raiz / nombre).is_dir():
            shutil.copytree(raiz / nombre, copia / nombre, ignore=shutil.ignore_patterns("__pycache__"))
    for archivo in raiz.iterdir():
        if archivo.is_file() and archivo.name != ".env":
            shutil.copy2(archivo, copia / archivo.name)
    print(f"Copia del programa actual: {copia}")
    try:
        inst.git("init", "--quiet")
        inst.git("symbolic-ref", "HEAD", f"refs/heads/{RAMA}")
        inst.git("config", "core.autocrlf", "true")
        inst.git("remote", "add", "origin", repositorio)
        with open(raiz / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write(f"\n{CARPETA_REGISTRO}/\ndata/\n.env\n.venv/\n")
        print("Descargando de GitHub…")
        inst.traer()
        base = _commit_instalado(inst, version)
        inst.git("reset", "--quiet", "--mixed", base)               # anota la versión; no toca los archivos
    except (Exception, KeyboardInterrupt):
        _borrar_git(raiz / ".git")
        raise
    inst.anotar(f"Carpeta conectada con GitHub: versión {version}, commit {base}, base en {revision}. Copia: {copia}")
    faltan = inst.lineas("ls-files", "--deleted")
    if faltan:                                                       # solo crea los que no están
        for i in range(0, len(faltan), 50):
            inst.git("checkout", "--", *faltan[i:i + 50])
        print(f"Se completaron {len(faltan)} archivos del programa que faltaban.")
    borrados = set(inst.lineas("log", "--no-renames", "--diff-filter=D", "--name-only", "--pretty=format:", "HEAD"))
    viejos = [a for a in inst.lineas("ls-files", "--others", "--exclude-standard") if a in borrados]
    if viejos:
        aparte = inst.registro / f"archivos_viejos_{marca}"
        for a in viejos:
            (aparte / a).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(raiz / a), str(aparte / a))
        print(f"Se apartaron {len(viejos)} archivos de versiones anteriores en {aparte}")
        inst.anotar(f"{len(viejos)} archivos de versiones anteriores movidos a {aparte}")
    print("Carpeta conectada con GitHub.\n")


def primera_vez(inst: Instalacion, repositorio: str) -> None:
    falta = [a for a in ("run.bat", "app/core/config.py", "migrations/versions") if not (inst.raiz / a).exists()]
    if falta:
        raise Detener(f"Esa carpeta no parece ser la de SERMAR (falta {falta[0]}):\n  {inst.raiz}")
    if (inst.raiz / ".git").exists():
        print("La carpeta ya está conectada con GitHub.\n")
    else:
        conectar(inst, repositorio)
    actualizar(inst)


def main() -> int:
    p = argparse.ArgumentParser(prog="actualizar")
    p.add_argument("accion", choices=("actualizar", "volver", "primera-vez"))
    p.add_argument("carpeta", nargs="?", default=str(Path(__file__).resolve().parents[1]))
    p.add_argument("--repositorio", default=REPOSITORIO, help=argparse.SUPPRESS)         # para las pruebas
    a = p.parse_args()
    print("\n SERMAR - " + {"actualizar": "Actualizar", "volver": "Volver a la versión anterior",
                            "primera-vez": "Preparar las actualizaciones"}[a.accion] + "\n")
    try:
        inst = Instalacion(Path(a.carpeta))
        if a.accion == "primera-vez":
            primera_vez(inst, a.repositorio)
        else:
            (actualizar if a.accion == "actualizar" else volver)(inst)
        return 0
    except Detener as exc:
        print(f"\nNO SE COMPLETÓ.\n{exc}")
    except KeyboardInterrupt:
        print("\nNO SE COMPLETÓ: se canceló.")
    except Exception as exc:                                     # que la ventana nunca muestre un error técnico pelado
        print(f"\nNO SE COMPLETÓ por un error inesperado. Avise a quien mantiene SERMAR antes de seguir.\n"
              f"  {type(exc).__name__}: {exc}")
    return 1


if __name__ == "__main__":
    for salida in (sys.stdout, sys.stderr):
        salida.reconfigure(errors="replace", line_buffering=True)
    sys.exit(main())
