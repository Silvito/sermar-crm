"""Higiene de datos: los archivos versionados no deben contener datos personales reales.

Este archivo NO contiene ningún dato real. Funciona con dos mecanismos:

1. Reglas de «espacio ficticio» (siempre activas). Los datos de ejemplo de las pruebas deben ser
   reconociblemente inventados:
   - Patentes: empiezan con «ZZ», o sus tres números son iguales (111, 222…), o son 000 o 123.
   - Números de 5 a 7 cifras entre comillas en las pruebas (ID_RELOJ, precintos): empiezan con 8 o 9
     (rangos reservados para pruebas: relojes 90001…, precintos 800001…).
   Una patente, un reloj o un precinto copiado del Excel real casi nunca cumple estas reglas.

2. Lista local de datos reales (opcional). Si la variable de entorno SERMAR_HIGIENE_LISTA apunta a un
   archivo de texto FUERA del repositorio (un valor por línea; las líneas con «#» se ignoran), se
   verifica que ninguno de esos valores aparezca en los archivos versionados. Sirve para nombres de
   titulares, que no se pueden detectar con reglas. Ese archivo nunca se versiona.

Los mensajes de error muestran el archivo y la línea, con el valor enmascarado.
"""
from __future__ import annotations

import os
import re
import subprocess
import unicodedata
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
ESTE_ARCHIVO = Path(__file__).resolve()

# Mercosur (AA 123 BB) en cualquier caja dentro de las pruebas; en documentación solo en mayúsculas.
_MERCOSUR_I = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2})[ -]?(\d{3})[ -]?([A-Za-z]{2})(?![A-Za-z0-9])")
_MERCOSUR = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2})[ -]?(\d{3})[ -]?([A-Z]{2})(?![A-Za-z0-9])")
_ANTIGUA = re.compile(r"(?<![A-Za-z0-9])([A-Z]{3}) ?(\d{3})(?![A-Za-z0-9])")
_NUMERO_LARGO = re.compile(r"""["'](\d{5,7})["']""")


def _archivos_versionados() -> list[Path]:
    """Archivos de texto versionados (y nuevos aún sin confirmar) en tests/, docs/ y los .md de la raíz."""
    try:
        salida = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                                cwd=RAIZ, capture_output=True, text=True, check=True).stdout.splitlines()
        rutas = [RAIZ / r for r in salida]
    except (OSError, subprocess.CalledProcessError):           # sin git: se recorre el árbol
        rutas = [p for p in RAIZ.rglob("*") if ".venv" not in p.parts and "data" not in p.parts]
    elegidos = []
    for p in rutas:
        rel = p.relative_to(RAIZ).as_posix()
        if p.resolve() == ESTE_ARCHIVO or not p.is_file():
            continue
        if rel.startswith(("tests/", "docs/")) or (p.parent == RAIZ and p.suffix == ".md"):
            if p.suffix in (".py", ".md", ".txt", ".csv", ".json", ".html"):
                elegidos.append(p)
    return elegidos


def _lineas(p: Path):
    for n, linea in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        yield n, linea


def _enmascarar(valor: str) -> str:
    return valor[:1] + "*" * (len(valor) - 1)


def _patente_ficticia(letras_ini: str, numeros: str) -> bool:
    return (letras_ini.upper().startswith("ZZ") or len(set(numeros)) == 1 or numeros in ("123",))


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^0-9a-z]", "", sin_tildes.lower())


def test_hay_archivos_para_revisar():
    nombres = {p.name for p in _archivos_versionados()}
    assert "conftest.py" in nombres and "test_web.py" in nombres


def test_patentes_de_ejemplo_son_ficticias():
    problemas = []
    for p in _archivos_versionados():
        en_pruebas = p.relative_to(RAIZ).parts[0] == "tests"
        for n, linea in _lineas(p):
            for m in (_MERCOSUR_I if en_pruebas else _MERCOSUR).finditer(linea):
                if not _patente_ficticia(m.group(1), m.group(2)):
                    problemas.append(f"{p.relative_to(RAIZ)}:{n} {_enmascarar(m.group(0))}")
            for m in _ANTIGUA.finditer(linea):
                if not _patente_ficticia(m.group(1), m.group(2)):
                    problemas.append(f"{p.relative_to(RAIZ)}:{n} {_enmascarar(m.group(0))}")
    assert not problemas, ("Patentes que no parecen ficticias (use ZZ…, o números repetidos como 111): "
                           + "; ".join(problemas))


def test_relojes_y_precintos_de_ejemplo_estan_en_rango_ficticio():
    problemas = []
    for p in _archivos_versionados():
        if p.suffix != ".py":
            continue
        for n, linea in _lineas(p):
            for m in _NUMERO_LARGO.finditer(linea):
                if m.group(1)[0] not in "89":
                    problemas.append(f"{p.relative_to(RAIZ)}:{n} {_enmascarar(m.group(1))}")
    assert not problemas, ("Números de 5 a 7 cifras fuera del rango de prueba (relojes 9xxxx, precintos "
                           "8xxxxx/9xxxxx): " + "; ".join(problemas))


def test_las_reglas_detectan_datos_con_forma_real():
    """Control de las propias reglas, con valores generados (no reales)."""
    assert _patente_ficticia("ZZ", "481") and _patente_ficticia("AB", "777") and _patente_ficticia("AB", "123")
    assert not _patente_ficticia("AB", "481")
    assert _MERCOSUR_I.search("vehículo ab 481 cd") and _ANTIGUA.search("patente ABC 481")
    assert not _ANTIGUA.search("sha256") and _NUMERO_LARGO.search('id_reloj="48153"')


def test_lista_local_de_datos_reales_no_aparece():
    ruta = os.environ.get("SERMAR_HIGIENE_LISTA")
    if not ruta:
        pytest.skip("Sin SERMAR_HIGIENE_LISTA: no se contrasta contra una lista local de datos reales")
    lista = Path(ruta).expanduser().resolve()
    assert RAIZ not in lista.parents, "La lista de datos reales debe estar FUERA del repositorio"
    valores = []
    for linea in lista.read_text(encoding="utf-8").splitlines():
        v = _normalizar(linea.split("#", 1)[0])
        if len(v) >= 4:                         # valores muy cortos darían coincidencias casuales
            valores.append(v)
    assert valores, "La lista local está vacía"
    problemas = []
    for p in _archivos_versionados():
        for n, linea in _lineas(p):
            normal = _normalizar(linea)
            cantidad = sum(1 for v in valores if v in normal)
            if cantidad:
                problemas.append(f"{p.relative_to(RAIZ)}:{n} ({cantidad} valor/es de la lista)")
    assert not problemas, "Aparecen datos de la lista local: " + "; ".join(problemas)
