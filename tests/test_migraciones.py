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
                   "uq_asignaciones_licencia_vigente", "uq_asignaciones_equipo_vigente"):
        assert "WHERE" in sql[nombre].upper(), nombre
