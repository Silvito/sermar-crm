"""Migración 0006 (recepción digital): estructura, coherencia con los modelos, cortes y vuelta atrás.

Todo sobre bases TEMPORALES (fixture `sistema`), nunca sobre data\\ ni la base del taller. Datos ficticios.
Igual que en la 0005, la migración corre dentro de un SAVEPOINT: un error en cualquier punto (tablas, índices,
triggers o la fila de habilitación) vuelve atrás entero y el reintento funciona."""
import importlib.util

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core import db as dbmod
from app.core.config import BASE_DIR
from app.core.migraciones import _config, revision_actual
from app.models import Base
from app.models.constantes import Rol
from app.services import asignaciones, entidades, equipos, licencias, ordenes, usuarios, vehiculos

_ruta = BASE_DIR / "migrations" / "versions" / "0006_recepciones.py"
_spec = importlib.util.spec_from_file_location("migracion_0006", _ruta)
m0006 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0006)

TABLAS_PREVIAS = ("entidades", "licencias", "vehiculos", "equipos", "asignaciones", "precintos", "ordenes_trabajo",
                  "usuarios", "campanas_tarifa", "registro_actividad")
OBJETOS_0006 = set(m0006.TABLAS) | set(m0006.INDICES) | set(m0006.NOMBRES_TRIGGERS)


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


def _objetos_0006() -> set[str]:
    return {n for _, n, _, _ in _esquema() if n in OBJETOS_0006}


@pytest.fixture()
def base(sistema):
    """Base temporal con datos previos, llevada a la versión 0005 (como la del taller), y el esquema que deja la 0006."""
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
            ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(a.id)}, admin)
    command.downgrade(_config(), "0006")                     # el esquema que deja la 0006 (sin las posteriores)
    head = _esquema()
    command.downgrade(_config(), "0005")
    assert revision_actual() == "0005" and _objetos_0006() == set()
    return {"head": head, "previo": _esquema(), "datos": _contar()}


def _completa(b) -> None:
    assert revision_actual() == "0006"
    assert _esquema() == b["head"]                            # idéntica a una base creada de cero
    assert _contar() == b["datos"]                            # los datos previos intactos
    with dbmod.get_engine().connect() as con:
        assert m0006.verificar_estructura(con) == []
    _salud()


def _sin_cambios(b) -> None:
    assert revision_actual() == "0005"
    assert _esquema() == b["previo"] and _objetos_0006() == set()
    assert _contar() == b["datos"]
    _salud()


RECEPCION = ("INSERT INTO recepciones (licencia_informada, licencia_normalizada, patente_informada, "
             "patente_normalizada, nombre_informado, nombre_normalizado, telefono_informado, telefono_normalizado, "
             "relacion, aviso_version, aviso_texto, aviso_sha256, aviso_aceptado_en, coincidencias, comprobante_sha256, "
             "estado, telefono_contacto, creado_en, actualizado_en) VALUES ('71', '71', 'ZZ111ZZ', 'ZZ111ZZ', "
             "'Prueba Entregador', 'prueba entregador', '297 499-0001', '2974990001', 'titular', 'v', 'aviso', "
             "'0000', '2026-11-18 10:00:00', '{}', :c, 'pendiente', '2974990001', '2026-11-18 10:00:00', "
             "'2026-11-18 10:00:00')")


def _recepcion(con, comprobante=None) -> int:
    con.execute(text(RECEPCION), {"c": comprobante})
    return con.execute(text("SELECT max(id) FROM recepciones")).scalar()


# ------------------------------------------------------------------ estructura

def test_upgrade_desde_0005_crea_todo_y_no_toca_lo_anterior(base):
    command.upgrade(_config(), "0006")
    _completa(base)
    with dbmod.get_engine().connect() as con:
        columnas = {t: {f[1]: (f[2].upper(), bool(f[3])) for f in con.execute(text(f'PRAGMA table_info("{t}")'))}
                    for t in m0006.TABLAS}
        indices = {f[1]: bool(f[2]) for t in m0006.TABLAS for f in con.execute(text(f'PRAGMA index_list("{t}")'))
                   if not f[1].startswith("sqlite_")}
        claves = {(t, f[2], f[3], f[6]) for t in m0006.TABLAS
                  for f in con.execute(text(f'PRAGMA foreign_key_list("{t}")'))}
        cols_indice = {i: [f[2] for f in con.execute(text(f'PRAGMA index_info("{i}")'))] for i in indices}
    assert set(columnas["recepcion_habilitacion"]) == {"id", "habilitada", "cambiado_en", "cambiado_por_id"}
    assert columnas["recepcion_habilitacion"]["habilitada"] == ("BOOLEAN", True)
    assert columnas["recepciones"]["comprobante_sha256"] == ("VARCHAR(64)", False)
    assert columnas["recepciones"]["telefono_contacto"] == ("VARCHAR(10)", True)
    for original in m0006.ORIGINALES:
        assert original in columnas["recepciones"]
    assert set(indices) == set(m0006.INDICES)
    assert {i for i, unico in indices.items() if unico} == set(m0006.UNICOS)
    assert cols_indice["uq_recepciones_comprobante_sha256"] == ["comprobante_sha256"]
    assert cols_indice["uq_recepciones_orden_id"] == ["orden_id"]
    assert claves == {
        ("recepciones", "entidades", "entidad_id", "NO ACTION"),
        ("recepciones", "licencias", "licencia_id", "NO ACTION"),
        ("recepciones", "ordenes_trabajo", "orden_id", "NO ACTION"),
        ("recepciones", "usuarios", "ot_generada_por_id", "SET NULL"),
        ("recepciones", "recepciones", "posible_duplicado_de_id", "NO ACTION"),
        ("recepciones", "usuarios", "revisado_por_id", "SET NULL"),
        ("recepciones", "vehiculos", "vehiculo_id", "NO ACTION"),
        ("recepcion_eventos", "recepciones", "recepcion_id", "NO ACTION"),
        ("recepcion_eventos", "usuarios", "usuario_id", "SET NULL"),
        ("recepcion_habilitacion", "usuarios", "cambiado_por_id", "SET NULL"),
    }
    assert {n for t, n, _, _ in _esquema() if t == "trigger"} >= set(m0006.NOMBRES_TRIGGERS)


def test_habilitacion_una_sola_fila_y_empieza_deshabilitada(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT id, habilitada, cambiado_en, cambiado_por_id FROM recepcion_habilitacion")
                           ).all() == [(1, 0, None, None)]
    for sql in ("INSERT INTO recepcion_habilitacion (id, habilitada) VALUES (2, 1)",       # CHECK id = 1
                "INSERT INTO recepcion_habilitacion (id, habilitada) VALUES (1, 1)",       # clave primaria
                "UPDATE recepcion_habilitacion SET id = 2"):
        with pytest.raises(IntegrityError), dbmod.get_engine().begin() as con:
            con.execute(text(sql))
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT count(*), max(habilitada) FROM recepcion_habilitacion")).one() == (1, 0)


def test_indice_unico_del_comprobante(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        _recepcion(con, "a" * 64)
        _recepcion(con, None)
        _recepcion(con, None)                                   # sin comprobante (cargas internas): se permiten varias
    with pytest.raises(IntegrityError, match="comprobante_sha256"), dbmod.get_engine().begin() as con:
        _recepcion(con, "a" * 64)
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT count(*) FROM recepciones")).scalar() == 3


@pytest.mark.parametrize("sql, mensaje", [
    ("UPDATE recepciones SET estado = 'inventado'", "CHECK"),
    (RECEPCION.replace("'titular'", "'otro'").replace(":c", "NULL"), "CHECK"),    # «otro» sin detalle
    ("UPDATE recepciones SET licencia_id = 999999", "FOREIGN KEY"),
    ("INSERT INTO recepcion_eventos (recepcion_id, tipo, fecha, usuario_nombre) "
     "VALUES (1, 'inventado', '2026-11-18', 'x')", "CHECK"),
])
def test_restricciones(base, sql, mensaje):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        _recepcion(con)
    with pytest.raises(IntegrityError, match=mensaje), dbmod.get_engine().begin() as con:
        con.execute(text(sql))


def test_triggers_de_conservacion(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        rid = _recepcion(con, "b" * 64)
        con.execute(text("INSERT INTO recepcion_eventos (recepcion_id, tipo, fecha, usuario_nombre) "
                         "VALUES (:r, 'recibida', '2026-11-18 10:00:00', 'formulario')"), {"r": rid})
        con.execute(text("UPDATE recepciones SET estado = 'para_revisar' WHERE id = :r"), {"r": rid})   # sí se puede
    prohibidas = [("DELETE FROM recepciones", "no se borran"),
                  ("UPDATE recepcion_eventos SET detalle = 'x'", "no se modifica"),
                  ("DELETE FROM recepcion_eventos", "no se borra")]
    prohibidas += [(f"UPDATE recepciones SET {c} = {c}", "originales") for c in m0006.ORIGINALES]
    for sql, mensaje in prohibidas:
        with pytest.raises(Exception, match=mensaje), dbmod.get_engine().begin() as con:
            con.execute(text(sql))
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT count(*) FROM recepciones")).scalar() == 1
        assert con.execute(text("SELECT count(*) FROM recepcion_eventos")).scalar() == 1
        assert con.execute(text("SELECT comprobante_sha256 FROM recepciones")).scalar() == "b" * 64


TABLAS_POSTERIORES = {"certificados_precinto"}      # las crean migraciones posteriores a la 0006 (0007)


def _hasta_0006(objeto, nombre, tipo, reflejado, comparado) -> bool:
    tabla = nombre if tipo == "table" else getattr(getattr(objeto, "table", None), "name", None)
    return tabla not in TABLAS_POSTERIORES


def test_migracion_y_modelos_coinciden(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().connect() as con:
        diferencias = compare_metadata(MigrationContext.configure(con, opts={"include_object": _hasta_0006}),
                                       Base.metadata)
    assert diferencias == []
    assert {"recepciones", "recepcion_eventos", "recepcion_habilitacion"} <= set(Base.metadata.tables)
    for tabla in m0006.TABLAS:
        assert {i.name for i in Base.metadata.tables[tabla].indexes} <= set(m0006.INDICES)


# ------------------------------------------------------------------ cortes: vuelve atrás entera y el reintento funciona

def _cortar_en(monkeypatch, metodo: str, cuando) -> None:
    original = getattr(Operations, metodo)
    llamadas = []

    def con_corte(self, *args, **kwargs):
        llamadas.append(args[0] if args else None)
        if cuando(llamadas):
            raise RuntimeError("corte simulado")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Operations, metodo, con_corte)


def _empieza(arg, prefijo: str) -> bool:
    return isinstance(arg, str) and arg.startswith(prefijo)


CORTES = {
    "segunda_tabla": ("create_table", lambda ll: len(ll) == 2),
    "tercera_tabla": ("create_table", lambda ll: len(ll) == 3),
    "fila_habilitacion": ("execute", lambda ll: _empieza(ll[-1], "INSERT INTO recepcion_habilitacion")),
    "primer_trigger": ("execute", lambda ll: _empieza(ll[-1], "CREATE TRIGGER")),
    "ultimo_trigger": ("execute", lambda ll: sum(_empieza(x, "CREATE TRIGGER") for x in ll) == 4),
}


@pytest.mark.parametrize("etapa", sorted(CORTES))
def test_error_en_el_medio_no_deja_nada_a_medias_y_el_reintento_funciona(base, monkeypatch, etapa):
    metodo, cuando = CORTES[etapa]
    _cortar_en(monkeypatch, metodo, cuando)
    with pytest.raises(RuntimeError, match="corte simulado"):
        command.upgrade(_config(), "0006")
    _sin_cambios(base)                                          # ROLLBACK completo
    monkeypatch.undo()
    command.upgrade(_config(), "0006")
    _completa(base)


def test_falla_de_la_verificacion_final_no_deja_nada(base, monkeypatch):
    """Todo creado, pero la verificación final falla (se simula en el último paso, antes de confirmar)."""
    original = Operations.execute

    def falla_al_confirmar(self, sql, *a, **k):
        if _empieza(sql, "RELEASE migracion_0006"):
            raise m0006.MigracionInterrumpida("La migración 0006 no quedó completa (simulado)")
        return original(self, sql, *a, **k)
    monkeypatch.setattr(Operations, "execute", falla_al_confirmar)
    with pytest.raises(Exception, match="no quedó completa"):
        command.upgrade(_config(), "0006")
    _sin_cambios(base)


def test_tablas_de_un_intento_anterior_detienen_sin_tocar_nada(base):
    with dbmod.get_engine().begin() as con:
        con.exec_driver_sql("CREATE TABLE recepcion_habilitacion (id INTEGER PRIMARY KEY, habilitada BOOLEAN)")
        con.exec_driver_sql("INSERT INTO recepcion_habilitacion VALUES (1, 1)")
    antes = _esquema()
    with pytest.raises(Exception, match="intento anterior"):
        command.upgrade(_config(), "0006")
    assert _esquema() == antes and revision_actual() == "0005"
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("SELECT habilitada FROM recepcion_habilitacion")).scalar() == 1   # intacta


def test_verificar_estructura_detecta_faltantes(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        assert m0006.verificar_estructura(con) == []
        con.exec_driver_sql("DROP TRIGGER trg_recepciones_no_borrar")
        con.exec_driver_sql("DROP INDEX uq_recepciones_comprobante_sha256")
        con.exec_driver_sql("CREATE INDEX uq_recepciones_comprobante_sha256 ON recepciones (comprobante_sha256)")
        con.exec_driver_sql("DELETE FROM recepcion_habilitacion")
        problemas = " | ".join(m0006.verificar_estructura(con))
    assert "trg_recepciones_no_borrar" in problemas
    assert "uq_recepciones_comprobante_sha256 no es único" in problemas
    assert "exactamente una fila" in problemas


# ------------------------------------------------------------------ vuelta atrás

def test_downgrade_en_base_vacia_vuelve_exacto_a_0005(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:                    # la habilitación cambiada no impide volver atrás
        con.exec_driver_sql("UPDATE recepcion_habilitacion SET habilitada = 1")
    command.downgrade(_config(), "0005")
    _sin_cambios(base)
    command.upgrade(_config(), "0006")                         # y se puede volver a subir
    _completa(base)


def test_downgrade_con_recepciones_se_niega_sin_perder_nada(base):
    command.upgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        rid = _recepcion(con, "c" * 64)
        con.execute(text("INSERT INTO recepcion_eventos (recepcion_id, tipo, fecha, usuario_nombre) "
                         "VALUES (:r, 'recibida', '2026-11-18 10:00:00', 'formulario')"), {"r": rid})
        con.exec_driver_sql("UPDATE recepcion_habilitacion SET habilitada = 1")
    antes = _esquema()
    with dbmod.get_engine().connect() as con:
        filas = {t: con.execute(text(f"SELECT * FROM {t}")).all() for t in m0006.TABLAS}
    with pytest.raises(Exception, match="tiene datos"):
        command.downgrade(_config(), "0005")
    assert revision_actual() == "0006" and _esquema() == antes
    with dbmod.get_engine().connect() as con:
        assert {t: con.execute(text(f"SELECT * FROM {t}")).all() for t in m0006.TABLAS} == filas
    _salud()


def test_downgrade_cortado_en_el_medio_no_deja_nada_a_medias(base, monkeypatch):
    command.upgrade(_config(), "0006")
    antes = _esquema()
    _cortar_en(monkeypatch, "drop_table", lambda ll: len(ll) == 2)    # ya se borró recepcion_habilitacion
    with pytest.raises(RuntimeError, match="corte simulado"):
        command.downgrade(_config(), "0005")
    assert revision_actual() == "0006" and _esquema() == antes
    monkeypatch.undo()
    command.downgrade(_config(), "0005")
    _sin_cambios(base)
