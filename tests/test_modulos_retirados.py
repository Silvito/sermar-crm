"""Módulos retirados en la 0.8.0 (Tarifadas y Certificados de precintado) y migración 0008.

Las pantallas ya no existen, pero los datos se conservan: tablas, filas y triggers de conservación. Todo sobre bases
TEMPORALES (fixture `sistema`), con datos ficticios."""
from datetime import date, datetime

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import select, text

from app.core import db as dbmod
from app.core.migraciones import _config, revision_actual, revision_head
from app.models import (Base, CampanaItem, CampanaTarifa, Certificado, CertificadoPrecinto, OrdenTrabajo, Precinto, RegistroActividad,
                        TarifadaEvento, Usuario)
from app.models.constantes import Rol
from app.services import asignaciones, entidades, equipos, licencias, ordenes, usuarios, vehiculos
from tests.conftest import hacer_login

HOY = date.today()
RETIRADOS = {"trg_ordenes_tarifada_no_borrar", "trg_ordenes_tarifada_no_cancelar", "trg_ordenes_tarifada_estado"}


def poblar(db) -> tuple[int, int]:
    """Datos como los que dejaron los módulos retirados -> (orden vinculada a una campaña, titular)."""
    admin = db.scalar(select(Usuario)) or usuarios.crear_usuario(
        db, username="admin", password="Clave-Segura-1", nombre_completo="Admin Prueba", rol=Rol.ADMIN)
    t = entidades.crear(db, {"nombre": "Prueba", "apellido": "Titular"})
    lic = licencias.crear(db, {"numero": "71", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v = vehiculos.crear(db, {"patente": "ZZ111ZZ"})
    e = equipos.crear(db, {"id_reloj": "90001", "marca": "FUL-MAR"})
    a = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e.id, fecha=None, actor=admin,
                             precinto_numero="800001")
    o = OrdenTrabajo(numero="OT-2026-9001", entidad_id=t.id, licencia_id=lic.id, vehiculo_id=v.id, equipo_id=e.id,
                     tipo="cambio_tarifa", estado="listo_para_entregar", fecha_ingreso=HOY)
    c = CampanaTarifa(nombre="Campaña vieja", nombre_normalizado="campana vieja", fecha_inicio=HOY)
    db.add_all([o, c])
    db.flush()
    p = db.scalar(select(Precinto).where(Precinto.equipo_id == e.id))
    item = CampanaItem(campana_id=c.id, licencia_id=lic.id, equipo_id=e.id, asignacion_id=a.id, entidad_id=t.id,
                       estado="tarifada", tarifada_fecha=HOY, orden_id=o.id, precinto_id=p.id)
    db.add(item)
    db.flush()
    cert = Certificado(numero="2026-0001", version=1, item_id=item.id, entidad_id=t.id, licencia_id=lic.id,
                       equipo_id=e.id, fecha_emision=HOY, datos={"precinto": "800001"}, pdf=b"%PDF-1.4 viejo",
                       sha256="a" * 64)
    db.add(cert)
    db.flush()
    db.add(TarifadaEvento(item_id=item.id, certificado_id=cert.id, tipo="certificado_generado",
                          fecha=datetime.now(), usuario_nombre="Admin Prueba"))
    db.add(CertificadoPrecinto(numero="CP-2026-0001", motivo="rotura_precinto", fecha_emision=HOY, licencia_id=lic.id,
                               equipo_id=e.id, entidad_id=t.id, precinto_id=p.id, datos={"precinto": "800001"},
                               pdf=b"%PDF-1.4 viejo", sha256="b" * 64))
    db.flush()
    return o.id, t.id


def objetos() -> set[tuple]:
    with dbmod.get_engine().connect() as con:
        filas = con.execute(text("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
        return {(t, n, " ".join((s or "").split())) for t, n, s in filas}


def contenido() -> dict:
    """Todas las filas de todas las tablas (menos la versión del esquema)."""
    with dbmod.get_engine().connect() as con:
        return {t: con.execute(text(f'SELECT * FROM "{t}" ORDER BY 1')).fetchall() for t in Base.metadata.tables}


def salud() -> None:
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert con.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert compare_metadata(MigrationContext.configure(con, opts={"compare_type": True}), Base.metadata) == []


# ------------------------------------------------------------------ migración 0008

def test_migracion_0008_ida_vuelta_y_reintento_sobre_base_poblada(sistema, monkeypatch):
    assert revision_head() == "0008"
    final = objetos()
    assert not RETIRADOS & {n for _, n, _ in final}
    command.downgrade(_config(), "0007")
    previo = objetos()
    assert {n for _, n, _ in previo - final} == RETIRADOS and not final - previo     # solo cambian esos tres
    with dbmod.session_scope() as db:
        poblar(db)
    datos = contenido()

    original = Operations.execute

    def con_corte(self, sql, *args, **kwargs):
        if str(sql).startswith("DROP TRIGGER") and "tarifada_estado" in str(sql):
            raise RuntimeError("corte simulado")
        return original(self, sql, *args, **kwargs)
    monkeypatch.setattr(Operations, "execute", con_corte)
    with pytest.raises(RuntimeError, match="corte simulado"):
        command.upgrade(_config(), "head")
    assert revision_actual() == "0007" and objetos() == previo and contenido() == datos   # nada a medias
    monkeypatch.undo()

    monkeypatch.setenv("SERMAR_DATA_DIR", str(sistema.db_file.parents[1]))
    command.upgrade(_config(), "head")
    assert revision_actual() == "0008" and objetos() == final and contenido() == datos
    salud()
    command.downgrade(_config(), "0007")
    assert objetos() == previo and contenido() == datos
    command.upgrade(_config(), "head")
    assert objetos() == final and contenido() == datos


# ------------------------------------------------------------------ los datos viejos se conservan

def test_orden_de_una_campania_vieja_es_una_orden_comun(db, admin):
    oid, _ = poblar(db)
    o = db.get(OrdenTrabajo, oid)
    ordenes.cambiar_estado(db, o, "ingresado", admin)
    ordenes.cambiar_estado(db, o, "cancelado", admin)
    ordenes.eliminar(db, o, admin)
    db.commit()
    item = db.scalar(select(CampanaItem))
    copia = db.scalar(select(RegistroActividad).where(RegistroActividad.accion == "orden.eliminar")).detalle
    assert copia["renglones_de_campana"] == [item.id]                            # el vínculo perdido queda anotado
    assert db.get(OrdenTrabajo, oid) is None and item.orden_id is None and item.estado == "tarifada"
    assert db.scalar(select(Certificado)).pdf == b"%PDF-1.4 viejo"
    assert db.scalar(select(CertificadoPrecinto)).pdf == b"%PDF-1.4 viejo"


@pytest.mark.parametrize("sql", [
    "DELETE FROM certificados", "UPDATE certificados SET numero = 'X'", "DELETE FROM tarifada_eventos",
    "UPDATE tarifada_eventos SET detalle = 'x'", "DELETE FROM certificados_precinto",
    "UPDATE certificados_precinto SET numero = 'X'",
])
def test_los_certificados_viejos_siguen_protegidos_en_la_base(db, sql):
    poblar(db)
    db.commit()
    with pytest.raises(Exception, match="no se"), dbmod.get_engine().begin() as con:
        con.execute(text(sql))


# ------------------------------------------------------------------ pantallas

def test_los_modulos_no_estan_en_el_menu_ni_responden(client, db, admin):
    oid, tid = poblar(db)
    eid = db.get(OrdenTrabajo, oid).equipo_id
    db.commit()
    hacer_login(client)
    for ruta in ("/tarifadas", "/tarifadas/items/1", "/tarifadas/certificados/1/pdf", "/precintados",
                 "/precintados/nuevo", "/precintados/1/pdf"):
        assert client.get(ruta).status_code == 404, ruta
    for ruta in ("/", f"/clientes/{tid}", f"/equipos/{eid}", f"/ordenes/{oid}"):
        r = client.get(ruta)
        assert r.status_code == 200 and "/tarifadas" not in r.text and "/precintados" not in r.text, ruta
