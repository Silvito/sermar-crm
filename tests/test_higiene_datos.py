"""Higiene de datos: los archivos versionados no deben contener datos personales reales.

Este archivo NO contiene ningún dato real. Funciona con dos mecanismos:

1. Reglas de «espacio ficticio» (siempre activas). Los datos de ejemplo de las pruebas deben ser
   reconociblemente inventados:
   - Patentes: empiezan con «ZZ», o sus tres números son iguales (111, 222…), o son 000 o 123.
   - Números de 5 a 7 cifras entre comillas en las pruebas (ID_RELOJ, precintos): empiezan con 8 o 9
     (rangos reservados para pruebas: relojes 90001…, precintos 800001…).
   Una patente, un reloj o un precinto copiado del Excel real casi nunca cumple estas reglas.

   - CUIT/CUIL: ninguno válido (con dígito verificador correcto) y teléfonos argentinos solo de ejemplo: llevan «499»
     justo después del código de área (p. ej. 297 499-0001, 11 4999-0001). Esta regla revisa TODO archivo de texto
     publicable (código de app/, plantillas, JavaScript, CSS, documentación, scripts, configuración versionable como
     .env.example o alembic.ini), docstrings y comentarios incluidos. Los datos del taller que imprime el certificado
     NO están en el código: van en la configuración local data/config/taller.json, que no se versiona.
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


_CUIT = re.compile(r"(?<![\d-])(\d{2})[-. ]?(\d{8})[-. ]?(\d)(?![\d-])")
_TELEFONO = re.compile(r"(?<![\w.:/])\+?\(?\d[\d \-()]{7,17}\d(?![\w.:/])")
WORD = (".doc", ".docx")
PLANILLAS = (".xls", ".xlsx", ".xlsm", ".ods")
# Tipos de archivo publicables que se leen como texto (sufijo "" = .gitignore, LICENSE, etc.).
TEXTO = ("", ".py", ".md", ".txt", ".csv", ".json", ".html", ".htm", ".js", ".css", ".ini", ".toml", ".cfg", ".bat",
         ".cmd", ".ps1", ".sh", ".mako", ".example", ".yml", ".yaml", ".sql", ".xml", ".svg")
# Binarios que pueden publicarse sin revisar su contenido (imágenes y fuentes de la interfaz).
BINARIOS_PERMITIDOS = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".woff", ".woff2", ".ttf")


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


def seleccionar_textos(raiz: Path, rutas: list[Path]) -> tuple[list[Path], list[Path]]:
    """-> (archivos de texto a revisar, archivos de tipo desconocido). Los Word se revisan aparte."""
    textos, desconocidos = [], []
    for p in rutas:
        sufijo = p.suffix.lower()
        if sufijo in TEXTO:
            textos.append(p)
        elif sufijo not in WORD + PLANILLAS + BINARIOS_PERMITIDOS:
            desconocidos.append(p)
    return textos, desconocidos


def _textos_publicables() -> list[Path]:
    """TODOS los archivos de texto publicables (app/, plantillas, docs, scripts, configuración, pruebas)."""
    return seleccionar_textos(RAIZ, _publicables())[0]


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
    if len(cifras) != 10 or cifras[0] not in "123" or _telefono_ficticio(cifras):
        return None
    return cifras


def _telefono_ficticio(cifras: str) -> bool:
    """Ficticio = el abonado empieza con 499 (código de área de 2, 3 o 4 cifras). Un 499 en otro lugar no alcanza."""
    return any(cifras[area:area + 3] == "499" for area in (2, 3, 4))


def valores_conocidos(valores: list[str], lineas, nombre: str) -> list[str]:
    """Renglones donde aparece alguno de los valores (comparación sin tildes, mayúsculas ni signos: «297 000-0000»
    y «2970000000» coinciden). Nunca muestra el valor hallado."""
    normales = [v for v in (_normalizar(x) for x in valores) if len(v) >= 4]   # muy cortos: coincidencias casuales
    problemas = []
    for n, linea in lineas:
        cantidad = sum(1 for v in normales if v in _normalizar(linea))
        if cantidad:
            problemas.append(f"{nombre}:{n} ({cantidad} valor/es de la lista)")
    return problemas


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


def revisar_lista(ruta: Path) -> list[str]:
    """Renglones publicables donde aparece algún valor de esa lista (que tiene que estar fuera del repositorio)."""
    lista = ruta.expanduser().resolve()
    assert RAIZ not in lista.parents, "La lista de datos reales debe estar FUERA del repositorio"
    valores = [linea.split("#", 1)[0] for linea in lista.read_text(encoding="utf-8").splitlines()]
    assert any(len(_normalizar(v)) >= 4 for v in valores), "La lista local está vacía"
    problemas = []
    for p in _textos_publicables() + [x for x in _publicables() if x.suffix.lower() in WORD]:
        problemas += valores_conocidos(valores, _lineas(p), p.relative_to(RAIZ).as_posix())
    return problemas


def test_lista_local_de_datos_reales_no_aparece(tmp_path):
    """La revisión completa, siempre, con listas inventadas; y además con la lista real si está configurada."""
    lista = tmp_path / "lista.txt"
    lista.write_text("# comentario: Comodoro Rivadavia\nTitular Inexistente Qwxzk\n", encoding="utf-8")
    assert revisar_lista(lista) == []
    lista.write_text("COMODORO  rivadavia   # está en la documentación\n", encoding="utf-8")
    hallados = revisar_lista(lista)
    assert any(h.startswith("CLAUDE.md:") for h in hallados) and not any("omodoro" in h for h in hallados)
    lista.write_text("# solo comentarios\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="vacía"):
        revisar_lista(lista)
    with pytest.raises(AssertionError, match="FUERA"):
        revisar_lista(RAIZ / "lista.txt")
    if real := os.environ.get("SERMAR_HIGIENE_LISTA"):
        problemas = revisar_lista(Path(real))
        assert not problemas, "Aparecen datos de la lista local: " + "; ".join(problemas)


def cuit_y_telefonos(rutas: list[Path], raiz: Path) -> list[str]:
    """CUIT/CUIL válidos y teléfonos con forma real en los archivos dados (cualquier carpeta, docstrings incluidos)."""
    problemas = []
    for p in rutas:
        en_pruebas = p.relative_to(raiz).parts[0] == "tests"
        problemas += [x for x in problemas_de_texto(_lineas(p), p.relative_to(raiz).as_posix(), en_pruebas)
                      if "CUIT" in x or "teléfono" in x]
    return problemas


def test_cuit_y_telefonos_de_ejemplo_son_ficticios():
    revisados = {p.relative_to(RAIZ).as_posix() for p in _textos_publicables()}
    for imprescindible in ("app/services/telefonos.py", "app/services/certificado_pdf.py",
                           "app/templates/ordenes/detalle.html", "app/static/js/app.js", "docs/decisiones.md",
                           "README.md", ".env.example", "alembic.ini", "tests/conftest.py"):
        assert imprescindible in revisados, imprescindible                   # el alcance no se achica sin querer
    problemas = cuit_y_telefonos(_textos_publicables(), RAIZ)
    assert not problemas, ("CUIT o teléfonos con forma real (los datos del taller van en la configuración local "
                           "data/config/taller.json; teléfonos de ejemplo con 499 después del código de área): "
                           + "; ".join(problemas))


def test_todo_archivo_publicable_tiene_un_tipo_conocido():
    """Un tipo nuevo de archivo no puede quedar afuera de la revisión sin que nadie lo decida."""
    _, desconocidos = seleccionar_textos(RAIZ, _publicables())
    assert not desconocidos, ("Archivos publicables de un tipo que la higiene no revisa (agregarlo a TEXTO o a "
                              "BINARIOS_PERMITIDOS): " + ", ".join(str(p.relative_to(RAIZ)) for p in desconocidos))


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


def _cuit_generado(prefijo: str = "20", cuerpo: str = "1" * 8) -> str:
    """CUIT con dígito verificador correcto, armado acá (no es de nadie conocido)."""
    return next(f"{prefijo}-{cuerpo}-{v}" for v in "0123456789" if cuit_valido(prefijo, cuerpo, v))


def test_detecta_datos_introducidos_en_cualquier_archivo_publicable(tmp_path):
    """Regresión: un teléfono con forma real en un docstring de app/ pasaba sin aviso (solo se revisaban tests/ y
    docs/). Valores GENERADOS acá; ninguno es real."""
    area, abonado = "297", "0" * 7                                    # 297 000-0000: forma real, no lleva 499
    formatos = [f"{area} {abonado[:3]}-{abonado[3:]}", f"0{area} 15 {abonado[:3]} {abonado[3:]}",
                f"+54 9 {area} {abonado[:3]} {abonado[3:]}", f"549{area}{abonado}", f"({area}) {abonado[:3]}-{abonado[3:]}",
                f"{area}{abonado}"]
    cuit = _cuit_generado()
    plantados = {
        "app/services/servicio.py": '"""Acepta: ' + ", ".join(f"«{f}»" for f in formatos) + '."""\n',
        "app/templates/ordenes/pantalla.html": f'<input placeholder="ej. {formatos[0]}">\n',
        "app/static/js/app.js": f"// contacto {formatos[1]}\n",
        "docs/manual.md": f"CUIT del taller: {cuit}\n",
        ".env.example": f"# SERMAR_CUIT={cuit.replace('-', '')}\n",
        "alembic.ini": f"# cuit {cuit.replace('-', '.')}\n",
        "scripts/tarea.bat": f"rem tel {formatos[2]}\n",
    }
    for rel, contenido in plantados.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(contenido, encoding="utf-8")
    textos, desconocidos = seleccionar_textos(tmp_path, [tmp_path / r for r in plantados])
    assert not desconocidos and len(textos) == len(plantados)
    hallados = cuit_y_telefonos(textos, tmp_path)
    for rel in plantados:
        assert any(h.startswith(f"{rel}:") for h in hallados), rel
    assert sum(h.startswith("app/services/servicio.py:1 teléfono") for h in hallados) == len(formatos)
    assert not any(cuit in h or abonado in h for h in hallados)       # los mensajes enmascaran el valor


def test_no_marca_ejemplos_ficticios_ni_numeros_comunes():
    """Sin falsos positivos con lo que normalmente hay en el código y la documentación."""
    cuit_malo = _cuit_generado()[:-1] + str((int(_cuit_generado()[-1]) + 1) % 10)
    limpio = [(1, "Teléfonos: 297 499-0001, 0297 15 499 0001, +54 9 297 499 0001, 5492974990001, 11 4999-0001"),
              (2, f"CUIT {cuit_malo} (dígito verificador incorrecto) · 0800 999 0001"),
              (3, "versión 0.5.0 · 2026-11-17 23:28 · puerto 8000 · precinto 810001 · reloj 90001 · $ 1.250.000,00"),
              (4, "sha256 9f86d081884c7d65 · https://wa.me/5492974990001 · id_reloj=90001 · 100000 centavos")]
    assert cuit_y_telefonos_de_lineas(limpio) == []
    assert not _telefono_ficticio("2974004990")                       # un 499 fuera de lugar no lo hace ficticio
    assert cuit_y_telefonos_de_lineas([(1, "tel 297 400-4990")])


def cuit_y_telefonos_de_lineas(lineas) -> list[str]:
    return [x for x in problemas_de_texto(lineas, "x", False) if "CUIT" in x or "teléfono" in x]


def test_lista_de_valores_conocidos_detecta_sin_mostrar_el_valor():
    """La comparación contra valores conocidos (la misma que usa SERMAR_HIGIENE_LISTA), con una lista FICTICIA."""
    conocidos = ["Calle Inventada 0", "297 000-0000", "Taller Ficticio", "ab"]          # «ab»: corto, se ignora
    lineas = [(1, 'DIRECCION = "CALLE INVENTADA 0"'), (2, "tel: 2970000000"), (3, "nada que ver"),
              (4, "taller   ficticio s.r.l."), (5, "abrir")]
    hallados = valores_conocidos(conocidos, lineas, "app/x.py")
    assert hallados == ["app/x.py:1 (1 valor/es de la lista)", "app/x.py:2 (1 valor/es de la lista)",
                        "app/x.py:4 (1 valor/es de la lista)"]
    assert not any("0000" in h or "nventada" in h for h in hallados)


def test_tipos_de_archivo_desconocidos_se_informan(tmp_path):
    rutas = [tmp_path / "a.py", tmp_path / ".gitignore", tmp_path / "logo.png", tmp_path / "datos.sqlite",
             tmp_path / "copia.zip", tmp_path / "modelo.doc"]
    textos, desconocidos = seleccionar_textos(tmp_path, rutas)
    assert [p.name for p in textos] == ["a.py", ".gitignore"]
    assert [p.name for p in desconocidos] == ["datos.sqlite", "copia.zip"]
