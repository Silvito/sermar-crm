from alembic import context

from app.core.db import get_engine
from app.models import Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = get_engine()
    with engine.connect() as conexion:
        # SQLite: para recrear tablas (batch) las claves foráneas deben estar apagadas.
        conexion.exec_driver_sql("PRAGMA foreign_keys=OFF")
        try:
            context.configure(
                connection=conexion,
                target_metadata=target_metadata,
                render_as_batch=True,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
            conexion.commit()
        except BaseException:
            conexion.rollback()          # lo que haya quedado abierto de la migración que falló
            raise
        finally:
            # Siempre se vuelven a encender (aunque la migración falle): la conexión vuelve al pool y la usa la app.
            conexion.exec_driver_sql("PRAGMA foreign_keys=ON")
        problemas = conexion.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        if problemas:
            raise RuntimeError(f"La migración dejó claves foráneas inconsistentes: {problemas[:5]}")


if context.is_offline_mode():
    raise RuntimeError("Modo offline no soportado")
run_migrations_online()
