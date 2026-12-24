"""Importador: usa una planilla FICTICIA que reproduce los problemas del Excel real."""
import hashlib
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import (Asignacion, AlertaRevision, Entidad, Equipo, ImportFila, Licencia, LicenciaTitular,
                        Precinto, PropiedadEquipo, Vehiculo)
from app.services import importacion as imp
from app.services.backup import listar_backups

ENC = ["LICENCIA", "ID_RELOJ", "MARCA_RELOJ", "TITULAR", "PRECINTO", "AUTO_MARCA", "PATENTE"]
FILAS = [
    [5000, 1001, None, "perez juan", 900001, "toyota etios", "AA111AA"],         # limpia
    [5001, 1002, "fulmar", "GOMEZ ANA", 900003, "fiat cronos", "AB222CD"],        # marca reconocida; precinto repetido (no avisa)
    [5002, 7777, None, "lopez rosa", 900003, "logan", "AC333EF"],                 # ID_RELOJ repetido (con la siguiente)
    [5003, 7777, "f", "ruiz luis", None, "corsa", "AD444GH"],                     # repetido + marca dudosa
    [5004, "h1234", None, "perez juan", None, "onix", "AE 5 FG77"],               # id con letra, titular repetido, patente rara
    [5005, 1006, None, "ficticia zoe", None, "chev onix", "AF666IJ"],             # licencia repetida
    [5005, 1006, None, "ficticia zoe", None, "chevrolett onix", "AF666IJ"],
    [5006, 1007, None, "vega mario", None, "ka", "AG777KL"],                      # patente repetida con la siguiente
    [5007, 1008, None, "diaz nora", 900008, "voyage", "ag777kl"],
    [None, None, None, None, None, None, None],                                   # fila vacía
    [5008, None, None, "sosa pedro", None, None, None],                           # sin reloj ni auto
]


def hacer_excel(filas=FILAS, hoja="verdaderos", extra_hojas=True):
    wb = Workbook()
    ws = wb.active
    ws.title = hoja
    ws.append(ENC + [None] * 5)
    for f in filas:
        ws.append(f)
    if extra_hojas:
        wb.create_sheet("otra").append(["x"])
    b = BytesIO()
    wb.save(b)
    return b.getvalue()


@pytest.fixture()
def lote(db, admin):
    contenido = hacer_excel()
    l = imp.guardar_archivo(db, "Clientes.xlsx", contenido, admin)
    db.commit()
    return l


def analizar(db, lote, admin):
    _, _, _, mapeo = imp.vista_previa(lote, "verdaderos")
    res = imp.analizar(db, lote, "verdaderos", mapeo, admin)
    db.commit()
    return res


def estados(db, lote):
    return {f.numero_fila: f for f in db.scalars(select(ImportFila).where(ImportFila.lote_id == lote.id))}


def contar(db, modelo):
    return db.scalar(select(func.count()).select_from(modelo))


def test_archivo_original_intacto_y_copia_de_trabajo(db, admin, sistema):
    contenido = hacer_excel()
    l = imp.guardar_archivo(db, "../../Clientes.xlsx", contenido, admin)
    copia = sistema.data / l.archivo_ruta
    assert copia.parent == sistema.imports and copia.read_bytes() == contenido
    assert l.archivo_sha256 == hashlib.sha256(contenido).hexdigest()
    imp.analizar(db, l, "verdaderos", imp.sugerir_mapeo(ENC), admin)
    db.commit()
    assert copia.read_bytes() == contenido                       # analizar no toca el archivo


def test_rechaza_extension_y_vacios(db, admin):
    with pytest.raises(ErrorValidacion):
        imp.guardar_archivo(db, "x.exe", b"abc", admin)
    with pytest.raises(ErrorValidacion):
        imp.guardar_archivo(db, "x.xlsx", b"", admin)


def test_hojas_columnas_y_mapeo_automatico(lote):
    assert imp.listar_hojas(lote) == ["verdaderos", "otra"]
    enc, muestra, total, mapeo = imp.vista_previa(lote, "verdaderos")
    assert enc == ENC and total == len(FILAS)                  # columnas vacías del final recortadas
    assert mapeo == {c: i for i, c in enumerate(["licencia", "id_reloj", "marca_reloj", "titular", "precinto", "auto_marca", "patente"])}


def test_analisis_clasifica_cada_fila(db, lote, admin):
    res = analizar(db, lote, admin)
    f = estados(db, lote)
    assert f[3].estado == "ok" and f[3].mensajes is None          # 'fulmar' es alias seguro: sin avisos
    assert f[12].estado == "ok"                                   # licencia sin reloj ni auto: válida
    assert f[2].estado == "advertencia"                           # 'perez juan' se repite como titular
    assert [m["codigo"] for m in f[2].mensajes] == ["titular_similar"]
    assert f[4].estado == f[5].estado == "advertencia"            # ID_RELOJ repetido
    assert {m["codigo"] for m in f[5].mensajes} >= {"id_reloj_repetido", "marca_dudosa"}
    assert {m["codigo"] for m in f[6].mensajes} >= {"id_reloj_formato", "titular_similar", "patente_formato"}
    assert f[7].estado == f[8].estado == "retenida"               # licencia repetida
    assert f[9].estado == f[10].estado == "retenida"              # patente repetida
    assert f[11].estado == "vacia"
    assert res["por_estado"] == {"ok": 2, "advertencia": 4, "retenida": 4, "vacia": 1}


def test_valores_originales_se_conservan(db, lote, admin):
    analizar(db, lote, admin)
    f = estados(db, lote)
    assert f[5].datos["marca_reloj"] == "f"                       # tal cual vino
    assert f[3].datos["titular"] == "GOMEZ ANA"
    assert f[2].datos["licencia"] == "5000"                       # 5000.0 de Excel -> "5000"


def test_analizar_no_modifica_datos_reales(db, lote, admin):
    analizar(db, lote, admin)
    assert contar(db, Licencia) == 0 and contar(db, Vehiculo) == 0 and contar(db, Equipo) == 0
    assert contar(db, Entidad) == 1                              # solo SERMAR


def test_confirmar_importa_solo_lo_valido(db, lote, admin):
    analizar(db, lote, admin)
    creado = imp.confirmar(db, lote, admin)
    nums = set(db.scalars(select(Licencia.numero)))
    assert nums == {"5000", "5001", "5002", "5003", "5004", "5008"}      # 5005, 5006 y 5007 quedan retenidas
    assert creado["licencias"] == 6
    assert contar(db, Entidad) == 1 + 6                          # SERMAR + titulares; ninguno fusionado
    sermar = db.scalar(select(Entidad).where(Entidad.es_propia.is_(True)))
    assert db.scalar(select(LicenciaTitular).where(LicenciaTitular.entidad_id == sermar.id)) is None
    # Regla del taller: el dueño de cada taxímetro es el titular de su licencia (5 equipos con titular)
    props = db.scalars(select(PropiedadEquipo)).all()
    assert len(props) == 5 and all(p.origen == "importado" and p.fecha_inicio is None for p in props)
    for p in props:
        asig = db.scalar(select(Asignacion).where(Asignacion.equipo_id == p.equipo_id))
        tit = db.scalar(select(LicenciaTitular).where(LicenciaTitular.licencia_id == asig.licencia_id))
        assert p.entidad_id == tit.entidad_id
    perez = db.scalars(select(Entidad).where(Entidad.nombre_normalizado == "PEREZ JUAN")).all()
    assert len(perez) == 2                                       # mismo nombre = dos personas separadas + aviso


def test_importacion_no_inventa_fechas_y_marca_origen(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    for modelo, campo in ((LicenciaTitular, "fecha_inicio"), (Asignacion, "fecha_inicio"), (Precinto, "fecha_colocacion")):
        filas = db.scalars(select(modelo)).all()
        assert filas and all(getattr(x, campo) is None and x.origen == "importado" for x in filas)


def test_precinto_importado_es_el_vigente(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    p = db.scalar(select(Precinto).where(Precinto.numero == "900001"))
    assert p.fecha_retiro is None and p.equipo.id_reloj == "1001"


def test_id_reloj_repetido_se_importa_separado_con_alerta(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    repetidos = db.scalars(select(Equipo).where(Equipo.id_reloj == "7777")).all()
    assert len(repetidos) == 2 and all(e.requiere_revision for e in repetidos)
    assert db.scalar(select(func.count()).select_from(AlertaRevision).where(AlertaRevision.tipo == "id_reloj_repetido")) == 2


def test_marca_normalizada_solo_si_es_segura(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    marcas = {e.id_reloj: e.marca for e in db.scalars(select(Equipo))}
    assert marcas["1002"] == "FUL-MAR" and marcas["7777"] in (None, "F") and marcas["1001"] is None


def test_hace_backup_antes_de_importar(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    assert any(b.tipo == "preimportacion" for b in listar_backups())
    assert lote.backup_previo and lote.backup_previo.startswith("sermar_preimportacion_")


def test_importacion_es_transaccional(db, lote, admin, monkeypatch):
    analizar(db, lote, admin)
    original = imp.svc_equipos.detectar_id_reloj_repetido
    llamadas = {"n": 0}

    def falla_a_mitad(db_, equipo):
        llamadas["n"] += 1
        if llamadas["n"] == 3:
            raise RuntimeError("fallo simulado")
        return original(db_, equipo)

    monkeypatch.setattr(imp.svc_equipos, "detectar_id_reloj_repetido", falla_a_mitad)
    with pytest.raises(RuntimeError):
        imp.confirmar(db, lote, admin)
    with dbmod.get_sessionmaker()() as limpia:
        assert contar(limpia, Licencia) == 0 and contar(limpia, Equipo) == 0 and contar(limpia, Entidad) == 1
        assert limpia.get(type(lote), lote.id).estado == "analizado"      # puede reintentarse


def test_no_se_importa_dos_veces_ni_sin_analizar(db, lote, admin):
    with pytest.raises(ErrorValidacion, match="analizar"):
        imp.confirmar(db, lote, admin)
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    with pytest.raises(ErrorValidacion):
        imp.confirmar(db, lote, admin)


def test_reimportar_corregido_omite_lo_existente(db, admin):
    l1 = imp.guardar_archivo(db, "a.xlsx", hacer_excel(), admin)
    imp.analizar(db, l1, "verdaderos", imp.sugerir_mapeo(ENC), admin)
    imp.confirmar(db, l1, admin)
    corregido = [f for f in FILAS if f[0] != 5005 or f[6] != "AF666IJ"] + [[5005, 1006, None, "ficticia zoe", None, "chev onix", "AF666IJ"]]
    l2 = imp.guardar_archivo(db, "b.xlsx", hacer_excel(corregido), admin)
    res = imp.analizar(db, l2, "verdaderos", imp.sugerir_mapeo(ENC), admin)
    assert res["por_estado"]["existente"] >= 5 and res["por_estado"].get("ok", 0) + res["por_estado"].get("advertencia", 0) == 1
    imp.confirmar(db, l2, admin)
    assert "5005" in set(db.scalars(select(Licencia.numero)))
    assert contar(db, Licencia) == 7


def test_informe_csv(db, lote, admin):
    analizar(db, lote, admin)
    imp.confirmar(db, lote, admin)
    texto = imp.informe_csv(db, lote).decode("utf-8-sig")
    assert "retenida" in texto and "5005" in texto and "importada" in texto and "ID_RELOJ 7777".replace("ID_RELOJ ", "") in texto


def test_csv_con_punto_y_coma(db, admin):
    csv_bytes = "LICENCIA;ID_RELOJ;TITULAR;PATENTE\n6000;55;Roca Ines;ZZ111ZZ\n".encode("latin-1")
    l = imp.guardar_archivo(db, "c.csv", csv_bytes, admin)
    enc, filas = imp.leer_hoja(l, None)
    assert enc == ["LICENCIA", "ID_RELOJ", "TITULAR", "PATENTE"] and filas[0][1][0] == "6000"
    imp.analizar(db, l, None, imp.sugerir_mapeo(enc), admin)
    assert imp.confirmar(db, l, admin)["licencias"] == 1


def test_mapeo_invalido(db, lote, admin):
    with pytest.raises(ErrorValidacion, match="Licencia"):
        imp.analizar(db, lote, "verdaderos", {"id_reloj": 1}, admin)
    with pytest.raises(ErrorValidacion, match="dos campos"):
        imp.analizar(db, lote, "verdaderos", {"licencia": 0, "id_reloj": 0}, admin)
