"""retirar los triggers de tarifadas sobre las ordenes de trabajo

El módulo «Tarifadas y certificados» se retiró en la 0.8.0. Los tres triggers que la 0005 puso sobre ordenes_trabajo
impedían cancelar, eliminar o retroceder una orden vinculada a una campaña: sin el módulo, esas órdenes vuelven a ser
órdenes comunes.

NO borra ni modifica tablas ni filas: campañas, renglones, certificados (de tarifa y de precintado) y su historial se
conservan, y sus propios triggers de conservación (0005 y 0007) siguen vigentes.

Todo corre dentro de un SAVEPOINT (ver 0005): si algo falla, no queda nada a medias y se puede reintentar.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-24
"""
from alembic import op
import sqlalchemy as sa


revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

# Copia textual de los triggers de la 0005 (para la vuelta atrás). No se importan: cada migración es independiente.
TRIGGERS = (
    "CREATE TRIGGER trg_ordenes_tarifada_no_borrar BEFORE DELETE ON ordenes_trabajo "
    "WHEN EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: no se puede eliminar'); END",
    "CREATE TRIGGER trg_ordenes_tarifada_no_cancelar BEFORE UPDATE OF estado ON ordenes_trabajo "
    "WHEN NEW.estado = 'cancelado' AND EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: no se puede cancelar'); END",
    "CREATE TRIGGER trg_ordenes_tarifada_estado BEFORE UPDATE OF estado ON ordenes_trabajo "
    "WHEN NEW.estado IS NOT OLD.estado AND NEW.estado NOT IN ('listo_para_entregar', 'entregado', 'cancelado') "
    "AND EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: solo puede estar lista para entregar o entregada'); END",
)
NOMBRES_TRIGGERS = tuple(sql.split()[2] for sql in TRIGGERS)


class MigracionInterrumpida(RuntimeError):
    """Estado de la base que no permite continuar con seguridad."""


def _presentes(con) -> set[str]:
    filas = con.execute(sa.text("SELECT name FROM sqlite_master WHERE type = 'trigger'"))
    return {nombre for (nombre,) in filas}


def upgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0008")
    antes = _presentes(con)
    for nombre in NOMBRES_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {nombre}")
    if _presentes(con) != antes - set(NOMBRES_TRIGGERS):
        raise MigracionInterrumpida("La migración 0008 no quedó completa: los triggers no son los esperados.")
    op.execute("RELEASE migracion_0008")


def downgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0008_atras")
    for nombre, sql in zip(NOMBRES_TRIGGERS, TRIGGERS):
        op.execute(f"DROP TRIGGER IF EXISTS {nombre}")
        op.execute(sql)
    if not set(NOMBRES_TRIGGERS) <= _presentes(con):
        raise MigracionInterrumpida("La vuelta atrás de la migración 0008 no quedó completa.")
    op.execute("RELEASE migracion_0008_atras")
