"""Actualizador desde GitHub (scripts/actualizar.py). Simula la notebook del taller en una carpeta temporal: código
0.7.0 real copiado a mano (sin Git), base poblada con datos ficticios y un repositorio local haciendo de GitHub.
Nunca usa Internet, data\\ ni la copia de desarrollo. pip corre en modo de prueba (PIP_DRY_RUN): no instala nada."""
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
V070 = "085bb9c42dce582a40c16d9a1790df78aaa73d33"
GIT = shutil.which("git")


def git(carpeta, *args, **kw):
    r = subprocess.run([GIT, "-c", "user.name=Prueba", "-c", "user.email=prueba@example.invalid", "-c", "core.autocrlf=true",
                        "-c", "core.safecrlf=false", *args], cwd=carpeta, capture_output=True, encoding="utf-8", **kw)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


pytestmark = pytest.mark.skipif(
    GIT is None or subprocess.run([GIT, "cat-file", "-e", V070], cwd=RAIZ, capture_output=True).returncode != 0,
    reason="Hace falta Git y el historial completo (commit de la 0.7.0)")

POBLAR = """
import sys; sys.path.insert(0, '.')
from app.core.config import get_rutas
from app.core.db import session_scope
from app.services import entidades, equipos
from app.services.inicializacion import inicializar_sistema
inicializar_sistema()
with session_scope() as db:
    entidades.crear(db, {'nombre': 'Prueba', 'apellido': 'Ficticia'})
    equipos.crear(db, {'id_reloj': '90001'})
r = get_rutas()
(r.uploads / 'orden').mkdir(parents=True)
(r.uploads / 'orden' / 'a.txt').write_text('adjunto ficticio')
r.settings_file.write_text('{"recepcion_hostname": "pc-ficticia.red-ficticia.ts.net", "recepcion_puerto": %d}')
r.taller_file.write_text('{"nombre": "Taller Ficticio"}')
r.secret_file.write_text('clave-ficticia')
"""


def puerto_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def modelo(tmp_path_factory):
    """Carpeta con «github» (main todavía en 0.7.0 más un commit que publica la versión de trabajo) y «taller»."""
    base = tmp_path_factory.mktemp("actualizador")
    github, trabajo, taller = base / "github", base / "trabajo", base / "taller"
    git(base, "clone", "-q", "--no-local", str(RAIZ), str(trabajo))
    git(trabajo, "checkout", "-q", "-B", "main", "HEAD")
    actuales = git(RAIZ, "ls-files", "--cached", "--others", "--exclude-standard").split("\n")
    for f in trabajo.iterdir():
        if f.name != ".git":
            shutil.rmtree(f) if f.is_dir() else f.unlink()
    for f in actuales:
        if (RAIZ / f).is_file():
            (trabajo / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(RAIZ / f, trabajo / f)
    git(trabajo, "add", "-A")
    git(trabajo, "commit", "-q", "--allow-empty", "-m", "versión de prueba")
    git(base, "clone", "-q", "--bare", "--no-local", "-b", "main", str(trabajo), str(github))
    taller.mkdir()
    git(trabajo, "archive", "-o", str(base / "v070.zip"), V070)
    shutil.unpack_archive(base / "v070.zip", taller)
    (taller / ".env").write_text("# ajustes propios de la PC\n")
    subprocess.run([sys.executable, "-c", POBLAR % puerto_libre()], cwd=taller, env=entorno(), check=True)
    return base


def entorno(**extra):
    e = {k: v for k, v in os.environ.items() if k != "SERMAR_DATA_DIR" and not k.startswith("GIT_")}
    return {**e, "PYTHONUTF8": "1", "PIP_DRY_RUN": "1", **extra}


class Taller:
    def __init__(self, base):
        self.raiz, self.github, self.trabajo = base / "taller", base / "github", base / "trabajo"

    def correr(self, accion, respuesta="", **extra):
        instalado = self.raiz / "scripts" / "actualizar.py"           # como en la notebook: corre el que está instalado
        usado = instalado if instalado.exists() else self.trabajo / "scripts" / "actualizar.py"
        r = subprocess.run([sys.executable, str(usado), accion, str(self.raiz),
                            "--repositorio", str(self.github)], input=respuesta, capture_output=True, encoding="utf-8",
                           env=entorno(**extra), cwd=self.raiz)
        assert "Traceback" not in r.stdout + r.stderr, r.stdout + r.stderr
        return r.returncode, r.stdout

    def primera_vez(self, respuesta="SI\nSI\n"):
        codigo, salida = self.correr("primera-vez", respuesta)
        assert codigo == 0, salida
        return salida

    def publicar(self, archivo, contenido):
        """Un commit nuevo en el main de «GitHub»."""
        (self.trabajo / archivo).parent.mkdir(parents=True, exist_ok=True)
        (self.trabajo / archivo).write_text(contenido, encoding="utf-8")
        git(self.trabajo, "add", "-A")
        git(self.trabajo, "commit", "-q", "-m", f"cambia {archivo}")
        git(self.trabajo, "push", "-q", "--force", str(self.github), "HEAD:main")
        return git(self.trabajo, "rev-parse", "HEAD")

    @property
    def commit(self):
        return git(self.raiz, "-c", f"safe.directory={self.raiz.as_posix()}", "rev-parse", "HEAD")

    def version(self):
        return (self.raiz / "app/core/config.py").read_text(encoding="utf-8").split('APP_VERSION = "')[1].split('"')[0]

    def sql(self, consulta):
        con = sqlite3.connect(self.raiz / "data/database/sermar.db")
        try:
            filas = con.execute(consulta).fetchall()
            con.commit()
            return filas
        finally:
            con.close()

    def abrir_sermar(self):
        """Lo que hace run.bat al arrancar (migra la base)."""
        subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, '.')\n"
                        "from app.services.inicializacion import inicializar_sistema; inicializar_sistema()"],
                       cwd=self.raiz, env=entorno(), check=True)

    def huellas(self, *, programa=False):
        """Contenido de lo propio de la PC (sin los backups, que se agregan) o de los archivos del programa."""
        propios = ("data", ".env")
        r = {}
        for f in self.raiz.rglob("*"):
            rel = f.relative_to(self.raiz)
            if not f.is_file() or rel.parts[0] in (".git", "actualizaciones") or "__pycache__" in rel.parts:
                continue
            if (rel.parts[0] in propios) != programa and rel.parts[:2] not in (("data", "backups"), ("data", "tmp")):
                r[rel.as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
        return r

    def backups(self):
        return sorted(p.name for p in (self.raiz / "data/backups").glob("*.zip"))


@pytest.fixture()
def taller(modelo, tmp_path):
    for nombre in ("taller", "github", "trabajo"):
        shutil.copytree(modelo / nombre, tmp_path / nombre)
    yield Taller(tmp_path)
    for f in tmp_path.rglob("*"):                       # Git deja sus objetos de solo lectura
        if f.is_file():
            f.chmod(stat.S_IWRITE)


def test_primera_vez_conecta_actualiza_y_no_toca_los_datos(taller):
    (taller.raiz / "tests/test_auth.py").unlink()                                # faltaba al copiar a mano
    (taller.raiz / "tests/ayudantes/tunel_falso.py").write_text("viejo")         # lo borró una versión anterior
    (taller.raiz / "notas del taller.txt").write_text("propio")
    antes = taller.huellas()
    salida = taller.primera_vez()
    assert "migración 0007" in salida and "Instalada:  0.7.0" in salida and "TERMINÓ BIEN" in salida
    assert "certificados de tarifadas" in salida and "0008" in salida             # avisa guardar los PDF
    assert taller.huellas() == antes and taller.sql("SELECT version_num FROM alembic_version") == [("0007",)]
    assert taller.commit == git(taller.github, "rev-parse", "main") and taller.version() != "0.7.0"
    for borrado in ("app/api/tarifadas.py", "app/services/certificados_precinto.py", "app/templates/tarifadas",
                    "app/templates/precintados", "tests/test_tarifadas.py", "tests/ayudantes/tunel_falso.py"):
        assert not (taller.raiz / borrado).exists(), borrado
    assert (taller.raiz / "tests/test_auth.py").exists() and (taller.raiz / "actualizar.bat").exists()
    assert (taller.raiz / "notas del taller.txt").read_text() == "propio"
    assert b"\r\n" in (taller.raiz / "actualizar.bat").read_bytes()
    apartado = list((taller.raiz / "actualizaciones").glob("archivos_viejos_*/tests/ayudantes/tunel_falso.py"))
    copia = list((taller.raiz / "actualizaciones").glob("programa_0.7.0_*/app/api/tarifadas.py"))
    assert len(apartado) == len(copia) == 1
    registro = (taller.raiz / "actualizaciones/registro.txt").read_text(encoding="utf-8")
    assert "versión 0.7.0, commit " in registro and "base en 0007, backup " in registro and "TERMINADA" in registro
    assert len(taller.backups()) == 1
    taller.abrir_sermar()
    assert taller.sql("SELECT version_num FROM alembic_version") == [("0008",)]
    assert taller.sql("SELECT count(*) FROM equipos WHERE id_reloj = '90001'") == [(1,)]

    # segunda ejecución sin novedades: no pregunta, no hace backup, no cambia nada
    programa, copias = taller.huellas(programa=True), taller.backups()
    codigo, salida = taller.correr("actualizar")
    assert codigo == 0 and "No hay novedades" in salida
    assert taller.huellas(programa=True) == programa and taller.backups() == copias


def test_actualizacion_que_cambia_el_propio_actualizador(taller):
    taller.primera_vez()
    taller.publicar("scripts/actualizar.py", "raise SystemExit('versión nueva del actualizador')\n")
    nuevo = taller.publicar("actualizar.bat", "@echo otra cosa\n")
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 0 and "TERMINÓ BIEN" in salida and taller.commit == nuevo
    assert "otra cosa" in (taller.raiz / "actualizar.bat").read_text()


def test_se_detiene_sin_tocar_nada(taller):
    taller.primera_vez()
    viejo = taller.commit
    taller.publicar("docs/novedad.md", "nuevo\n")
    todo = lambda: (taller.huellas(), taller.huellas(programa=True), taller.backups(), taller.commit)   # noqa: E731
    antes = todo()

    puerto = json.loads((taller.raiz / "data/config/settings.json").read_text())["recepcion_puerto"]
    with socket.create_server(("127.0.0.1", puerto)):                             # programa abierto
        codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "Hay programas abiertos" in salida and str(puerto) in salida and todo() == antes

    taller.github.rename(taller.github.with_name("sin_internet"))                 # sin conexión
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "¿Hay Internet?" in salida and todo() == antes
    taller.github.with_name("sin_internet").rename(taller.github)

    for respuesta in ("", "no\n"):                                                # no confirma
        codigo, salida = taller.correr("actualizar", respuesta)
        assert codigo == 0 and "Cancelado" in salida and todo() == antes

    readme = taller.raiz / "README.md"                                            # archivo modificado
    original = readme.read_bytes()
    readme.write_bytes(original + b"cambio propio\r\n")
    antes_mod = todo()
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "modificados" in salida and "README.md" in salida and todo() == antes_mod
    readme.write_bytes(original)

    (taller.raiz / "docs/novedad.md").write_text("propio")                        # un archivo propio en el lugar
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "ya existen" in salida and (taller.raiz / "docs/novedad.md").read_text() == "propio"
    (taller.raiz / "docs/novedad.md").unlink()
    assert todo() == antes and taller.commit == viejo


def test_si_falla_queda_la_version_anterior(taller):
    taller.primera_vez()
    viejo, programa, datos = taller.commit, taller.huellas(programa=True), taller.huellas()
    ficha = (taller.raiz / "actualizaciones/ultima.json").read_text(encoding="utf-8")
    pedidos = (taller.trabajo / "requirements.txt").read_text(encoding="utf-8")
    taller.publicar("requirements.txt", pedidos + "esto no es ==== un paquete\n")
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "dependencias" in salida and taller.commit == viejo
    taller.publicar("requirements.txt", pedidos)
    taller.publicar("app/main.py", "raise RuntimeError('versión rota')\n")
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "se volvió a dejar la versión" in salida and "versión rota" in salida
    assert taller.commit == viejo and taller.huellas(programa=True) == programa and taller.huellas() == datos
    assert (taller.raiz / "actualizaciones/ultima.json").read_text(encoding="utf-8") == ficha


def test_volver_atras_restaura_el_backup_correcto(taller):
    taller.primera_vez()
    config = {k: v for k, v in taller.huellas().items() if "database" not in k}
    taller.abrir_sermar()                                                         # migra: crea además un premigracion
    taller.sql("UPDATE equipos SET observaciones = 'cargado después'")
    codigo, salida = taller.correr("volver", "SI\n")                               # hace falta la palabra exacta
    assert codigo == 0 and "Cancelado" in salida and taller.version() != "0.7.0"
    codigo, salida = taller.correr("volver", "VOLVER\n")
    assert codigo == 0 and "SE PIERDE" in salida and "TERMINÓ BIEN" in salida, salida
    assert taller.version() == "0.7.0" and (taller.raiz / "app/api/tarifadas.py").exists()
    assert taller.sql("SELECT version_num FROM alembic_version") == [("0007",)]
    assert taller.sql("SELECT observaciones FROM equipos") == [(None,)]
    assert {k: v for k, v in taller.huellas().items() if "database" not in k} == config       # identidad, claves, .env
    taller.abrir_sermar()                                                         # el código viejo abre la base
    codigo, salida = taller.correr("volver", "VOLVER\n")
    assert codigo == 1 and "No hay una actualización anotada" in salida
    assert "TERMINÓ BIEN" in taller.correr("primera-vez", "SI\n")[1] and taller.version() != "0.7.0"   # y se puede de nuevo


def test_volver_atras_de_a_una_version(taller):
    taller.primera_vez()
    intermedia = taller.commit
    taller.abrir_sermar()
    taller.publicar("docs/novedad.md", "nuevo\n")
    assert taller.correr("actualizar", "SI\n")[0] == 0
    codigo, salida = taller.correr("volver", "VOLVER\n")
    assert codigo == 0 and "La base no cambió" in salida and taller.commit == intermedia
    codigo, salida = taller.correr("volver", "VOLVER\n")
    assert codigo == 0 and "SE PIERDE" in salida and taller.version() == "0.7.0"
    assert taller.sql("SELECT version_num FROM alembic_version") == [("0007",)]


def test_volver_atras_sin_haber_abierto_conserva_la_base(taller):
    taller.primera_vez()
    taller.sql("UPDATE equipos SET observaciones = 'x'")
    codigo, salida = taller.correr("volver", "VOLVER\n")
    assert codigo == 0 and "La base no cambió" in salida and taller.version() == "0.7.0"
    assert taller.sql("SELECT observaciones FROM equipos") == [("x",)]


def test_primera_vez_con_archivos_modificados_conecta_pero_no_actualiza(taller):
    (taller.raiz / "run.bat").write_text("rem cambiado en el taller\n")
    antes = (taller.huellas(), taller.huellas(programa=True))
    codigo, salida = taller.correr("primera-vez", "SI\nSI\n")
    assert codigo == 1 and "run.bat" in salida and "modificados" in salida
    assert (taller.huellas(), taller.huellas(programa=True)) == antes and taller.version() == "0.7.0"


def test_primera_vez_sin_conexion_o_carpeta_equivocada_no_deja_rastros(taller, tmp_path):
    antes = (taller.huellas(), taller.huellas(programa=True))
    taller.github.rename(tmp_path / "sin_internet")
    codigo, salida = taller.correr("primera-vez", "SI\nSI\n")
    assert codigo == 1 and "¿Hay Internet?" in salida and not (taller.raiz / ".git").exists()
    assert (taller.huellas(), taller.huellas(programa=True)) == antes
    (tmp_path / "otra").mkdir()
    taller.raiz = tmp_path / "otra"
    codigo, salida = taller.correr("primera-vez", "SI\nSI\n")
    assert codigo == 1 and "no parece ser la de SERMAR" in salida and list(taller.raiz.iterdir()) == []


def test_no_corre_en_una_copia_de_desarrollo(taller):
    taller.raiz = taller.trabajo
    git(taller.trabajo, "checkout", "-q", "-b", "otra-rama")
    codigo, salida = taller.correr("actualizar", "SI\n")
    assert codigo == 1 and "copia de desarrollo" in salida


def test_nunca_usa_git_clean_ni_cierra_programas():
    fuente = (RAIZ / "scripts/actualizar.py").read_text(encoding="utf-8")
    assert '"clean"' not in fuente and "taskkill" not in fuente and "terminate(" not in fuente
    for bat in ("actualizar.bat", "scripts/volver_atras.bat", "scripts/primera_vez.bat"):
        texto = (RAIZ / bat).read_text(encoding="ascii").lower()                  # solo ASCII: lo lee cmd
        assert "git clean" not in texto and "taskkill" not in texto and "del " not in texto
