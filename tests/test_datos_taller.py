"""Datos del taller del certificado: configuración local (data/config/taller.json), nunca en el código versionado.

Todas las pruebas usan la carpeta de datos TEMPORAL del fixture `sistema` y valores FICTICIOS.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from app.core.errores import ErrorValidacion
from app.services import certificado_pdf
from tests.conftest import TALLER_PRUEBA, escribir_taller

RAIZ = Path(__file__).resolve().parents[1]
DATOS_PDF = {"numero": "2026-0001", "fecha": "01/12/2026", "observaciones": "CAMBIO DE TARIFA"}

# Otra configuración ficticia, distinta de TALLER_PRUEBA: prueba que el PDF toma lo configurado.
OTRO_TALLER = {
    "nombre": "Otro Taller Inventado",
    "subtitulo": "de Persona Imaginaria",
    "habilitacion": "111/11",
    "direccion": "Pasaje Ficticio 22",
    "telefono": "11 4999-0002",
    "ingresos_brutos": "1111-1",
    "cuit": "30-11111111-0",
}


def _encabezado(taller: dict) -> list[bytes]:
    """Los textos del encabezado tal como se imprimen (mayúsculas, cp1252)."""
    textos = [taller["nombre"], taller["subtitulo"], f"HABILITACIÓN MUNICIPAL N.º {taller['habilitacion']}",
              f"{taller['direccion']}  ·  TEL. {taller['telefono']}  ·  I.B. {taller['ingresos_brutos']}  ·  "
              f"CUIT {taller['cuit']}"]
    return [t.upper().encode("cp1252") for t in textos]


# ------------------------------------------------------------------ 1 y 4: genera con la configuración local

def test_el_pdf_se_genera_con_la_configuracion_local(sistema):
    pdf = certificado_pdf.generar(DATOS_PDF)
    assert pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF")
    for texto in _encabezado(TALLER_PRUEBA):
        assert texto in pdf, texto


def test_el_pdf_cambia_si_cambia_la_configuracion(sistema):
    escribir_taller(sistema, OTRO_TALLER)
    pdf = certificado_pdf.generar(DATOS_PDF)
    for texto in _encabezado(OTRO_TALLER):
        assert texto in pdf, texto
    for texto in _encabezado(TALLER_PRUEBA):
        assert texto not in pdf, texto


def test_espacios_extra_de_la_configuracion_no_se_imprimen(sistema):
    escribir_taller(sistema, {**TALLER_PRUEBA, "direccion": "  Calle   Inventada 0  "})
    assert certificado_pdf.datos_taller().direccion == "Calle Inventada 0"


# ------------------------------------------------------------------ 3: nada del taller queda en el servicio

def test_los_datos_del_taller_no_estan_en_el_servicio(sistema):
    for viejo in ("NOMBRE", "SUBNOMBRE", "HABILITACION", "DIRECCION", "TELEFONO", "IB", "CUIT"):
        assert not hasattr(certificado_pdf, viejo), viejo
    assert set(certificado_pdf.CAMPOS_TALLER) == set(TALLER_PRUEBA)
    fuente = Path(certificado_pdf.__file__).read_text(encoding="utf-8")
    assert "taller.json" in fuente
    sistema.taller_file.unlink()                                  # sin configuración, el certificado sale sin esos datos
    pdf = certificado_pdf.generar(DATOS_PDF)
    for texto in _encabezado(TALLER_PRUEBA):
        assert texto not in pdf, texto
    assert certificado_pdf.faltantes_taller() == list(certificado_pdf.CAMPOS_TALLER.values())


# ------------------------------------------------------------------ 2: configuración faltante o mal escrita

def test_sin_archivo_de_configuracion_avisa_claramente(sistema):
    sistema.taller_file.unlink()
    with pytest.raises(ErrorValidacion) as error:
        certificado_pdf.datos_taller()
    mensaje = error.value.mensaje
    assert "Faltan los datos del taller" in mensaje and "no existe el archivo" in mensaje
    assert str(sistema.taller_file) in mensaje and "docs/taller.ejemplo.json" in mensaje
    assert "No se generó" in mensaje


@pytest.mark.parametrize("faltan", [["cuit"], ["telefono", "direccion"], list(TALLER_PRUEBA)])
def test_campos_faltantes_o_vacios_se_nombran(sistema, faltan):
    datos = {k: v for k, v in TALLER_PRUEBA.items() if k not in faltan[:1]}   # el primero falta del todo
    for clave in faltan[1:]:
        datos[clave] = "   "                                                    # los demás, vacíos
    escribir_taller(sistema, datos)
    with pytest.raises(ErrorValidacion, match="Faltan datos del taller") as error:
        certificado_pdf.datos_taller()
    mensaje = error.value.mensaje
    for clave in TALLER_PRUEBA:
        assert (f"{clave} (" in mensaje) == (clave in faltan), clave
    for clave, valor in TALLER_PRUEBA.items():                    # los mensajes nunca muestran los valores
        if clave not in faltan:
            assert valor not in mensaje, clave


@pytest.mark.parametrize("contenido", ["{no es json", "[1, 2]", '"texto"', ""])
def test_configuracion_danada_avisa_sin_generar(sistema, contenido):
    sistema.taller_file.write_text(contenido, encoding="utf-8")
    with pytest.raises(ErrorValidacion, match="datos del taller") as error:
        certificado_pdf.datos_taller()
    assert "No se generó" in error.value.mensaje


@pytest.mark.parametrize("contenido", ["{no es json", "[1, 2]", "", '{"cuit": 5}'])
def test_el_certificado_sale_igual_con_la_configuracion_danada(sistema, contenido):
    sistema.taller_file.write_text(contenido, encoding="utf-8")
    assert certificado_pdf.generar(DATOS_PDF).startswith(b"%PDF-1.4")


def test_el_certificado_usa_los_datos_del_taller_que_haya(sistema):
    escribir_taller(sistema, {"nombre": "Taller Ficticio", "cuit": "20-00000000-0"})
    pdf = certificado_pdf.generar(DATOS_PDF)
    assert b"TALLER FICTICIO" in pdf and b"(CUIT 20-00000000-0)" in pdf and b"TEL." not in pdf
    assert "HABILITACIÓN".encode("cp1252") not in pdf
    assert len(certificado_pdf.faltantes_taller()) == 5


def test_valores_que_no_son_texto_cuentan_como_faltantes(sistema):
    escribir_taller(sistema, {**TALLER_PRUEBA, "cuit": 20000000000, "telefono": None})
    with pytest.raises(ErrorValidacion, match="cuit .*telefono|telefono .*cuit"):
        certificado_pdf.datos_taller()


def test_caracteres_no_imprimibles_en_la_configuracion(sistema):
    escribir_taller(sistema, {**TALLER_PRUEBA, "direccion": "Calle Inventada \U0001F600"})
    with pytest.raises(ErrorValidacion, match="no se pueden imprimir: direccion") as error:
        certificado_pdf.datos_taller()
    assert "\U0001F600" not in error.value.mensaje


# ------------------------------------------------------------------ 7: la configuración local no se publica

def _git(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=RAIZ, capture_output=True, text=True)
    except OSError:
        pytest.skip("git no está disponible")


def test_la_configuracion_local_esta_excluida_de_git():
    if _git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("no es un repositorio git")
    assert _git("check-ignore", "-q", "data/config/taller.json").returncode == 0
    assert _git("ls-files", "--", "data", "*taller.json").stdout.strip() == ""     # nada versionado
    assert _git("check-ignore", "-q", "docs/taller.ejemplo.json").returncode == 1  # el modelo sí se publica


def test_el_modelo_publicado_no_tiene_datos_y_no_sirve_tal_cual(sistema):
    modelo = json.loads((RAIZ / "docs/taller.ejemplo.json").read_text(encoding="utf-8"))
    assert set(modelo) == set(certificado_pdf.CAMPOS_TALLER)
    assert all(v == "" for v in modelo.values())                  # vacío: nada que se imprima por error
    escribir_taller(sistema, modelo)
    with pytest.raises(ErrorValidacion, match="Faltan datos del taller"):
        certificado_pdf.datos_taller()
