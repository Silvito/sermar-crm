"""recepciones (recepción digital mediante QR)

Solo AGREGA tablas nuevas (recepciones, recepcion_eventos, recepcion_habilitacion) con sus índices y triggers. No modifica columnas,
datos ni triggers de las tablas existentes (en particular, NO toca ordenes_trabajo: el vínculo con la orden vive en
recepciones.orden_id, único, para no recrear ordenes_trabajo y perder sus triggers de la 0005).

Triggers de conservación:
  - una recepción no se borra; sus datos originales (lo que escribió la persona y el aviso que aceptó) no cambian;
  - el historial de eventos no se modifica ni se borra.

Igual que la 0005: corre dentro de un SAVEPOINT (transacción real en SQLite: un error o un corte no deja nada a
medias) y al terminar verifica tablas, índices y triggers. Si encuentra las tablas de un intento anterior, se detiene
sin tocar nada. La vuelta atrás borra las tablas solo si no hay recepciones: con recepciones cargadas se niega (son
constancias), para no perder datos por error.

recepcion_habilitacion: una sola fila (id = 1), creada DESHABILITADA. Es la fuente única del control administrativo
(se cambia en la misma transacción que su registro de actividad).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-18 15:07:06.866581
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

ORIGINALES = ("licencia_informada", "licencia_normalizada", "patente_informada", "patente_normalizada",
              "nombre_informado", "nombre_normalizado", "telefono_informado", "telefono_normalizado", "relacion",
              "relacion_detalle", "aviso_version", "aviso_texto", "aviso_sha256", "aviso_aceptado_en", "coincidencias",
              "comprobante_sha256", "creado_en")
TRIGGERS = (
    "CREATE TRIGGER trg_recepciones_no_borrar BEFORE DELETE ON recepciones "
    "BEGIN SELECT RAISE(ABORT, 'Las recepciones no se borran: se cancelan con motivo'); END",
    f"CREATE TRIGGER trg_recepciones_datos_originales BEFORE UPDATE OF {', '.join(ORIGINALES)} ON recepciones "
    "BEGIN SELECT RAISE(ABORT, 'Los datos originales de una recepcion no se modifican'); END",
    "CREATE TRIGGER trg_recepcion_eventos_no_modificar BEFORE UPDATE ON recepcion_eventos "
    "BEGIN SELECT RAISE(ABORT, 'El historial no se modifica'); END",
    "CREATE TRIGGER trg_recepcion_eventos_no_borrar BEFORE DELETE ON recepcion_eventos "
    "BEGIN SELECT RAISE(ABORT, 'El historial no se borra'); END",
)
NOMBRES_TRIGGERS = tuple(sql.split()[2] for sql in TRIGGERS)
TABLAS = ("recepciones", "recepcion_eventos", "recepcion_habilitacion")
INDICES = ("ix_recepciones_estado", "ix_recepciones_licencia_normalizada", "ix_recepciones_patente_normalizada",
           "ix_recepciones_telefono_normalizado", "uq_recepciones_orden_id", "uq_recepciones_comprobante_sha256",
           "ix_recepcion_eventos_recepcion_id")
UNICOS = ("uq_recepciones_orden_id", "uq_recepciones_comprobante_sha256")


class MigracionInterrumpida(RuntimeError):
    """Estado de la base que no permite continuar con seguridad."""


def _existe(con, tipo: str, nombre: str) -> bool:
    return con.execute(sa.text("SELECT 1 FROM sqlite_master WHERE type = :t AND name = :n"),
                       {"t": tipo, "n": nombre}).first() is not None


def verificar_estructura(con) -> list[str]:
    """Problemas de lo que crea esta migración (vacío = todo en orden)."""
    problemas = [f"falta la tabla {t}" for t in TABLAS if not _existe(con, "table", t)]
    problemas += [f"falta el índice {i}" for i in INDICES if not _existe(con, "index", i)]
    problemas += [f"falta el trigger {t}" for t in NOMBRES_TRIGGERS if not _existe(con, "trigger", t)]
    lista = {r[1]: r[2] for r in con.execute(sa.text('PRAGMA index_list("recepciones")'))}
    for nombre in UNICOS:
        if nombre in lista and not lista[nombre]:
            problemas.append(f"el índice {nombre} no es único")
    if _existe(con, "table", "recepcion_habilitacion"):
        fila = con.execute(sa.text("SELECT count(*), max(habilitada) FROM recepcion_habilitacion")).first()
        if fila[0] != 1:
            problemas.append("recepcion_habilitacion tiene que tener exactamente una fila")
    return problemas


def upgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0006")         # transacción real: un corte o un error no deja nada a medias
    restos = [t for t in TABLAS if _existe(con, "table", t)]
    if restos:
        raise MigracionInterrumpida(
            "La migración 0006 encontró tablas de un intento anterior (" + ", ".join(restos) + "). No se modificó "
            "nada. Restaure el backup «sermar_premigracion_*» o pida ayuda.")
    _crear()
    for sql in TRIGGERS:
        op.execute(sql)
    problemas = verificar_estructura(con)
    if problemas:
        raise MigracionInterrumpida("La migración 0006 no quedó completa: " + "; ".join(problemas))
    op.execute("RELEASE migracion_0006")


def _crear() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('recepciones',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('licencia_informada', sa.String(length=20), nullable=False),
    sa.Column('licencia_normalizada', sa.String(length=20), nullable=False),
    sa.Column('patente_informada', sa.String(length=15), nullable=False),
    sa.Column('patente_normalizada', sa.String(length=15), nullable=False),
    sa.Column('nombre_informado', sa.String(length=120), nullable=False),
    sa.Column('nombre_normalizado', sa.String(length=120), nullable=False),
    sa.Column('telefono_informado', sa.String(length=40), nullable=False),
    sa.Column('telefono_normalizado', sa.String(length=10), nullable=False),
    sa.Column('relacion', sa.String(length=25), nullable=False),
    sa.Column('relacion_detalle', sa.String(length=80), nullable=True),
    sa.Column('aviso_version', sa.String(length=20), nullable=False),
    sa.Column('aviso_texto', sa.Text(), nullable=False),
    sa.Column('aviso_sha256', sa.String(length=64), nullable=False),
    sa.Column('aviso_aceptado_en', sa.DateTime(), nullable=False),
    sa.Column('coincidencias', sa.JSON(), nullable=False),
    sa.Column('comprobante_sha256', sa.String(length=64), nullable=True),
    sa.Column('estado', sa.String(length=15), nullable=False),
    sa.Column('posible_duplicado_de_id', sa.Integer(), nullable=True),
    sa.Column('licencia_id', sa.Integer(), nullable=True),
    sa.Column('vehiculo_id', sa.Integer(), nullable=True),
    sa.Column('entidad_id', sa.Integer(), nullable=True),
    sa.Column('telefono_contacto', sa.String(length=10), nullable=False),
    sa.Column('revisado_por_id', sa.Integer(), nullable=True),
    sa.Column('revisado_en', sa.DateTime(), nullable=True),
    sa.Column('observaciones_internas', sa.Text(), nullable=True),
    sa.Column('orden_id', sa.Integer(), nullable=True),
    sa.Column('ot_generada_en', sa.DateTime(), nullable=True),
    sa.Column('ot_generada_por_id', sa.Integer(), nullable=True),
    sa.Column('motivo_cancelacion', sa.Text(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("estado IN ('pendiente', 'para_revisar', 'lista_para_ot', 'ot_generada', 'cancelada')", name=op.f('ck_recepciones_estado_valido')),
    sa.CheckConstraint("relacion <> 'otro' OR length(trim(coalesce(relacion_detalle, ''))) > 0", name=op.f('ck_recepciones_detalle_de_otro')),
    sa.CheckConstraint("relacion IN ('titular', 'chofer', 'familiar', 'empleado_representante', 'otro')", name=op.f('ck_recepciones_relacion_valida')),
    sa.ForeignKeyConstraint(['entidad_id'], ['entidades.id'], name=op.f('fk_recepciones_entidad_id_entidades')),
    sa.ForeignKeyConstraint(['licencia_id'], ['licencias.id'], name=op.f('fk_recepciones_licencia_id_licencias')),
    sa.ForeignKeyConstraint(['orden_id'], ['ordenes_trabajo.id'], name=op.f('fk_recepciones_orden_id_ordenes_trabajo')),
    sa.ForeignKeyConstraint(['ot_generada_por_id'], ['usuarios.id'], name=op.f('fk_recepciones_ot_generada_por_id_usuarios'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['posible_duplicado_de_id'], ['recepciones.id'], name=op.f('fk_recepciones_posible_duplicado_de_id_recepciones')),
    sa.ForeignKeyConstraint(['revisado_por_id'], ['usuarios.id'], name=op.f('fk_recepciones_revisado_por_id_usuarios'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['vehiculo_id'], ['vehiculos.id'], name=op.f('fk_recepciones_vehiculo_id_vehiculos')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recepciones'))
    )
    with op.batch_alter_table('recepciones', schema=None) as batch_op:
        batch_op.create_index('ix_recepciones_estado', ['estado'], unique=False)
        batch_op.create_index('ix_recepciones_licencia_normalizada', ['licencia_normalizada'], unique=False)
        batch_op.create_index('ix_recepciones_patente_normalizada', ['patente_normalizada'], unique=False)
        batch_op.create_index('ix_recepciones_telefono_normalizado', ['telefono_normalizado'], unique=False)
        batch_op.create_index('uq_recepciones_orden_id', ['orden_id'], unique=True)
        batch_op.create_index('uq_recepciones_comprobante_sha256', ['comprobante_sha256'], unique=True)

    op.create_table('recepcion_eventos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('recepcion_id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.String(length=25), nullable=False),
    sa.Column('estado_anterior', sa.String(length=15), nullable=True),
    sa.Column('estado_nuevo', sa.String(length=15), nullable=True),
    sa.Column('detalle', sa.Text(), nullable=True),
    sa.Column('fecha', sa.DateTime(), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=True),
    sa.Column('usuario_nombre', sa.String(length=50), nullable=False),
    sa.CheckConstraint("tipo IN ('recibida', 'estado', 'licencia_vinculada', 'contacto_corregido', 'telefono_en_ficha', 'observaciones', 'ot_generada', 'ot_eliminada')", name=op.f('ck_recepcion_eventos_tipo_valido')),
    sa.ForeignKeyConstraint(['recepcion_id'], ['recepciones.id'], name=op.f('fk_recepcion_eventos_recepcion_id_recepciones')),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_recepcion_eventos_usuario_id_usuarios'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recepcion_eventos'))
    )
    with op.batch_alter_table('recepcion_eventos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_recepcion_eventos_recepcion_id'), ['recepcion_id'], unique=False)

    op.create_table('recepcion_habilitacion',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('habilitada', sa.Boolean(), nullable=False),
    sa.Column('cambiado_en', sa.DateTime(), nullable=True),
    sa.Column('cambiado_por_id', sa.Integer(), nullable=True),
    sa.CheckConstraint('id = 1', name=op.f('ck_recepcion_habilitacion_fila_unica')),
    sa.ForeignKeyConstraint(['cambiado_por_id'], ['usuarios.id'], name=op.f('fk_recepcion_habilitacion_cambiado_por_id_usuarios'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_recepcion_habilitacion'))
    )
    op.execute("INSERT INTO recepcion_habilitacion (id, habilitada) VALUES (1, 0)")     # empieza deshabilitada
    # ### end Alembic commands ###


def downgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0006_atras")    # también atómico
    for tabla in ("recepciones", "recepcion_eventos"):
        if _existe(con, "table", tabla) and con.execute(sa.text(f'SELECT count(*) FROM "{tabla}"')).scalar():
            raise MigracionInterrumpida(
                f"No se puede volver atrás la migración 0006: la tabla {tabla} tiene datos (recepciones registradas). "
                "Son constancias: no se borran. No se modificó nada.")
    for nombre in NOMBRES_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {nombre}")
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_table('recepcion_habilitacion')
    with op.batch_alter_table('recepcion_eventos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_recepcion_eventos_recepcion_id'))

    op.drop_table('recepcion_eventos')
    with op.batch_alter_table('recepciones', schema=None) as batch_op:
        batch_op.drop_index('uq_recepciones_comprobante_sha256')
        batch_op.drop_index('uq_recepciones_orden_id')
        batch_op.drop_index('ix_recepciones_telefono_normalizado')
        batch_op.drop_index('ix_recepciones_patente_normalizada')
        batch_op.drop_index('ix_recepciones_licencia_normalizada')
        batch_op.drop_index('ix_recepciones_estado')

    op.drop_table('recepciones')
    # ### end Alembic commands ###
    op.execute("RELEASE migracion_0006_atras")
