"""Alembic ejecutado desde el propio sistema."""
from __future__ import annotations

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from app.core.config import BASE_DIR
from app.core.db import get_engine
from app.core.errores import ErrorMigracion


def _config() -> Config:
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    return cfg


def revision_actual() -> str | None:
    with get_engine().connect() as conexion:
        return MigrationContext.configure(conexion).get_current_revision()


def revision_head() -> str | None:
    return ScriptDirectory.from_config(_config()).get_current_head()


def revisiones_conocidas() -> set[str]:
    script = ScriptDirectory.from_config(_config())
    return {rev.revision for rev in script.walk_revisions()}


def hay_pendientes() -> bool:
    return revision_actual() != revision_head()


def upgrade_to_head() -> None:
    actual = revision_actual()
    if actual is not None and actual not in revisiones_conocidas():
        raise ErrorMigracion(
            "La base de datos pertenece a una versión más nueva de SERMAR que la instalada. "
            "Actualice el programa antes de abrir estos datos."
        )
    command.upgrade(_config(), "head")
