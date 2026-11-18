"""tarifadas y certificados

Solo agrega tablas nuevas (no modifica ni borra datos existentes) y triggers que protegen la conservación
documental: un certificado emitido no se puede borrar ni cambiar sus datos/PDF; una versión reemplazada queda
congelada; el historial de eventos no se modifica ni se borra.

La tarifada se respalda en una orden de trabajo de cambio de tarifa (campana_items.orden_id, única). Tres triggers
sobre ordenes_trabajo (tabla existente; no se modifican sus columnas ni sus datos) impiden borrar o cancelar una
orden vinculada a una tarifada, o pasarla a un estado distinto de «listo para entregar» / «entregado».
ATENCIÓN: una migración futura que recree ordenes_trabajo en modo batch debe volver a crearlos (la prueba
tests/test_migraciones.py::test_triggers_de_conservacion_presentes falla si se pierden).

Robustez ante cortes (SQLite): ni Alembic (transactional_ddl = False en SQLite) ni el driver de Python abren una
transacción antes de un CREATE, así que cada sentencia quedaba confirmada por separado y un corte podía dejar la
migración a medias. Por eso:
  1. Todo el upgrade/downgrade corre dentro de un SAVEPOINT, que en SQLite abre una transacción real: si algo falla,
     Alembic hace ROLLBACK y no queda nada a medias (ni se marca la revisión).
  2. Aun así no se da por garantizado: antes de crear, se buscan restos de un intento anterior (tablas, índices y
     triggers de esta migración). Solo se limpian si tienen EXACTAMENTE la estructura esperada y las tablas están
     VACÍAS (una migración cortada nunca llegó a usarse). Si hay datos o la estructura es otra, se detiene con un
     mensaje claro y no toca nada.
  3. Al terminar se verifican tablas, columnas, claves foráneas, índices (únicos y parciales) y triggers.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-17 16:17:35.550753
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

CAMPOS_FIJOS = ("numero", "version", "item_id", "entidad_id", "licencia_id", "equipo_id", "fecha_emision",
                "datos", "pdf", "sha256", "reemplaza_id", "motivo_correccion")
TRIGGERS = (
    "CREATE TRIGGER trg_certificados_no_borrar BEFORE DELETE ON certificados "
    "BEGIN SELECT RAISE(ABORT, 'Los certificados emitidos no se borran'); END",
    f"CREATE TRIGGER trg_certificados_datos_fijos BEFORE UPDATE OF {', '.join(CAMPOS_FIJOS)} ON certificados "
    "BEGIN SELECT RAISE(ABORT, 'Un certificado emitido no se modifica: se corrige con una nueva version'); END",
    "CREATE TRIGGER trg_certificados_reemplazado_fijo BEFORE UPDATE ON certificados "
    "WHEN OLD.reemplazado_en IS NOT NULL "
    "BEGIN SELECT RAISE(ABORT, 'Una version reemplazada de un certificado no se modifica'); END",
    "CREATE TRIGGER trg_tarifada_eventos_no_modificar BEFORE UPDATE ON tarifada_eventos "
    "BEGIN SELECT RAISE(ABORT, 'El historial no se modifica'); END",
    "CREATE TRIGGER trg_tarifada_eventos_no_borrar BEFORE DELETE ON tarifada_eventos "
    "BEGIN SELECT RAISE(ABORT, 'El historial no se borra'); END",
    "CREATE TRIGGER trg_ordenes_tarifada_no_borrar BEFORE DELETE ON ordenes_trabajo "
    "WHEN EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: no se puede eliminar'); END",
    "CREATE TRIGGER trg_ordenes_tarifada_no_cancelar BEFORE UPDATE OF estado ON ordenes_trabajo "
    "WHEN NEW.estado = 'cancelado' AND EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: no se puede cancelar'); END",
    # Una orden vinculada solo pasa entre «listo para entregar» y «entregado» (la reapertura administrativa es
    # entregado -> listo). Cancelar lo frena el trigger anterior, con su propio mensaje. Reescribir el mismo estado
    # no se bloquea.
    "CREATE TRIGGER trg_ordenes_tarifada_estado BEFORE UPDATE OF estado ON ordenes_trabajo "
    "WHEN NEW.estado IS NOT OLD.estado AND NEW.estado NOT IN ('listo_para_entregar', 'entregado', 'cancelado') "
    "AND EXISTS (SELECT 1 FROM campana_items WHERE orden_id = OLD.id) "
    "BEGIN SELECT RAISE(ABORT, 'La orden respalda una tarifada: solo puede estar lista para entregar o entregada'); END",
)
NOMBRES_TRIGGERS = ("trg_certificados_no_borrar", "trg_certificados_datos_fijos", "trg_certificados_reemplazado_fijo",
                    "trg_tarifada_eventos_no_modificar", "trg_tarifada_eventos_no_borrar",
                    "trg_ordenes_tarifada_no_borrar", "trg_ordenes_tarifada_no_cancelar",
                    "trg_ordenes_tarifada_estado")


# ---------------------------------------------------------------- estructura esperada (verificación y limpieza)
# Orden de creación (para limpiar restos se borra al revés).
COLUMNAS = {
    "campanas_tarifa": ("id", "nombre", "nombre_normalizado", "fecha_inicio", "observaciones", "creado_por_id",
                        "creado_en", "actualizado_en"),
    "campana_items": ("id", "campana_id", "licencia_id", "equipo_id", "asignacion_id", "entidad_id", "estado",
                      "tarifada_fecha", "tarifada_por_id", "orden_id", "precinto_id", "motivo_exclusion",
                      "ultima_accion_en", "creado_en", "actualizado_en"),
    "certificados": ("id", "numero", "version", "item_id", "entidad_id", "licencia_id", "equipo_id", "fecha_emision",
                     "datos", "pdf", "sha256", "estado", "emitido_por_id", "enviado_en", "presentado_en", "firmado_en",
                     "entregado_en", "reemplaza_id", "motivo_correccion", "reemplazado_en", "creado_en",
                     "actualizado_en"),
    "tarifada_eventos": ("id", "item_id", "certificado_id", "tipo", "estado_anterior", "estado_nuevo", "detalle",
                         "fecha", "usuario_id", "usuario_nombre"),
}
CLAVES_FORANEAS = {
    "campanas_tarifa": {("creado_por_id", "usuarios")},
    "campana_items": {("asignacion_id", "asignaciones"), ("campana_id", "campanas_tarifa"), ("entidad_id", "entidades"),
                      ("equipo_id", "equipos"), ("licencia_id", "licencias"), ("orden_id", "ordenes_trabajo"),
                      ("precinto_id", "precintos"), ("tarifada_por_id", "usuarios")},
    "certificados": {("emitido_por_id", "usuarios"), ("entidad_id", "entidades"), ("equipo_id", "equipos"),
                     ("item_id", "campana_items"), ("licencia_id", "licencias"), ("reemplaza_id", "certificados")},
    "tarifada_eventos": {("certificado_id", "certificados"), ("item_id", "campana_items"), ("usuario_id", "usuarios")},
}
# (tabla, columnas, único, parcial). Los únicos sin nombre propio son los UNIQUE de las tablas.
INDICES = {
    "campanas_tarifa": {(("nombre_normalizado",), True, False)},
    "campana_items": {(("orden_id",), True, False), (("entidad_id",), False, False), (("campana_id",), False, False),
                      (("campana_id", "equipo_id"), True, False)},
    "certificados": {(("numero",), True, True), (("item_id",), True, True), (("item_id",), False, False),
                     (("entidad_id",), False, False), (("numero", "version"), True, False)},
    "tarifada_eventos": {(("item_id",), False, False), (("certificado_id",), False, False)},
}
NOMBRES_INDICES = ("ix_campana_items_campana_id", "ix_campana_items_entidad_id", "uq_campana_items_orden_id",
                   "ix_certificados_entidad_id", "ix_certificados_item_id", "uq_certificados_item_vigente",
                   "uq_certificados_numero_vigente", "ix_tarifada_eventos_certificado_id",
                   "ix_tarifada_eventos_item_id")


class MigracionInterrumpida(RuntimeError):
    """Restos de un intento anterior que no se pueden limpiar con seguridad."""


def _normal(sql: str | None) -> str:
    return " ".join((sql or "").split())


def _sql_triggers() -> dict[str, str]:
    return {sql.split()[2]: _normal(sql) for sql in TRIGGERS}


def _objetos(con, tipo: str, nombres) -> dict[str, tuple[str, str]]:
    """{nombre: (tabla, sql)} de los objetos de sqlite_master de ese tipo con esos nombres."""
    filas = con.execute(sa.text("SELECT name, tbl_name, sql FROM sqlite_master WHERE type = :t"), {"t": tipo})
    return {n: (t, s) for n, t, s in filas if n in nombres}


def _indices_de(con, tabla: str) -> set[tuple]:
    resultado = set()
    for _, nombre, unico, _, parcial in con.execute(sa.text(f'PRAGMA index_list("{tabla}")')):
        columnas = tuple(r[2] for r in con.execute(sa.text(f'PRAGMA index_info("{nombre}")')))
        resultado.add((columnas, bool(unico), bool(parcial)))
    return resultado


def _diferencias_tabla(con, tabla: str) -> list[str]:
    problemas = []
    columnas = tuple(r[1] for r in con.execute(sa.text(f'PRAGMA table_info("{tabla}")')))
    if columnas != COLUMNAS[tabla]:
        problemas.append(f"{tabla}: columnas distintas de las esperadas")
    claves = {(r[3], r[2]) for r in con.execute(sa.text(f'PRAGMA foreign_key_list("{tabla}")'))}
    if claves != CLAVES_FORANEAS[tabla]:
        problemas.append(f"{tabla}: claves foráneas distintas de las esperadas")
    return problemas


def _limpiar_restos(con) -> list[str]:
    """Busca restos de un intento anterior cortado y los quita si es seguro. -> lista de lo que se quitó."""
    tablas = [t for t in COLUMNAS if con.execute(sa.text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"),
                                                  {"n": t}).first()]
    indices = _objetos(con, "index", NOMBRES_INDICES)
    triggers = _objetos(con, "trigger", set(NOMBRES_TRIGGERS))
    if not (tablas or indices or triggers):
        return []
    problemas = []
    for tabla in tablas:
        if _diferencias_tabla(con, tabla):
            problemas.append(f"la tabla {tabla} existe con otra estructura")
        elif con.execute(sa.text(f'SELECT count(*) FROM "{tabla}"')).scalar():
            problemas.append(f"la tabla {tabla} ya tiene datos")
    for nombre, (tabla, _) in indices.items():
        if tabla not in COLUMNAS:
            problemas.append(f"el índice {nombre} pertenece a otra tabla ({tabla})")
    esperados = _sql_triggers()
    for nombre, (_, sql) in triggers.items():
        if _normal(sql) != esperados[nombre]:
            problemas.append(f"el trigger {nombre} existe con otra definición")
    if problemas:
        raise MigracionInterrumpida(
            "La migración 0005 encontró restos de un intento anterior que NO se pueden limpiar con seguridad: "
            + "; ".join(problemas) + ". No se modificó nada. Restaure el backup «sermar_premigracion_*» o pida ayuda.")
    for nombre in triggers:
        op.execute(f'DROP TRIGGER "{nombre}"')
    for tabla in reversed(list(COLUMNAS)):
        if tabla in tablas:
            op.execute(f'DROP TABLE "{tabla}"')                 # vacía: sus índices y triggers se van con ella
    return [f"tabla {t}" for t in tablas] + [f"índice {i}" for i in indices] + [f"trigger {t}" for t in triggers]


def verificar_estructura(con) -> list[str]:
    """Problemas de estructura de lo que crea esta migración (vacío = todo en orden)."""
    problemas = []
    for tabla in COLUMNAS:
        if not con.execute(sa.text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"), {"n": tabla}).first():
            problemas.append(f"falta la tabla {tabla}")
            continue
        problemas += _diferencias_tabla(con, tabla)
        if _indices_de(con, tabla) != INDICES[tabla]:
            problemas.append(f"{tabla}: índices distintos de los esperados")
    faltan = set(NOMBRES_INDICES) - set(_objetos(con, "index", NOMBRES_INDICES))
    if faltan:
        problemas.append("faltan índices: " + ", ".join(sorted(faltan)))
    existentes = _objetos(con, "trigger", set(NOMBRES_TRIGGERS))
    for nombre, sql in _sql_triggers().items():
        if nombre not in existentes:
            problemas.append(f"falta el trigger {nombre}")
        elif _normal(existentes[nombre][1]) != sql:
            problemas.append(f"el trigger {nombre} tiene otra definición")
    return problemas


def upgrade() -> None:
    con = op.get_bind()
    op.execute("SAVEPOINT migracion_0005")         # transacción real: un corte o un error no deja nada a medias
    quitados = _limpiar_restos(con)
    if quitados:
        import logging
        logging.getLogger("alembic.runtime.migration").warning(
            "0005: se quitaron restos vacíos de un intento anterior: %s", ", ".join(quitados))
    _crear()
    problemas = verificar_estructura(con)
    if problemas:
        raise MigracionInterrumpida("La migración 0005 no quedó completa: " + "; ".join(problemas))
    op.execute("RELEASE migracion_0005")


def _crear() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('campanas_tarifa',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nombre', sa.String(length=120), nullable=False),
    sa.Column('nombre_normalizado', sa.String(length=120), nullable=False),
    sa.Column('fecha_inicio', sa.Date(), nullable=False),
    sa.Column('observaciones', sa.Text(), nullable=True),
    sa.Column('creado_por_id', sa.Integer(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['creado_por_id'], ['usuarios.id'], name=op.f('fk_campanas_tarifa_creado_por_id_usuarios'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_campanas_tarifa')),
    sa.UniqueConstraint('nombre_normalizado', name=op.f('uq_campanas_tarifa_nombre_normalizado'))
    )
    op.create_table('campana_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('campana_id', sa.Integer(), nullable=False),
    sa.Column('licencia_id', sa.Integer(), nullable=False),
    sa.Column('equipo_id', sa.Integer(), nullable=False),
    sa.Column('asignacion_id', sa.Integer(), nullable=True),
    sa.Column('entidad_id', sa.Integer(), nullable=False),
    sa.Column('estado', sa.String(length=12), nullable=False),
    sa.Column('tarifada_fecha', sa.Date(), nullable=True),
    sa.Column('tarifada_por_id', sa.Integer(), nullable=True),
    sa.Column('orden_id', sa.Integer(), nullable=True),
    sa.Column('precinto_id', sa.Integer(), nullable=True),
    sa.Column('motivo_exclusion', sa.Text(), nullable=True),
    sa.Column('ultima_accion_en', sa.DateTime(), nullable=False),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("estado IN ('pendiente', 'tarifada', 'excluido')", name=op.f('ck_campana_items_estado_valido')),
    sa.ForeignKeyConstraint(['asignacion_id'], ['asignaciones.id'], name=op.f('fk_campana_items_asignacion_id_asignaciones')),
    sa.ForeignKeyConstraint(['campana_id'], ['campanas_tarifa.id'], name=op.f('fk_campana_items_campana_id_campanas_tarifa')),
    sa.ForeignKeyConstraint(['entidad_id'], ['entidades.id'], name=op.f('fk_campana_items_entidad_id_entidades')),
    sa.ForeignKeyConstraint(['equipo_id'], ['equipos.id'], name=op.f('fk_campana_items_equipo_id_equipos')),
    sa.ForeignKeyConstraint(['licencia_id'], ['licencias.id'], name=op.f('fk_campana_items_licencia_id_licencias')),
    sa.ForeignKeyConstraint(['orden_id'], ['ordenes_trabajo.id'], name=op.f('fk_campana_items_orden_id_ordenes_trabajo')),
    sa.ForeignKeyConstraint(['precinto_id'], ['precintos.id'], name=op.f('fk_campana_items_precinto_id_precintos')),
    sa.ForeignKeyConstraint(['tarifada_por_id'], ['usuarios.id'], name=op.f('fk_campana_items_tarifada_por_id_usuarios'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_campana_items')),
    sa.UniqueConstraint('campana_id', 'equipo_id', name='uq_campana_items_campana_equipo')
    )
    with op.batch_alter_table('campana_items', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_campana_items_campana_id'), ['campana_id'], unique=False)
        batch_op.create_index('ix_campana_items_entidad_id', ['entidad_id'], unique=False)
        batch_op.create_index('uq_campana_items_orden_id', ['orden_id'], unique=True)

    op.create_table('certificados',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('numero', sa.String(length=20), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('entidad_id', sa.Integer(), nullable=False),
    sa.Column('licencia_id', sa.Integer(), nullable=False),
    sa.Column('equipo_id', sa.Integer(), nullable=False),
    sa.Column('fecha_emision', sa.Date(), nullable=False),
    sa.Column('datos', sa.JSON(), nullable=False),
    sa.Column('pdf', sa.LargeBinary(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('estado', sa.String(length=12), nullable=False),
    sa.Column('emitido_por_id', sa.Integer(), nullable=True),
    sa.Column('enviado_en', sa.DateTime(), nullable=True),
    sa.Column('presentado_en', sa.DateTime(), nullable=True),
    sa.Column('firmado_en', sa.DateTime(), nullable=True),
    sa.Column('entregado_en', sa.DateTime(), nullable=True),
    sa.Column('reemplaza_id', sa.Integer(), nullable=True),
    sa.Column('motivo_correccion', sa.Text(), nullable=True),
    sa.Column('reemplazado_en', sa.DateTime(), nullable=True),
    sa.Column('creado_en', sa.DateTime(), nullable=False),
    sa.Column('actualizado_en', sa.DateTime(), nullable=False),
    sa.CheckConstraint("estado IN ('generado', 'enviado', 'presentado', 'firmado', 'entregado')", name=op.f('ck_certificados_estado_valido')),
    sa.CheckConstraint('version >= 1', name=op.f('ck_certificados_version_valida')),
    sa.ForeignKeyConstraint(['emitido_por_id'], ['usuarios.id'], name=op.f('fk_certificados_emitido_por_id_usuarios'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['entidad_id'], ['entidades.id'], name=op.f('fk_certificados_entidad_id_entidades')),
    sa.ForeignKeyConstraint(['equipo_id'], ['equipos.id'], name=op.f('fk_certificados_equipo_id_equipos')),
    sa.ForeignKeyConstraint(['item_id'], ['campana_items.id'], name=op.f('fk_certificados_item_id_campana_items')),
    sa.ForeignKeyConstraint(['licencia_id'], ['licencias.id'], name=op.f('fk_certificados_licencia_id_licencias')),
    sa.ForeignKeyConstraint(['reemplaza_id'], ['certificados.id'], name=op.f('fk_certificados_reemplaza_id_certificados')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_certificados')),
    sa.UniqueConstraint('numero', 'version', name='uq_certificados_numero_version')
    )
    with op.batch_alter_table('certificados', schema=None) as batch_op:
        batch_op.create_index('ix_certificados_entidad_id', ['entidad_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_certificados_item_id'), ['item_id'], unique=False)
        batch_op.create_index('uq_certificados_item_vigente', ['item_id'], unique=True, sqlite_where=sa.text('reemplazado_en IS NULL'))
        batch_op.create_index('uq_certificados_numero_vigente', ['numero'], unique=True, sqlite_where=sa.text('reemplazado_en IS NULL'))

    op.create_table('tarifada_eventos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('certificado_id', sa.Integer(), nullable=True),
    sa.Column('tipo', sa.String(length=25), nullable=False),
    sa.Column('estado_anterior', sa.String(length=12), nullable=True),
    sa.Column('estado_nuevo', sa.String(length=12), nullable=True),
    sa.Column('detalle', sa.Text(), nullable=True),
    sa.Column('fecha', sa.DateTime(), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=True),
    sa.Column('usuario_nombre', sa.String(length=50), nullable=False),
    sa.CheckConstraint("tipo IN ('incorporado', 'tarifada', 'certificado_generado', 'telefono_cargado', 'datos_completados', 'enviado', 'reenviado', 'presentado', 'firmado', 'entregado', 'corregido', 'excluido')", name=op.f('ck_tarifada_eventos_tipo_valido')),
    sa.ForeignKeyConstraint(['certificado_id'], ['certificados.id'], name=op.f('fk_tarifada_eventos_certificado_id_certificados')),
    sa.ForeignKeyConstraint(['item_id'], ['campana_items.id'], name=op.f('fk_tarifada_eventos_item_id_campana_items')),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_tarifada_eventos_usuario_id_usuarios'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_tarifada_eventos'))
    )
    with op.batch_alter_table('tarifada_eventos', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tarifada_eventos_certificado_id'), ['certificado_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_tarifada_eventos_item_id'), ['item_id'], unique=False)

    for sql in TRIGGERS:
        op.execute(sql)

    # ### end Alembic commands ###


def downgrade() -> None:
    op.execute("SAVEPOINT migracion_0005_atras")    # también atómico
    for nombre in NOMBRES_TRIGGERS:
        op.execute(f"DROP TRIGGER IF EXISTS {nombre}")
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('tarifada_eventos', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tarifada_eventos_item_id'))
        batch_op.drop_index(batch_op.f('ix_tarifada_eventos_certificado_id'))

    op.drop_table('tarifada_eventos')
    with op.batch_alter_table('certificados', schema=None) as batch_op:
        batch_op.drop_index('uq_certificados_numero_vigente', sqlite_where=sa.text('reemplazado_en IS NULL'))
        batch_op.drop_index('uq_certificados_item_vigente', sqlite_where=sa.text('reemplazado_en IS NULL'))
        batch_op.drop_index(batch_op.f('ix_certificados_item_id'))
        batch_op.drop_index('ix_certificados_entidad_id')

    op.drop_table('certificados')
    with op.batch_alter_table('campana_items', schema=None) as batch_op:
        batch_op.drop_index('uq_campana_items_orden_id')
        batch_op.drop_index('ix_campana_items_entidad_id')
        batch_op.drop_index(batch_op.f('ix_campana_items_campana_id'))

    op.drop_table('campana_items')
    op.drop_table('campanas_tarifa')
    # ### end Alembic commands ###
    op.execute("RELEASE migracion_0005_atras")
