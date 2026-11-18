"""Migración 0005 ante cortes: atomicidad, detección de restos de un intento anterior y recuperación segura.

Todo sobre bases TEMPORALES (fixture `sistema`), nunca sobre data\\ ni la base del taller. Datos ficticios.
SQLite no abre por sí solo una transacción antes de un CREATE: estas pruebas simulan los dos casos posibles,
(a) un error en el medio de la migración (debe volver atrás entera) y (b) restos que quedaron de un corte sin
transacción (deben detectarse y, solo si es seguro, limpiarse)."""
import importlib.util

import pytest
from alembic import command
from alembic.operations import Operations
from sqlalchemy import text

from app.core import db as dbmod
from app.core.config import BASE_DIR
from app.core.migraciones import _config, revision_actual
from app.models.constantes import Rol
from app.services import asignaciones, entidades, equipos, licencias, ordenes, usuarios, vehiculos

_ruta = BASE_DIR / "migrations" / "versions" / "0005_tarifadas_y_certificados.py"
_spec = importlib.util.spec_from_file_location("migracion_0005", _ruta)
m0005 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0005)

TABLAS_PREVIAS = ("entidades", "licencias", "vehiculos", "equipos", "asignaciones", "precintos", "ordenes_trabajo",
                  "usuarios")


def _esquema() -> set[tuple]:
    with dbmod.get_engine().connect() as con:
        filas = con.execute(text("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
        return {(t, n, tb, " ".join((s or "").split())) for t, n, tb, s in filas}


def _contar() -> dict:
    with dbmod.get_engine().connect() as con:
        return {t: con.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in TABLAS_PREVIAS}


def _salud() -> None:
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert con.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert con.execute(text("PRAGMA foreign_keys")).scalar() == 1          # quedaron encendidas


def _objetos_0005() -> set[str]:
    nombres = set(m0005.COLUMNAS) | set(m0005.NOMBRES_INDICES) | set(m0005.NOMBRES_TRIGGERS)
    return {n for _, n, _, _ in _esquema() if n in nombres}


@pytest.fixture()
def base(sistema):
    """Base temporal con datos previos (esquema 0004) y las definiciones reales que crea la 0005."""
    with dbmod.session_scope() as db:
        admin = usuarios.crear_usuario(db, username="admin", password="Clave-Segura-1", nombre_completo="Admin",
                                       rol=Rol.ADMIN)
        for n in (1, 2):
            t = entidades.crear(db, {"nombre": "Prueba", "apellido": f"Titular{n}"})
            lic = licencias.crear(db, {"numero": f"7{n}", "titular_id": t.id, "fecha_alta": "2020-01-01"})
            v = vehiculos.crear(db, {"patente": f"ZZ{n}{n}{n}ZZ"})
            e = equipos.crear(db, {"id_reloj": f"9000{n}"})
            a = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e.id, fecha="2024-01-01", actor=admin,
                                     precinto_numero=f"80000{n}", agregar=True)
            o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(a.id)}, admin)
            ordenes.registrar_cambio_precinto(db, o, f"81000{n}", None, None, admin)
    # Estas pruebas son de la 0005: se fija esa revisión como destino (las migraciones posteriores no cuentan).
    command.downgrade(_config(), "0005")
    head = _esquema()
    with dbmod.get_engine().connect() as con:                 # SQL real de cada objeto de la 0005, en orden
        sql = {n: s for n, s in con.execute(text("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"))}
    command.downgrade(_config(), "0004")
    assert revision_actual() == "0004" and not _objetos_0005()
    return {"head": head, "previo": _esquema(), "datos": _contar(), "sql": sql}


def _crear(base, nombres) -> None:
    """Simula un corte sin transacción: quedan creados solo estos objetos de la 0005."""
    with dbmod.get_engine().begin() as con:
        for nombre in nombres:
            con.exec_driver_sql(base["sql"][nombre])


def _completa(base) -> None:
    assert revision_actual() == "0005"
    assert _esquema() == base["head"]                         # idéntica a una migración sin cortes
    assert _contar() == base["datos"]                         # los datos previos intactos
    with dbmod.get_engine().connect() as con:
        assert m0005.verificar_estructura(con) == []
    _salud()


def _sin_cambios(base) -> None:
    assert revision_actual() == "0004"
    assert _contar() == base["datos"]
    _salud()


TABLAS = list(m0005.COLUMNAS)
INDICES = list(m0005.NOMBRES_INDICES)
TRIGGERS = list(m0005.NOMBRES_TRIGGERS)


# ------------------------------------------------------------------ (a) error en el medio: vuelve atrás entera

def _cortar_en(monkeypatch, metodo: str, cuando) -> None:
    original = getattr(Operations, metodo)
    llamadas = []

    def con_corte(self, *args, **kwargs):
        llamadas.append(args[0] if args else None)
        if cuando(llamadas):
            raise RuntimeError("corte simulado")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Operations, metodo, con_corte)


def _es_trigger(arg) -> bool:
    return isinstance(arg, str) and arg.startswith("CREATE TRIGGER")


@pytest.mark.parametrize("etapa", ["tablas", "indices", "triggers"])
def test_error_en_el_medio_no_deja_nada_a_medias_y_el_reintento_funciona(base, monkeypatch, etapa):
    if etapa == "tablas":                                    # después de crear 2 de las 4 tablas
        _cortar_en(monkeypatch, "create_table", lambda ll: len(ll) == 3)
    elif etapa == "indices":                                 # tablas e índices hechos, antes del primer trigger
        _cortar_en(monkeypatch, "execute", lambda ll: _es_trigger(ll[-1]))
    else:                                                    # con 4 triggers ya creados
        _cortar_en(monkeypatch, "execute", lambda ll: sum(map(_es_trigger, ll)) == 5)
    with pytest.raises(RuntimeError, match="corte simulado"):
        command.upgrade(_config(), "0005")
    assert _objetos_0005() == set() and _esquema() == base["previo"]      # ROLLBACK completo
    _sin_cambios(base)
    monkeypatch.undo()
    command.upgrade(_config(), "0005")                       # segundo intento
    _completa(base)


# ------------------------------------------------------------------ (b) restos de un corte sin transacción

@pytest.mark.parametrize("restos", [
    TABLAS[:2],                                              # después de crear algunas tablas
    TABLAS + INDICES,                                        # después de crear los índices
    TABLAS + INDICES + TRIGGERS[:3] + ["trg_ordenes_tarifada_no_borrar"],   # con algunos triggers
], ids=["algunas_tablas", "tablas_e_indices", "algunos_triggers"])
def test_restos_vacios_de_un_intento_anterior_se_limpian_y_se_completa(base, restos):
    _crear(base, restos)
    assert _objetos_0005() == set(restos)
    command.upgrade(_config(), "0005")                       # antes fallaba con «table already exists»
    _completa(base)


def test_segundo_intento_que_tambien_se_corta_no_empeora_el_estado(base, monkeypatch):
    restos = TABLAS + INDICES[:4]
    _crear(base, restos)
    _cortar_en(monkeypatch, "execute", lambda ll: sum(map(_es_trigger, ll)) == 2)
    with pytest.raises(RuntimeError, match="corte simulado"):
        command.upgrade(_config(), "0005")
    assert _objetos_0005() == set(restos)                    # la limpieza también volvió atrás
    _sin_cambios(base)
    monkeypatch.undo()
    command.upgrade(_config(), "0005")                       # tercer intento
    _completa(base)


def test_restos_con_datos_no_se_tocan(base):
    _crear(base, TABLAS[:2])
    with dbmod.get_engine().begin() as con:
        con.exec_driver_sql("INSERT INTO campanas_tarifa (nombre, nombre_normalizado, fecha_inicio, creado_en, "
                            "actualizado_en) VALUES ('Tarifada ficticia', 'tarifada ficticia', '2026-11-01', "
                            "'2026-11-01 10:00:00', '2026-11-01 10:00:00')")
    antes = _esquema()
    with pytest.raises(RuntimeError, match="campanas_tarifa ya tiene datos"):
        command.upgrade(_config(), "0005")
    assert _esquema() == antes                               # no se borró ni se creó nada
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT nombre FROM campanas_tarifa")).scalar() == "Tarifada ficticia"
    _sin_cambios(base)


def test_restos_con_otra_estructura_no_se_tocan(base):
    with dbmod.get_engine().begin() as con:
        con.exec_driver_sql("CREATE TABLE campana_items (id INTEGER PRIMARY KEY, otra TEXT)")
        con.exec_driver_sql(base["sql"]["trg_tarifada_eventos_no_borrar"].replace("tarifada_eventos",
                                                                                   "campana_items"))
    antes = _esquema()
    with pytest.raises(RuntimeError, match="campana_items existe con otra estructura"):
        command.upgrade(_config(), "0005")
    assert _esquema() == antes
    _sin_cambios(base)


def test_trigger_con_otra_definicion_no_se_reemplaza(base):
    with dbmod.get_engine().begin() as con:
        con.exec_driver_sql("CREATE TRIGGER trg_ordenes_tarifada_no_borrar BEFORE DELETE ON ordenes_trabajo "
                            "BEGIN SELECT 1; END")
    with pytest.raises(RuntimeError, match="trg_ordenes_tarifada_no_borrar existe con otra"):
        command.upgrade(_config(), "0005")
    _sin_cambios(base)


# ------------------------------------------------------------------ vuelta atrás

def test_vuelta_atras_despues_de_recuperar(base):
    _crear(base, TABLAS + INDICES)
    command.upgrade(_config(), "0005")
    _completa(base)
    command.downgrade(_config(), "0004")
    assert _esquema() == base["previo"] and _objetos_0005() == set()
    _sin_cambios(base)


def test_verificacion_final_detecta_estructura_incompleta(base):
    command.upgrade(_config(), "0005")
    with dbmod.get_engine().begin() as con:
        con.exec_driver_sql("DROP TRIGGER trg_ordenes_tarifada_estado")
        con.exec_driver_sql("DROP INDEX uq_campana_items_orden_id")
        problemas = m0005.verificar_estructura(con)
    assert any("trg_ordenes_tarifada_estado" in p for p in problemas)
    assert any("uq_campana_items_orden_id" in p or "índices distintos" in p for p in problemas)
