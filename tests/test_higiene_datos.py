"""Higiene de datos: los archivos versionados no deben contener datos personales reales.

Este archivo NO contiene ningún dato real. Funciona con dos mecanismos:

1. Reglas de «espacio ficticio» (siempre activas). Los datos de ejemplo de las pruebas deben ser
   reconociblemente inventados:
   - Patentes: empiezan con «ZZ», o sus tres números son iguales (111, 222…), o son 000 o 123.
   - Números de 5 a 7 cifras entre comillas en las pruebas (ID_RELOJ, precintos): empiezan con 8 o 9
     (rangos reservados para pruebas: relojes 90001…, precintos 800001…).
   Una patente, un reloj o un precinto copiado del Excel real casi nunca cumple estas reglas.

   - CUIT/CUIL: ninguno válido (con dígito verificador correcto) en los archivos revisados. Los datos fiscales del
     taller que imprime el certificado viven SOLO en app/services/certificado_pdf.py; las pruebas usan esas constantes.
   - Teléfonos argentinos: los de ejemplo llevan «499» después del código de área (p. ej. 297 499-0001).
   - Documentos de Word (.doc y .docx) en cualquier carpeta que se publique: se extrae su texto y se aplican las
     mismas reglas; además, un .docx no puede tener autor, último editor, empresa ni responsable en sus metadatos.
   - Planillas (.xls, .xlsx, .xlsm, .ods) no se publican (el Excel de clientes tiene datos reales).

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


_CUIT = re.compile(r"(?<![\d-])(\d{2})[- ]?(\d{8})[- ]?(\d)(?![\d-])")
_TELEFONO = re.compile(r"(?<![\w.:/])\+?\d[\d \-]{7,17}\d(?![\w.:/])")
WORD = (".doc", ".docx")
PLANILLAS = (".xls", ".xlsx", ".xlsm", ".ods")


def _publicables() -> list[Path]:
    """Lo que se publicaría: archivos versionados y nuevos aún sin confirmar (sin los ignorados por .gitignore)."""
    try:
        salida = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                                cwd=RAIZ, capture_output=True, text=True, check=True).stdout.splitlines()
        rutas = [RAIZ / r for r in salida]
    except (OSError, subprocess.CalledProcessError):           # sin git: se recorre el árbol
        rutas = [p for p in RAIZ.rglob("*") if ".venv" not in p.parts and "data" not in p.parts]
    return [p for p in rutas if p.is_file() and p.resolve() != ESTE_ARCHIVO]


def _archivos_versionados() -> list[Path]:
    """Archivos de texto publicables en tests/, docs/ y los .md de la raíz, más los Word de cualquier carpeta."""
    elegidos = []
    for p in _publicables():
        rel = p.relative_to(RAIZ).as_posix()
        if p.suffix.lower() in WORD:
            elegidos.append(p)
        elif rel.startswith(("tests/", "docs/")) or (p.parent == RAIZ and p.suffix == ".md"):
            if p.suffix in (".py", ".md", ".txt", ".csv", ".json", ".html"):
                elegidos.append(p)
    return elegidos


def texto_word(p: Path) -> str:
    """Texto de un .docx (XML dentro del ZIP, metadatos incluidos) o de un .doc (tramos de texto del binario)."""
    if p.suffix.lower() == ".docx":
        import zipfile
        with zipfile.ZipFile(p) as z:
            partes = [z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml")]
        return "\n".join(re.sub(r"<[^>]+>", " ", x) for x in partes)
    crudo = p.read_bytes()
    tramos = [m.group().decode("utf-16-le") for m in re.finditer(rb"(?:[\x20-\x7e\xa0-\xff]\x00){4,}", crudo)]
    tramos += [m.group().decode("cp1252") for m in re.finditer(rb"[\x20-\x7e\xa0-\xff]{4,}", crudo)]
    return "\n".join(tramos)


def metadatos_docx(p: Path) -> dict[str, str]:
    """Autor, último editor, empresa y responsable de un .docx (vacíos si no tiene)."""
    import zipfile
    campos = {}
    with zipfile.ZipFile(p) as z:
        for parte in ("docProps/core.xml", "docProps/app.xml"):
            if parte in z.namelist():
                xml = z.read(parte).decode("utf-8", "ignore")
                for etiqueta in ("dc:creator", "cp:lastModifiedBy", "Company", "Manager"):
                    m = re.search(rf"<{etiqueta}>([^<]*)</{etiqueta}>", xml)
                    if m and m.group(1).strip():
                        campos[etiqueta] = m.group(1).strip()
    return campos


def _lineas(p: Path):
    texto = texto_word(p) if p.suffix.lower() in WORD else p.read_text(encoding="utf-8")
    for n, linea in enumerate(texto.splitlines(), 1):
        yield n, linea


def cuit_valido(prefijo: str, cuerpo: str, verificador: str) -> bool:
    if prefijo not in ("20", "23", "24", "27", "30", "33", "34"):
        return False
    digitos = [int(c) for c in prefijo + cuerpo]
    resto = 11 - sum(d * w for d, w in zip(digitos, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2))) % 11
    esperado = {11: 0, 10: 9}.get(resto, resto)
    return esperado == int(verificador)


def telefono_real(candidato: str) -> str | None:
    """El número normalizado (10 cifras: área + abonado) si parece un teléfono argentino no ficticio."""
    cifras = re.sub(r"\D", "", candidato)
    if cifras.startswith("00"):
        cifras = cifras[2:]
    if cifras.startswith("54") and len(cifras) >= 12:
        cifras = cifras[2:].removeprefix("9")
    cifras = cifras.removeprefix("0")
    if len(cifras) == 12:
        for area in (2, 3, 4):
            if cifras[area:area + 2] == "15":
                cifras = cifras[:area] + cifras[area + 2:]
                break
    if len(cifras) != 10 or cifras[0] not in "123" or "499" in cifras:
        return None
    return cifras


def problemas_de_texto(lineas, nombre: str, en_pruebas: bool) -> list[str]:
    """Patentes, CUIT y teléfonos con forma real en un conjunto de líneas (para cualquier tipo de archivo)."""
    problemas = []
    for n, linea in lineas:
        for m in (_MERCOSUR_I if en_pruebas else _MERCOSUR).finditer(linea):
            if not _patente_ficticia(m.group(1), m.group(2)):
                problemas.append(f"{nombre}:{n} patente {_enmascarar(m.group(0))}")
        for m in _ANTIGUA.finditer(linea):
            if not _patente_ficticia(m.group(1), m.group(2)):
                problemas.append(f"{nombre}:{n} patente {_enmascarar(m.group(0))}")
        for m in _CUIT.finditer(linea):
            if cuit_valido(*m.groups()):
                problemas.append(f"{nombre}:{n} CUIT/CUIL {_enmascarar(m.group(0))}")
        for m in _TELEFONO.finditer(linea):
            if telefono_real(m.group(0)):
                problemas.append(f"{nombre}:{n} teléfono {_enmascarar(m.group(0))}")
    return problemas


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


def test_cuit_y_telefonos_de_ejemplo_son_ficticios():
    problemas = []
    for p in _archivos_versionados():
        en_pruebas = p.relative_to(RAIZ).parts[0] == "tests"
        problemas += [x for x in problemas_de_texto(_lineas(p), str(p.relative_to(RAIZ)), en_pruebas)
                      if "CUIT" in x or "teléfono" in x]
    assert not problemas, ("CUIT o teléfonos con forma real (los datos del taller van solo en "
                           "app/services/certificado_pdf.py; teléfonos de ejemplo con 499): " + "; ".join(problemas))


def test_documentos_word_publicables_sin_datos_ni_metadatos():
    problemas = []
    for p in _archivos_versionados():
        if p.suffix.lower() not in WORD:
            continue
        nombre = str(p.relative_to(RAIZ))
        problemas += problemas_de_texto(_lineas(p), nombre, False)
        if p.suffix.lower() == ".docx":
            problemas += [f"{nombre}: metadato {k} = {_enmascarar(v)}" for k, v in metadatos_docx(p).items()]
    assert not problemas, "Documentos de Word con datos que no deben publicarse: " + "; ".join(problemas)


def test_no_se_publican_planillas():
    planillas = [str(p.relative_to(RAIZ)) for p in _publicables() if p.suffix.lower() in PLANILLAS]
    assert not planillas, "Planillas que se publicarían (pueden tener datos reales): " + ", ".join(planillas)


def test_reglas_de_documentos_detectan_datos_con_forma_real(tmp_path):
    """Control de las reglas nuevas con valores GENERADOS acá (no reales)."""
    import zipfile
    base = "2" + "0" + "1" * 8
    cuit = next(f"{base[:2]}-{base[2:]}-{v}" for v in "0123456789" if cuit_valido(base[:2], base[2:], v))
    invalido = cuit[:-1] + str((int(cuit[-1]) + 1) % 10)
    telefono = "297 " + "0" * 3 + "-" + "0" * 4
    docx = tmp_path / "modelo.docx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:t>CUIT {cuit} TEL {telefono}</w:t></w:document>")
        z.writestr("docProps/core.xml", "<cp:coreProperties><dc:creator>Autor Inventado</dc:creator>"
                                        "<cp:lastModifiedBy></cp:lastModifiedBy></cp:coreProperties>")
        z.writestr("docProps/app.xml", "<Properties><Company>Empresa Inventada</Company></Properties>")
    hallado = problemas_de_texto(_lineas(docx), "modelo.docx", False)
    assert any("CUIT" in h for h in hallado) and any("teléfono" in h for h in hallado)
    assert set(metadatos_docx(docx)) == {"dc:creator", "Company"}
    doc = tmp_path / "modelo.doc"
    doc.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 16 + f"I.B. y CUIT {cuit}".encode("utf-16-le") + b"\x00\x00"
                    + f"TEL {telefono}".encode("cp1252"))
    hallado = problemas_de_texto(_lineas(doc), "modelo.doc", False)
    assert any("CUIT" in h for h in hallado) and any("teléfono" in h for h in hallado)
    assert not problemas_de_texto([(1, f"CUIT {invalido} tel 297 499-0001 0800 999 0001 2026-11-17")], "x", True)
