"""certificados de precintado (CP-AAAA-0001)

Solo AGREGA una tabla nueva (certificados_precinto) con sus índices y triggers. No modifica columnas, datos ni
triggers de las tablas existentes.

Triggers de conservación:
  - un certificado de precintado no se borra;
  - sus datos emitidos (número, motivo, vínculos, copia de los datos, PDF y huella) no cambian;
  - la anulación se registra una sola vez: un certificado anulado ya no se modifica.

Igual que la 0006: corre dentro de un SAVEPOINT (transacción real en SQLite: un error o un corte no deja nada a
medias) y al terminar verifica tabla, índices y triggers. Si encuentra la tabla de un intento anterior, se detiene
sin tocar nada. La vuelta atrás se niega si hay certificados emitidos (son constancias).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-19 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

TABLA = "certificados_precinto"
CAMPOS_FIJOS = ("numero", "motivo", "fecha_emision", "licencia_id", "equipo_id", "entidad_id", "precinto_id",
                "precinto_anterior_id", "reemplaza_id", "datos", "pdf", "sha256")
TRIGGERS = (
    "CREATE TRIGGER trg_certificados_precinto_no_borrar BEFORE DELETE ON certificados_precinto "
    "BEGIN SELECT RAISE(ABORT, 'Los certificados de precintado no se borran: se anulan con motivo'); END",
    f"CREATE TRIGGER trg_certificados_precinto_datos_fijos BEFORE UPDATE OF {', '.join(CAMPOS_FIJOS)} "
    "ON certificados_precinto "
    "BEGIN SELECT RAISE(ABORT, 'Un certificado de precintado emitido no se modifica'); END",
    "CREATE TRIGGER trg_certificados_precinto_anulado_fijo BEFORE UPDATE ON certificados_precinto "
    "WHEN OLD.anulado_en IS NOT NULL "
    "BEGIN SELECT RAISE(ABORT, 'Un certificado de precintado anulado no se modifica'); END",
)
NOMBRES_TRIGGERS = tuple(sql.split()[2] for sql in TRIGGERS)
INDICES = ("uq_certificados_precinto_activo", "uq_certificados_precinto_reemplaza",
           "ix_certificados_precinto_equipo_id", "ix_certificados_precinto_entidad_id")
UNICOS = ("uq_certificados_precinto_activo", "uq_certificados_precinto_reemplaza")


class MigracionInterrumpida(RuntimeError):
    """Estado de la base que no permite continuar con seguridad."""


def _existe(con, tipo: str, nombre: str) -> bool:
    return con.execute(sa.text("SELECT 1 FROM sqlite_master WHERE type = :t AND name = :n"),
                       {"t": tipo, "n": nombre}).first() is not None


def verificar_estructura(con) -> list[str]:
    """Problemas de lo que crea esta migración (vacío = todo en orden)."""
    problemas = [] if _existe(con, "table", TABLA) else [f"falta la tabla {TABLA}"]
    problemas += [f"falta el índice {i}" for i in INDICES if not _existe(con, "index", i)]
    problemas += [f"falta el trigger {t}" for t in NOMBRES_TRIGGERS if not _existe(con, "trigger", t)]
    lista = {r[1]: r[2] for r in con.execute(sa.text(f'PRAGMA index_list("{TABLA}")'))}
    for nombre in UNICOS:
        if nombre in lista and not lista[nombre]:
            problemas.append(f"el índice {nombre} no es único")
    return problemas


def upgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0007")         # transacción real: un corte o un error no deja nada a medias
    if _existe(con, "table", TABLA):
        raise MigracionInterrumpida(
            f"La migración 0007 encontró la tabla {TABLA} de un intento anterior. No se modificó nada. "
            "Restaure el backup «sermar_premigracion_*» o pida ayuda.")
    _crear()
    for sql in TRIGGERS:
        op.execute(sql)
    problemas = verificar_estructura(con)
    if problemas:
        raise MigracionInterrumpida("La migración 0007 no quedó completa: " + "; ".join(problemas))
    op.execute("RELEASE migracion_0007")


def _crear() -> None:
    op.create_table('certificados_precinto',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.String(length=20), nullable=False),
    sa.Column('motivo', sa.String(length=20), nullable=False),
    sa.Column('fecha_emision', sa.Date(), nullable=False),
    sa.Column('licencia_id', sa.Integer(), nullable=False),
    sa.Column('equipo_id', sa.Integer(), nullable=False),
    sa.Column('entidad_id', sa.Integer(), nullable=False),
    sa.Column('precinto_id', sa.Integer(), nullable=False),
    sa.Column('precinto_anterior_id', sa.Integer(), nullable=True),
    sa.Column('reemplaza_id', sa.Integer(), nullable=True),
    sa.Column('datos', sa.JSON(), nullable=False),
    sa.Column('pdf', sa.LargeBinary(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('emitido_por_id', sa.Integer(), nullable=True),
    sa.Column('anulado_en', sa.DateTime(), nullable=True),
    sa.Column('anulado_por_id', sa.Integer(), nullable=True),
    sa.Column('motivo_anulacion', sa.Text(), nullable=True),
    sa.Column('precinto_correccion_id', sa.Integer(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("anulado_en IS NULL OR length(trim(coalesce(motivo_anulacion, ''))) > 0", name=op.f('ck_certificados_precinto_anulacion_con_motivo')),
    sa.CheckConstraint("motivo IN ('rotura_precinto', 'nueva_instalacion')", name=op.f('ck_certificados_precinto_motivo_valido')),
    sa.ForeignKeyConstraint(['anulado_por_id'], ['usuarios.id'], name=op.f('fk_certificados_precinto_anulado_por_id_usuarios'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['emitido_por_id'], ['usuarios.id'], name=op.f('fk_certificados_precinto_emitido_por_id_usuarios'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entidad_id'], ['entidades.id'], name=op.f('fk_certificados_precinto_entidad_id_entidades')),
    sa.ForeignKeyConstraint(['equipo_id'], ['equipos.id'], name=op.f('fk_certificados_precinto_equipo_id_equipos')),
    sa.ForeignKeyConstraint(['licencia_id'], ['licencias.id'], name=op.f('fk_certificados_precinto_licencia_id_licencias')),
    sa.ForeignKeyConstraint(['precinto_anterior_id'], ['precintos.id'], name=op.f('fk_certificados_precinto_precinto_anterior_id_precintos')),
    sa.ForeignKeyConstraint(['precinto_correccion_id'], ['precintos.id'], name=op.f('fk_certificados_precinto_precinto_correccion_id_precintos')),
    sa.ForeignKeyConstraint(['precinto_id'], ['precintos.id'], name=op.f('fk_certificados_precinto_precinto_id_precintos')),
    sa.ForeignKeyConstraint(['reemplaza_id'], ['certificados_precinto.id'], name=op.f('fk_certificados_precinto_reemplaza_id_certificados_precinto')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_certificados_precinto')),
    sa.UniqueConstraint('numero', name=op.f('uq_certificados_precinto_numero'))
    )
    with op.batch_alter_table('certificados_precinto', schema=None) as batch_op:
        batch_op.create_index('ix_certificados_precinto_entidad_id', ['entidad_id'], unique=False)
        batch_op.create_index('ix_certificados_precinto_equipo_id', ['equipo_id'], unique=False)
        batch_op.create_index('uq_certificados_precinto_activo', ['precinto_id'], unique=True, sqlite_where=sa.text('anulado_en IS NULL'))
        batch_op.create_index('uq_certificados_precinto_reemplaza', ['reemplaza_id'], unique=True)


def downgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0007_atras")    # también atómico
    if _existe(con, "table", TABLA) and con.execute(sa.text(f'SELECT count(*) FROM "{TABLA}"')).scalar():
        raise MigracionInterrumpida(
            "No se puede volver atrás la migración 0007: hay certificados de precintado emitidos. "
            "Son constancias: no se borran. No se modificó nada.")
    for nombre in NOMBRES_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {nombre}")
    with op.batch_alter_table('certificados_precinto', schema=None) as batch_op:
        batch_op.drop_index('uq_certificados_precinto_reemplaza')
        batch_op.drop_index('uq_certificados_precinto_activo', sqlite_where=sa.text('anulado_en IS NULL'))
        batch_op.drop_index('ix_certificados_precinto_equipo_id')
        batch_op.drop_index('ix_certificados_precinto_entidad_id')

    op.drop_table('certificados_precinto')
    op.execute("RELEASE migracion_0007_atras")
