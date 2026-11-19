from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from app.core import db as dbmod
from app.core.migraciones import hay_pendientes, revision_actual, revision_head
from app.models import Base


def test_esquema_creado_por_migraciones(sistema):
    tablas = set(inspect(dbmod.get_engine()).get_table_names())
    esperadas = set(Base.metadata.tables) | {"alembic_version"}
    assert esperadas <= tablas
    assert revision_actual() == revision_head() and not hay_pendientes()


def test_modelos_y_migraciones_coinciden(sistema):
    with dbmod.get_engine().connect() as con:
        ctx = MigrationContext.configure(con, opts={"compare_type": True})
        assert compare_metadata(ctx, Base.metadata) == []


def test_indices_parciales_existen(sistema):
    with dbmod.get_engine().connect() as con:
        sql = {r[0]: r[1] for r in con.execute(text("SELECT name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"))}
    for nombre in ("uq_licencia_titulares_vigente", "uq_propiedad_equipo_vigente",
                   "uq_precintos_vigente", "uq_asignaciones_equipo_vigente"):
        assert "WHERE" in sql[nombre].upper(), nombre


# Triggers de conservación (migración 0005). Lista escrita a mano a propósito (no se importa de la migración): si una
# migración futura recrea una de estas tablas en modo batch y no vuelve a crear sus triggers, esta prueba falla.
TRIGGERS_ESPERADOS = {
    "ordenes_trabajo": {"trg_ordenes_tarifada_no_borrar", "trg_ordenes_tarifada_no_cancelar",
                        "trg_ordenes_tarifada_estado"},
    "certificados": {"trg_certificados_no_borrar", "trg_certificados_datos_fijos", "trg_certificados_reemplazado_fijo"},
    "tarifada_eventos": {"trg_tarifada_eventos_no_modificar", "trg_tarifada_eventos_no_borrar"},
    # Migración 0006 (recepción digital)
    "recepciones": {"trg_recepciones_no_borrar", "trg_recepciones_datos_originales"},
    "recepcion_eventos": {"trg_recepcion_eventos_no_modificar", "trg_recepcion_eventos_no_borrar"},
    # Migración 0007 (certificados de precintado)
    "certificados_precinto": {"trg_certificados_precinto_no_borrar", "trg_certificados_precinto_datos_fijos",
                              "trg_certificados_precinto_anulado_fijo"},
}


def test_triggers_de_conservacion_presentes(sistema):
    with dbmod.get_engine().connect() as con:
        filas = con.execute(text("SELECT tbl_name, name FROM sqlite_master WHERE type='trigger'")).fetchall()
    encontrados = {}
    for tabla, nombre in filas:
        encontrados.setdefault(tabla, set()).add(nombre)
    for tabla, esperados in TRIGGERS_ESPERADOS.items():
        faltan = esperados - encontrados.get(tabla, set())
        assert not faltan, (f"Faltan triggers en {tabla}: {sorted(faltan)}. Una migración que recrea la tabla "
                            "(modo batch) debe volver a crearlos (ver migrations/versions/0005_*.py).")
