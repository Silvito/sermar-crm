"""Tarifadas y certificados: campañas, tarifada respaldada por la orden de trabajo, certificado PDF, WhatsApp
asistido, seguimiento y versiones.
Datos ficticios: patentes ZZ…, relojes 9xxxx, precintos 8xxxxx, teléfonos inventados."""
import re
import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import Asignacion, Certificado, Entidad, OrdenTrabajo, Precinto, RegistroActividad, TarifadaEvento
from app.services import (asignaciones, certificado_pdf, entidades, equipos, licencias, ordenes, precintos,
                          tarifadas as svc, vehiculos)
from app.services.secuencias import siguiente_numero
from tests.conftest import TALLER_PRUEBA, escribir_taller, hacer_login, token_csrf

HOY = date.today()
ANTES = HOY - timedelta(days=90)
TEL = "297 499-0001"          # ficticio
TEL_NORMAL = "2974990001"


def unidad(db, admin, n=1, whatsapp=None, nombre="Prueba"):
    """Titular con licencia «7n» y una unidad: vehículo ZZ 11n ZZ + reloj 9000n con precinto 80000n."""
    t = entidades.crear(db, {"nombre": nombre, "apellido": f"Titular{n}", "whatsapp": whatsapp})
    lic = licencias.crear(db, {"numero": f"7{n}", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v = vehiculos.crear(db, {"patente": f"ZZ{n}{n}{n}ZZ", "marca": "Fiat", "modelo": "Cronos"})
    e = equipos.crear(db, {"id_reloj": f"9000{n}", "marca": "FUL-MAR"})
    a = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin,
                             precinto_numero=f"80000{n}", agregar=True)
    return t, lic, v, e, a


def campana(db, admin, nombre="Tarifada diciembre 2026"):
    return svc.crear_campana(db, {"nombre": nombre, "fecha_inicio": HOY.isoformat()}, admin)


def orden_tarifa(db, admin, item, precinto="810001", estado="listo_para_entregar"):
    """Orden de cambio de tarifa de la unidad del renglón, con el precinto colocado (hoy) y en el estado pedido."""
    o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id)}, admin)
    if precinto:
        ordenes.registrar_cambio_precinto(db, o, precinto, None, None, admin)
    if estado != "ingresado":
        ordenes.cambiar_estado(db, o, estado, admin)
    return o


def tarifar(db, admin, item, precinto="810001"):
    o = orden_tarifa(db, admin, item, precinto)
    svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)
    return o


def preparado(db, admin, n=1, whatsapp=TEL, tarifada=True):
    t, lic, v, e, a = unidad(db, admin, n, whatsapp)
    c = db.scalar(select(svc.CampanaTarifa)) or campana(db, admin)
    item = svc.incorporar(db, c, a.id, admin)
    if tarifada:
        tarifar(db, admin, item, f"81000{n}")
    return t, item, e, v, lic


# ------------------------------------------------------------------ 1-2 campañas e incorporación

def test_crear_campana_y_nombre_unico(db, admin):
    c = campana(db, admin)
    assert c.id and c.fecha_inicio == HOY
    with pytest.raises(ErrorValidacion, match="Ya existe"):
        svc.crear_campana(db, {"nombre": "tarifada  DICIEMBRE 2026"}, admin)
    with pytest.raises(ErrorValidacion, match="nombre"):
        svc.crear_campana(db, {"nombre": " "}, admin)


def test_incorporar_unidades_existentes_sin_duplicar_datos(db, admin):
    t, lic, v, e, a = unidad(db, admin, 1)
    unidad(db, admin, 2)
    sin_titular = licencias.crear(db, {"numero": "79"})
    e9 = equipos.crear(db, {"id_reloj": "90009"})
    asignaciones.cambiar(db, sin_titular, vehiculo_id=None, equipo_id=e9.id, fecha=ANTES, actor=admin,
                         precinto_numero="800009", agregar=True)
    c = campana(db, admin)
    item = svc.incorporar(db, c, a.id, admin)
    assert (item.entidad_id, item.licencia_id, item.equipo_id) == (t.id, lic.id, e.id)   # apunta, no copia
    with pytest.raises(ErrorValidacion, match="ya está incluido"):
        svc.incorporar(db, c, a.id, admin)
    cantidad, avisos = svc.incorporar_todas(db, c, admin)
    assert cantidad == 1 and len(avisos) == 1 and "79" in avisos[0]                     # sin titular: se avisa
    assert svc.resumen(svc.filas(db, c.id))["incluidos"] == 2


# ------------------------------------------------------------------ 3 tarifada respaldada por la orden de trabajo

def test_tarifada_toma_el_precinto_de_la_orden_sin_duplicarlo(db, admin):
    _, item, e, _, _ = preparado(db, admin, tarifada=False)
    o = orden_tarifa(db, admin, item, "810001")
    precinto_orden = precintos.vigente(db, e.id)
    cantidad = len(db.scalars(select(Precinto).where(Precinto.equipo_id == e.id)).all())
    p = svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)
    assert p.id == precinto_orden.id and p.orden_id == o.id                               # el mismo registro
    assert len(db.scalars(select(Precinto).where(Precinto.equipo_id == e.id)).all()) == cantidad   # no se crea otro
    assert (item.estado, item.orden_id, item.precinto_id) == ("tarifada", o.id, p.id)
    assert item.tarifada_fecha == p.fecha_colocacion
    assert "OT-" in svc.historial(db, item.id)[0].detalle
    with pytest.raises(ErrorValidacion, match="ya estaba registrada"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_tarifada_exige_elegir_una_orden(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    for valor in (None, "", "abc", 99999):
        with pytest.raises(ErrorValidacion, match="Elija la orden"):
            svc.registrar_tarifada(db, item, orden_id=valor, actor=admin)


def test_tarifada_rechaza_orden_de_otro_taximetro(db, admin):
    _, item, _, _, _ = preparado(db, admin, 1, tarifada=False)
    _, item2, _, _, _ = preparado(db, admin, 2, tarifada=False)
    o2 = orden_tarifa(db, admin, item2, "810002")
    with pytest.raises(ErrorValidacion, match="otro taxímetro"):
        svc.registrar_tarifada(db, item, orden_id=o2.id, actor=admin)


def test_tarifada_rechaza_orden_de_otra_licencia(db, admin):
    _, item, e, _, _ = preparado(db, admin, 1, tarifada=False)
    t2, lic2, _, _, _ = unidad(db, admin, 2)
    o = ordenes.crear(db, {"tipo": "cambio_tarifa", "entidad_id": str(t2.id), "licencia_id": str(lic2.id),
                           "equipo_id": str(e.id)}, admin)                 # mismo taxímetro, otra licencia
    ordenes.registrar_cambio_precinto(db, o, "810003", None, None, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    with pytest.raises(ErrorValidacion, match="otra licencia"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_tarifada_rechaza_orden_de_otro_tipo(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = ordenes.crear(db, {"tipo": "reparacion", "unidad": str(item.asignacion_id)}, admin)
    ordenes.registrar_cambio_precinto(db, o, "810001", None, None, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    with pytest.raises(ErrorValidacion, match="no es de cambio de tarifa"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_tarifada_rechaza_orden_cancelada(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = orden_tarifa(db, admin, item, "810001", estado="cancelado")
    with pytest.raises(ErrorValidacion, match="cancelada"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


@pytest.mark.parametrize("estado", ["ingresado", "en_reparacion", "aprobado", "esperando_repuestos"])
def test_tarifada_rechaza_orden_que_no_esta_lista(db, admin, estado):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = orden_tarifa(db, admin, item, "810001", estado=estado)
    with pytest.raises(ErrorValidacion, match="todavía está"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)
    sirven, en_curso = svc.ordenes_para(db, item)
    assert sirven == [] and [x[0].id for x in en_curso] == [o.id]                         # se informa por qué no


@pytest.mark.parametrize("estado", ["listo_para_entregar", "entregado"])
def test_tarifada_acepta_orden_lista_o_entregada(db, admin, estado):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = orden_tarifa(db, admin, item, "810001", estado=estado)
    assert svc.ordenes_para(db, item)[0] == [o]                                           # sugerida (única)
    assert svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin).numero == "810001"
    assert item.orden_id == o.id


def test_tarifada_rechaza_orden_sin_precinto(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id)}, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    with pytest.raises(ErrorValidacion, match="no tiene registrado el precinto"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_tarifada_rechaza_precinto_anterior_a_la_campana(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id)}, admin)
    ordenes.registrar_cambio_precinto(db, o, "810001", HOY - timedelta(days=10), None, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    with pytest.raises(ErrorValidacion, match="antes del inicio de la campaña"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_una_orden_no_respalda_dos_renglones(db, admin):
    _, item, _, _, _ = preparado(db, admin)                                               # usa su orden
    otra = campana(db, admin, "Tarifada marzo 2027")
    item2 = svc.incorporar(db, otra, item.asignacion_id, admin)                           # mismo taxímetro
    with pytest.raises(ErrorValidacion, match="ya respalda otra tarifada"):
        svc.registrar_tarifada(db, item2, orden_id=item.orden_id, actor=admin)
    assert svc.ordenes_para(db, item2) == ([], [])
    db.commit()
    with pytest.raises(IntegrityError):                                                   # también la base
        db.execute(text("UPDATE campana_items SET orden_id = :o WHERE id = :i"), {"o": item.orden_id, "i": item2.id})
    db.rollback()


def test_orden_vinculada_no_se_cancela_ni_se_elimina(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    with pytest.raises(ErrorValidacion, match="no se puede cancelar"):
        ordenes.cambiar_estado(db, o, "cancelado", admin)
    assert ordenes.resumen_eliminacion(db, o)["bloqueos"]
    with pytest.raises(ErrorValidacion, match="no se puede eliminar"):
        ordenes.eliminar(db, o, admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)                                     # entregar sí
    db.commit()
    with pytest.raises(DatabaseError, match="no se puede cancelar"):                      # la base también lo impide
        db.execute(text("UPDATE ordenes_trabajo SET estado = 'cancelado' WHERE id = :i"), {"i": o.id})
    db.rollback()
    with pytest.raises(DatabaseError, match="no se puede eliminar"):
        db.execute(text("DELETE FROM ordenes_trabajo WHERE id = :i"), {"i": o.id})
    db.rollback()
    libre = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id)}, admin)
    ordenes.cambiar_estado(db, libre, "cancelado", admin)                                 # sin tarifada: se cancela


def test_tarifada_rechaza_taximetro_que_ya_no_esta_en_la_licencia(db, admin):
    _, item, e, v, lic = preparado(db, admin, tarifada=False)
    o = orden_tarifa(db, admin, item, "810001")
    asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=None, fecha=HOY, actor=admin,
                         asignacion_id=item.asignacion_id)                                 # se retiró el reloj
    with pytest.raises(ErrorValidacion, match="ya no figura instalado"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)


def test_certificado_toma_el_precinto_de_la_orden_y_lo_congela(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    cert = svc.emitir(db, item, {**svc.datos_actuales(db, item), "precinto": "819999"}, admin)   # se ignora
    assert cert.datos["precinto"] == "810001" and b"810001" in cert.pdf and b"819999" not in cert.pdf
    assert cert.datos["orden_id"] == o.id and cert.datos["orden_numero"] == o.numero
    assert cert.datos["precinto_fecha_colocacion"] == HOY.isoformat() and cert.datos["precinto_id"] == item.precinto_id
    assert o.numero.encode() not in cert.pdf                                              # no se imprime


def test_cambio_posterior_en_la_orden_no_altera_el_certificado_y_se_corrige_con_version(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    db.commit()
    pdf_v1, datos_v1 = v1.pdf, dict(v1.datos)
    ordenes.registrar_cambio_precinto(db, o, "810077", None, "Número mal tipeado", admin)     # se corrige en la orden
    db.commit()
    db.expire_all()
    assert db.get(Certificado, v1.id).pdf == pdf_v1 and db.get(Certificado, v1.id).datos == datos_v1
    with pytest.raises(ErrorValidacion, match="motivo"):
        svc.corregir(db, v1, {}, "", admin)
    v2 = svc.corregir(db, db.get(Certificado, v1.id), {"precinto": "811111"}, "Precinto corregido en la orden", admin)
    db.commit()
    assert v2.version == 2 and v2.datos["precinto"] == "810077" and b"810077" in v2.pdf        # toma lo de la orden
    assert v2.datos["orden_numero"] == o.numero and v2.motivo_correccion == "Precinto corregido en la orden"
    db.expire_all()
    viejo = db.get(Certificado, v1.id)
    assert viejo.pdf == pdf_v1 and viejo.datos == datos_v1 and viejo.reemplazado_en is not None   # se conserva
    assert db.get(svc.CampanaItem, item.id).precinto_id == precintos.vigente(db, e.id).id
    assert "810077" in " ".join(ev.detalle or "" for ev in svc.historial(db, item.id))


def entregada_con_certificado(db, admin):
    """Renglón tarifado con su orden ENTREGADA y el certificado v1 emitido y guardado."""
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    db.commit()
    return item, o, e, v1


def test_reapertura_administrativa_de_orden_vinculada(db, admin, operador):
    item, o, _, _ = entregada_con_certificado(db, admin)
    with pytest.raises(ErrorValidacion, match="solo puede reabrirla un administrador"):
        ordenes.cambiar_estado(db, o, "listo_para_entregar", operador)
    with pytest.raises(ErrorValidacion, match="no puede volver a un estado anterior"):
        ordenes.cambiar_estado(db, o, "en_reparacion", admin)                 # ni reabriendo
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    assert o.estado == "listo_para_entregar" and not o.cerrada and o.cerrada_en is None
    renglon = db.get(svc.CampanaItem, item.id)                                # sigue vinculada a su renglón
    assert (renglon.estado, renglon.orden_id) == ("tarifada", o.id)


@pytest.mark.parametrize("estado", ["ingresado", "en_diagnostico", "presupuestado", "esperando_aprobacion",
                                    "aprobado", "en_reparacion", "esperando_repuestos"])
def test_orden_vinculada_no_retrocede_de_listo_para_entregar(db, admin, estado):
    _, item, _, _, _ = preparado(db, admin)                                   # orden lista y vinculada
    o = db.get(OrdenTrabajo, item.orden_id)
    with pytest.raises(ErrorValidacion, match="no puede volver a un estado anterior"):
        ordenes.cambiar_estado(db, o, estado, admin)
    assert o.estado == "listo_para_entregar"
    libre = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id)}, admin)
    ordenes.cambiar_estado(db, libre, "listo_para_entregar", admin)
    ordenes.cambiar_estado(db, libre, estado, admin)                          # sin tarifada: sin cambios
    assert libre.estado == estado


def test_correccion_del_precinto_con_reapertura_y_version_nueva(db, admin):
    item, o, e, v1 = entregada_con_certificado(db, admin)
    pdf_v1, datos_v1, hash_v1 = v1.pdf, dict(v1.datos), v1.sha256
    with pytest.raises(ErrorValidacion, match="está entregado"):              # cerrada: hay que reabrirla
        ordenes.registrar_cambio_precinto(db, o, "810077", None, "Número mal tipeado", admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    ordenes.registrar_cambio_precinto(db, o, "810077", None, "Número mal tipeado", admin)
    historial_precintos = {p.numero: p for p in db.scalars(select(Precinto).where(Precinto.orden_id == o.id))}
    assert historial_precintos["810001"].fecha_retiro is not None                 # el anterior queda en el historial
    assert precintos.vigente(db, e.id).numero == "810077"
    v2 = svc.corregir(db, v1, {}, "Precinto corregido en la orden", admin)     # con la orden lista: se puede
    ordenes.cambiar_estado(db, o, "entregado", admin)
    db.commit()
    assert (v2.version, v2.datos["precinto"], v2.reemplaza_id) == (2, "810077", v1.id) and b"810077" in v2.pdf
    db.expire_all()
    viejo = db.get(Certificado, v1.id)
    assert (viejo.pdf, viejo.datos, viejo.sha256) == (pdf_v1, datos_v1, hash_v1)    # la v1 queda intacta
    assert viejo.datos["precinto"] == "810001" and viejo.reemplazado_en is not None
    assert hash_v1 != v2.sha256 and svc.certificado_vigente(db, item.id).id == v2.id


def test_sin_orden_habilitada_no_se_emite_ni_se_genera_version(db, admin):
    """Defensa del servicio aunque faltara la protección de la base: en esta base TEMPORAL se quita el trigger de
    estados para simular una orden que quedó en un estado no habilitado."""
    _, item, _, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    db.execute(text("DROP TRIGGER trg_ordenes_tarifada_estado"))
    db.commit()
    db.execute(text("UPDATE ordenes_trabajo SET estado = 'en_reparacion' WHERE id = :i"), {"i": o.id})
    db.expire_all()
    with pytest.raises(ErrorValidacion, match="todavía está"):
        svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)               # volver a lista sí se permite
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    db.commit()
    pdf_v1, hash_v1 = v1.pdf, v1.sha256
    db.execute(text("UPDATE ordenes_trabajo SET estado = 'en_reparacion' WHERE id = :i"), {"i": o.id})
    db.expire_all()
    with pytest.raises(ErrorValidacion, match="todavía está"):
        svc.corregir(db, v1, {"dominio": "ZZ222ZZ"}, "Dominio mal tipeado", admin)
    assert db.scalar(text("SELECT count(*) FROM certificados")) == 1
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    v2 = svc.corregir(db, db.get(Certificado, v1.id), {"dominio": "ZZ222ZZ"}, "Dominio mal tipeado", admin)
    db.commit()
    assert v2.version == 2 and v2.datos["dominio"] == "ZZ222ZZ"
    db.expire_all()
    assert (db.get(Certificado, v1.id).pdf, db.get(Certificado, v1.id).sha256) == (pdf_v1, hash_v1)


ANTERIORES = ["ingresado", "en_diagnostico", "presupuestado", "esperando_aprobacion", "aprobado", "en_reparacion",
              "esperando_repuestos"]


def _estado_sql(db, orden_id, estado, **extra):
    columnas = ", ".join(["estado = :e"] + [f"{k} = :{k}" for k in extra])
    db.execute(text(f"UPDATE ordenes_trabajo SET {columnas} WHERE id = :i"), {"e": estado, "i": orden_id, **extra})
    db.commit()


def _estado_en_base(db, orden_id):
    return db.execute(text("SELECT estado FROM ordenes_trabajo WHERE id = :i"), {"i": orden_id}).scalar()


@pytest.mark.parametrize("estado", ANTERIORES)
def test_base_impide_que_una_orden_vinculada_retroceda(db, admin, estado):
    """Directo contra SQLite (sin el servicio), desde «listo para entregar» y desde «entregado»."""
    _, item, _, _, _ = preparado(db, admin)
    oid = item.orden_id
    db.commit()
    for desde in ("listo_para_entregar", "entregado"):
        _estado_sql(db, oid, desde)
        with pytest.raises(DatabaseError, match="solo puede estar lista para entregar o entregada"):
            db.execute(text("UPDATE ordenes_trabajo SET estado = :e WHERE id = :i"), {"e": estado, "i": oid})
        db.rollback()
        assert _estado_en_base(db, oid) == desde


def test_base_permite_los_estados_habilitados_y_la_reapertura(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    oid = item.orden_id
    db.commit()
    _estado_sql(db, oid, "entregado", fecha_fin=HOY.isoformat(), cerrada_en=f"{HOY.isoformat()} 10:00:00")
    _estado_sql(db, oid, "listo_para_entregar", fecha_fin=None, cerrada_en=None)       # reapertura administrativa
    _estado_sql(db, oid, "listo_para_entregar")                                        # mismo estado: no se bloquea
    _estado_sql(db, oid, "entregado")
    db.execute(text("UPDATE ordenes_trabajo SET observaciones = 'nota', total_centavos = 0 WHERE id = :i"), {"i": oid})
    db.commit()                                                                         # otras columnas: normal
    assert _estado_en_base(db, oid) == "entregado"
    with pytest.raises(DatabaseError, match="no se puede cancelar"):                    # lo frena el otro trigger
        db.execute(text("UPDATE ordenes_trabajo SET estado = 'cancelado' WHERE id = :i"), {"i": oid})
    db.rollback()
    with pytest.raises(DatabaseError, match="no se puede eliminar"):
        db.execute(text("DELETE FROM ordenes_trabajo WHERE id = :i"), {"i": oid})
    db.rollback()


def test_base_no_afecta_ordenes_sin_tarifada(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    libre = orden_tarifa(db, admin, item, "810001")                                      # lista, sin vincular
    oid = libre.id
    db.commit()
    for estado in ANTERIORES + ["listo_para_entregar", "entregado", "en_reparacion", "cancelado"]:
        _estado_sql(db, oid, estado)
        assert _estado_en_base(db, oid) == estado
    ordenes.eliminar(db, db.get(OrdenTrabajo, oid), admin)                              # y se puede eliminar
    db.commit()
    assert db.get(OrdenTrabajo, oid) is None


def test_reapertura_y_correccion_por_el_servicio_pasan_el_trigger(db, admin):
    item, o, _, v1 = entregada_con_certificado(db, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    db.commit()                                                                         # el UPDATE llega a la base
    ordenes.registrar_cambio_precinto(db, o, "810077", None, "Número mal tipeado", admin)
    svc.corregir(db, v1, {}, "Precinto corregido en la orden", admin)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    db.commit()
    assert _estado_en_base(db, o.id) == "entregado"


def test_orden_vinculada_ofrece_solo_estados_permitidos_en_pantalla(client, admin):
    with dbmod.session_scope() as db:
        _, item, _, _, _ = preparado(db, admin)
        oid = item.orden_id
    entrar(client)
    html = client.get(f"/ordenes/{oid}").text
    opciones = html[html.index('name="estado"'):html.index("</select>", html.index('name="estado"'))]
    assert "listo_para_entregar" in opciones and "entregado" in opciones
    assert "en_reparacion" not in opciones and "cancelado" not in opciones


# ------------------------------------------------------------------ 4-6 certificado y teléfono

def test_generar_certificado_con_datos_existentes(db, admin):
    t, item, e, v, lic = preparado(db, admin)
    datos = svc.datos_actuales(db, item)
    assert datos["dominio"] == "ZZ111ZZ" and datos["vehiculo_marca"] == "Fiat Cronos"
    assert datos["reloj_numero"] == "90001" and datos["reloj_marca"] == "FUL-MAR"
    assert datos["titular"] == t.nombre_completo and datos["licencia"] == "71" and datos["precinto"] == "810001"
    assert datos["observaciones"] == "CAMBIO DE TARIFA"
    cert = svc.emitir(db, item, datos, admin)
    assert cert.numero == f"{HOY.year}-0001" and cert.version == 1 and cert.estado == "generado"
    assert cert.entidad_id == t.id and cert.equipo_id == e.id and cert.licencia_id == lic.id
    assert cert.pdf.startswith(b"%PDF-1.4") and cert.pdf.rstrip().endswith(b"%%EOF")
    fijos = [getattr(certificado_pdf, k) for k in ("TITULO_1", "TITULO_2", "ORDENANZA", "LEYENDA_FIRMA",
                                                    "LEYENDA_SELLO")]
    del_taller = [TALLER_PRUEBA["nombre"].upper(), TALLER_PRUEBA["direccion"].upper(),
                  f"HABILITACIÓN MUNICIPAL N.º {TALLER_PRUEBA['habilitacion']}", f"TEL. {TALLER_PRUEBA['telefono']}",
                  f"I.B. {TALLER_PRUEBA['ingresos_brutos']}", f"CUIT {TALLER_PRUEBA['cuit']}"]
    for valor in [f.encode("cp1252") for f in fijos + del_taller] + [
            b"ZZ111ZZ", b"90001", b"810001", b"CAMBIO DE TARIFA",
            b"LA VIOLACI\xd3N DEL PRECINTO DEL RELOJ ES RESPONSABILIDAD"]:
        assert valor in cert.pdf, valor
    for prohibido in (b"INTI", b"HOMOLOGACI", b"FIRMA TITULAR", b"TARIFA APLICADA"):
        assert prohibido not in cert.pdf
    # El titular del taller figura solo en el renglón del encabezado: no hay un firmante con nombre propio.
    assert cert.pdf.count(TALLER_PRUEBA["subtitulo"].upper().encode("cp1252")) == 1
    with pytest.raises(ErrorValidacion, match="ya tiene un certificado"):
        svc.emitir(db, item, datos, admin)


def test_observaciones_se_pueden_escribir_a_mano(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    cert = svc.emitir(db, item, {**svc.datos_actuales(db, item), "observaciones": "Cambio de tarifa y ajuste de reloj"},
                      admin)
    assert cert.datos["observaciones"] == "Cambio de tarifa y ajuste de reloj"
    assert b"CAMBIO DE TARIFA Y AJUSTE DE RELOJ" in cert.pdf


def test_certificado_exige_tarifada_previa(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    with pytest.raises(ErrorValidacion, match="Primero registre la tarifada"):
        svc.emitir(db, item, {}, admin)


def test_sin_telefono_se_genera_igual_y_queda_pendiente_de_contacto(db, admin):
    t, item, _, _, _ = preparado(db, admin, whatsapp=None)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    assert cert.estado == "generado"
    fila = svc.filas(db, item.campana_id)[0]
    assert fila.situacion == "pendiente_contacto" and svc.resumen([fila])["sin_telefono"] == 1
    assert svc.enlace_whatsapp(db, cert) is None
    with pytest.raises(ErrorValidacion, match="teléfono válido"):
        svc.avanzar(db, cert, "enviado", admin)


def test_completar_telefono_actualiza_la_ficha_y_sirve_para_otra_campana(db, admin):
    t, item, _, _, _ = preparado(db, admin, whatsapp=None)
    with pytest.raises(ErrorValidacion, match="no es válido"):
        svc.guardar_telefono(db, t, "4123", admin, item)
    svc.guardar_telefono(db, t, "0297 15 499-0001", admin, item)
    assert db.get(Entidad, t.id).whatsapp == TEL_NORMAL                                   # en la ficha del cliente
    assert svc.filas(db, item.campana_id)[0].situacion == "sin_certificado"
    otra = campana(db, admin, "Tarifada marzo 2027")
    svc.incorporar_todas(db, otra, admin)
    assert svc.filas(db, otra.id)[0].telefono == TEL_NORMAL                               # se reutiliza
    tipos = [ev.tipo for ev in svc.historial(db, item.id)]
    assert "telefono_cargado" in tipos


def test_telefono_cargado_al_generar_el_certificado(db, admin):
    t, item, _, _, _ = preparado(db, admin, whatsapp=None)
    cert = svc.emitir(db, item, {**svc.datos_actuales(db, item), "telefono": "+54 9 297 499-0001"}, admin)
    assert db.get(Entidad, t.id).whatsapp == TEL_NORMAL and svc.enlace_whatsapp(db, cert)


@pytest.mark.parametrize("entrada,esperado", [
    ("297 499-0001", "2974990001"), ("0297-15-499-0001", "2974990001"), ("+54 9 297 4990001", "2974990001"),
    ("5492974990001", "2974990001"), ("11 4999-0001", "1149990001"), ("0011 15 4999 0001", "1149990001"),
    ("9990001", None), ("", None), (None, None), ("abc", None), ("0800 999 0001", None),
])
def test_normalizar_telefono(entrada, esperado):
    assert svc.normalizar_telefono(entrada) == esperado


def test_completar_datos_faltantes_guarda_en_la_ficha_solo_lo_vacio(db, admin):
    t, item, e, v, _ = preparado(db, admin)
    e.marca, v.marca, v.modelo = None, None, None
    db.flush()
    datos = svc.datos_actuales(db, item)
    assert datos["reloj_marca"] == "" and datos["vehiculo_marca"] == ""
    cert = svc.emitir(db, item, {**datos, "reloj_marca": "DIGITAC", "vehiculo_marca": "Renault",
                                 "dominio": "ZZ999ZZ"}, admin)
    assert e.marca == "DIGITAC" and v.marca == "Renault"                                  # completado en la ficha
    assert v.patente == "ZZ111ZZ"                                                         # lo demás no se toca
    assert cert.datos["dominio"] == "ZZ999ZZ" and "dominio" in cert.datos["corregidos_a_mano"]


# ------------------------------------------------------------------ 7 numeración

def test_numeracion_correlativa_por_anio(db, admin):
    certs = []
    for n in range(1, 4):
        _, item, _, _, _ = preparado(db, admin, n)
        certs.append(svc.emitir(db, item, svc.datos_actuales(db, item), admin))
    assert [c.numero for c in certs] == [f"{HOY.year}-000{i}" for i in (1, 2, 3)]


def test_numero_duplicado_vigente_rechazado_por_la_base(db, admin):
    _, item, _, _, _ = preparado(db, admin, 1)
    c1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    _, item2, _, _, _ = preparado(db, admin, 2)
    datos = {**svc.datos_actuales(db, item2), "fecha": HOY.isoformat()}
    copia = Certificado(numero=c1.numero, version=1, item_id=item2.id, entidad_id=item2.entidad_id,
                        licencia_id=item2.licencia_id, equipo_id=item2.equipo_id, fecha_emision=HOY, datos=datos,
                        pdf=b"%PDF", sha256="0" * 64)
    db.add(copia)
    with pytest.raises(Exception, match="UNIQUE"):
        db.flush()
    db.rollback()


def test_numeracion_concurrente_sin_duplicados(sistema):
    fabrica = dbmod.get_sessionmaker()
    obtenidos, errores = [], []

    def trabajador():
        try:
            for _ in range(10):
                with fabrica() as s:
                    obtenidos.append(siguiente_numero(s, svc.CLAVE_CERTIFICADO, 2026))
                    s.commit()
        except Exception as exc:  # pragma: no cover
            errores.append(exc)

    hilos = [threading.Thread(target=trabajador) for _ in range(6)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert not errores and len(obtenidos) == 60 and len(set(obtenidos)) == 60 and max(obtenidos) == 60


# ------------------------------------------------------------------ 8-13 estados e historial

def test_flujo_completo_de_estados_en_orden(db, admin, operador):
    _, item, _, _, _ = preparado(db, admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    with pytest.raises(ErrorValidacion, match="presentó"):
        svc.avanzar(db, cert, "firmado", operador)
    with pytest.raises(ErrorValidacion, match="firma"):
        svc.avanzar(db, cert, "entregado", operador)
    svc.avanzar(db, cert, "enviado", operador)
    assert cert.estado == "enviado" and cert.enviado_en and cert.presentado_en is None
    assert svc.filas(db, item.campana_id)[0].situacion == "pendiente_presentacion"
    svc.avanzar(db, cert, "enviado", operador, "Lo pidió de nuevo")                       # reenvío: sin cambio
    assert cert.estado == "enviado"
    svc.avanzar(db, cert, "presentado", operador)
    assert cert.estado == "presentado" and cert.firmado_en is None                       # presentado ≠ firmado
    with pytest.raises(ErrorValidacion, match="ya estaba registrado"):
        svc.avanzar(db, cert, "enviado", operador)
    svc.avanzar(db, cert, "firmado", admin)
    assert cert.estado == "firmado" and cert.entregado_en is None                        # firmado ≠ entregado
    svc.avanzar(db, cert, "entregado", operador)
    assert cert.estado == "entregado"
    r = svc.resumen(svc.filas(db, item.campana_id))
    assert (r["enviados"], r["firmados"], r["entregado"], r["pendiente_presentacion"]) == (1, 1, 1, 0)
    with pytest.raises(ErrorValidacion, match="Acción desconocida"):
        svc.avanzar(db, cert, "recibido", admin)


def test_presentado_sin_envio_registrado_queda_anotado(db, admin):
    _, item, _, _, _ = preparado(db, admin, whatsapp=None)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    svc.avanzar(db, cert, "presentado", admin)
    ev = svc.historial(db, item.id)[0]
    assert ev.tipo == "presentado" and "sin envío" in ev.detalle and cert.enviado_en is None


def test_historial_con_fecha_y_usuario(db, admin, operador):
    _, item, _, _, _ = preparado(db, admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    svc.avanzar(db, cert, "enviado", operador)
    eventos = list(reversed(svc.historial(db, item.id)))
    assert [e.tipo for e in eventos] == ["incorporado", "tarifada", "certificado_generado", "enviado"]
    assert eventos[-1].usuario_nombre == "operador" and eventos[-1].usuario_id == operador.id
    assert (eventos[-1].estado_anterior, eventos[-1].estado_nuevo) == ("generado", "enviado")
    assert all(e.fecha for e in eventos) and item.ultima_accion_en == eventos[-1].fecha


def test_historial_no_se_puede_modificar_ni_borrar(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    db.commit()
    with pytest.raises(DatabaseError, match="historial no se modifica"):
        db.execute(text("UPDATE tarifada_eventos SET detalle = 'x'"))
    db.rollback()
    with pytest.raises(DatabaseError, match="historial no se borra"):
        db.execute(text("DELETE FROM tarifada_eventos"))
    db.rollback()


# ------------------------------------------------------------------ 14-15 conservación y versiones

def test_cambios_posteriores_no_modifican_el_certificado(db, admin):
    t, item, e, v, lic = preparado(db, admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    pdf, datos = cert.pdf, dict(cert.datos)
    otro = entidades.crear(db, {"nombre": "Nuevo", "apellido": "Titular"})
    licencias.cambiar_titular(db, lic, otro.id, HOY, "Venta", admin)
    vehiculos.actualizar(db, v, {"patente": "ZZ888ZZ", "marca": "Toyota"}, admin)
    equipos.actualizar(db, e, {"id_reloj": "90077", "marca": "DIGITAC"}, admin)
    precintos.cambiar_precinto(db, e, "810099", HOY, "Reparación", admin)
    db.commit()
    db.expire_all()
    guardado = db.get(Certificado, cert.id)
    assert guardado.pdf == pdf and guardado.datos == datos and guardado.entidad_id == t.id
    assert b"ZZ111ZZ" in guardado.pdf and b"ZZ888ZZ" not in guardado.pdf
    assert guardado in svc.certificados_de_cliente(db, t.id)                              # sigue en su ficha
    assert svc.certificados_de_cliente(db, otro.id) == []


def test_certificado_emitido_no_se_puede_sobrescribir_ni_borrar(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    db.commit()
    for sql in ("UPDATE certificados SET pdf = x'00'", "UPDATE certificados SET datos = '{}'",
                "UPDATE certificados SET numero = '1999-0001'", "UPDATE certificados SET entidad_id = 1"):
        with pytest.raises(DatabaseError, match="no se modifica"):
            db.execute(text(sql))
        db.rollback()
    with pytest.raises(DatabaseError, match="no se borran"):
        db.execute(text("DELETE FROM certificados"))
    db.rollback()


def test_correccion_crea_version_nueva_y_conserva_la_anterior(db, admin, operador):
    t, item, _, _, _ = preparado(db, admin)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    svc.avanzar(db, v1, "enviado", admin)
    pdf_v1 = v1.pdf
    with pytest.raises(ErrorValidacion, match="motivo"):
        svc.corregir(db, v1, {"dominio": "ZZ222ZZ"}, "", operador)
    with pytest.raises(ErrorValidacion, match="No cambió"):
        svc.corregir(db, v1, {}, "Nada", operador)
    v2 = svc.corregir(db, v1, {"dominio": "ZZ222ZZ"}, "Dominio mal tipeado", operador)
    db.commit()
    assert (v2.numero, v2.version, v2.reemplaza_id, v2.estado) == (v1.numero, 2, v1.id, "generado")
    assert v2.identificador == f"{v1.numero} v2" and v2.entidad_id == v1.entidad_id
    assert v2.datos["dominio"] == "ZZ222ZZ" and b"ZZ222ZZ" in v2.pdf and b"VERSI\xd3N 2" in v2.pdf
    db.expire_all()
    viejo = db.get(Certificado, v1.id)
    assert viejo.pdf == pdf_v1 and viejo.estado == "enviado" and viejo.reemplazado_en is not None
    assert svc.certificado_vigente(db, item.id).id == v2.id
    assert [c.version for c in svc.versiones(db, item.id)] == [2, 1]
    with pytest.raises(ErrorValidacion, match="reemplazada"):
        svc.avanzar(db, viejo, "presentado", admin)
    with pytest.raises(DatabaseError, match="reemplazada"):
        db.execute(text("UPDATE certificados SET estado = 'entregado' WHERE id = :i"), {"i": v1.id})
    db.rollback()
    ev = svc.historial(db, item.id)[0]
    assert ev.tipo == "corregido" and "Dominio mal tipeado" in ev.detalle


def test_corregir_firmado_solo_administrador(db, admin, operador):
    _, item, _, _, _ = preparado(db, admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    for paso in ("enviado", "presentado", "firmado"):
        svc.avanzar(db, cert, paso, admin)
    with pytest.raises(ErrorValidacion, match="solo un administrador"):
        svc.corregir(db, cert, {"dominio": "ZZ777ZZ"}, "Error de tipeo", operador)
    assert svc.corregir(db, cert, {"dominio": "ZZ777ZZ"}, "Error de tipeo", admin).version == 2


def test_excluir_de_la_campana_con_motivo(db, admin):
    _, item, _, _, _ = preparado(db, admin, tarifada=False)
    with pytest.raises(ErrorValidacion, match="motivo"):
        svc.excluir(db, item, "", admin)
    svc.excluir(db, item, "El taxímetro se dio de baja", admin)
    assert item.estado == "excluido" and svc.resumen(svc.filas(db, item.campana_id))["incluidos"] == 0
    with pytest.raises(ErrorValidacion, match="quitado"):
        svc.registrar_tarifada(db, item, orden_id=None, actor=admin)


def test_pdf_textos_fijos_del_modelo(sistema):                       # sistema: datos del taller de prueba
    pdf =certificado_pdf.generar({"numero": "2026-0001", "fecha": "01/12/2026", "observaciones": "(prueba) \\ x"})
    assert b"\\(PRUEBA\\) \\\\ X" in pdf                                                   # texto escapado
    assert pdf.count(b"/Type /Page ") == 1                                                 # una sola página


# ------------------------------------------------------------------ pantallas, permisos y acceso

def entrar(client, usuario="admin"):
    assert hacer_login(client, usuario).status_code == 303
    return token_csrf(client)


def post(client, url, t, **datos):
    return client.post(url, data={"csrf_token": t, **datos}, follow_redirects=True)


def sembrar(admin, whatsapp=TEL):
    with dbmod.session_scope() as db:
        t, lic, v, e, a = unidad(db, admin, 1, whatsapp)
        return {"titular": t.id, "asig": a.id, "equipo": e.id}


def test_flujo_por_pantalla(client, admin, operador):
    ids = sembrar(admin)
    t = entrar(client, "operador")
    assert "Tarifadas y certificados" in client.get("/").text
    assert "Todavía no hay campañas" in client.get("/tarifadas").text
    r = post(client, "/tarifadas/campanas/nueva", t, nombre="Tarifada diciembre 2026")
    assert r.status_code == 200 and "Incorporar taxímetros" in r.text
    with dbmod.session_scope() as db:
        cid = db.scalar(select(svc.CampanaTarifa.id))
    r = post(client, f"/tarifadas/campanas/{cid}/incorporar", t, todas="1")
    assert "Se incorporaron 1 taxímetros" in r.text and "Registrar la tarifada" in r.text
    with dbmod.session_scope() as db:
        iid = db.scalar(select(svc.CampanaItem.id))
    r = client.get(f"/tarifadas/items/{iid}")
    assert "Crear orden de cambio de tarifa" in r.text and "tipo=cambio_tarifa" in r.text
    assert 'name="precinto"' not in r.text                                                # no se pide precinto
    nueva = client.get(f"/ordenes/nueva?asignacion_id={ids['asig']}&tipo=cambio_tarifa").text
    assert 'value="cambio_tarifa" selected' in nueva
    r = post(client, f"/tarifadas/items/{iid}/tarifada", t)
    assert "Elija la orden" in r.text
    with dbmod.session_scope() as db:
        o = orden_tarifa(db, admin, db.get(svc.CampanaItem, iid), estado="en_reparacion")
        oid, onum = o.id, o.numero
    r = client.get(f"/tarifadas/items/{iid}")
    assert "todavía está" in r.text and "Crear orden de cambio de tarifa" not in r.text
    with dbmod.session_scope() as db:
        ordenes.cambiar_estado(db, db.get(OrdenTrabajo, oid), "listo_para_entregar", admin)
    r = client.get(f"/tarifadas/items/{iid}")
    assert "Orden sugerida" in r.text and onum in r.text
    r = post(client, f"/tarifadas/items/{iid}/tarifada", t, orden_id=str(oid))
    assert "Tarifada registrada" in r.text and "Generar certificado PDF" in r.text and 'value="ZZ111ZZ"' in r.text
    assert 'name="precinto"' not in r.text and "810001" in r.text and onum in r.text
    r = post(client, f"/tarifadas/items/{iid}/certificado", t, fecha=HOY.isoformat(), vehiculo_marca="Fiat Cronos",
             dominio="ZZ111ZZ", reloj_numero="90001", reloj_marca="FUL-MAR", titular="Prueba Titular1", licencia="71",
             precinto="819999", observaciones="CAMBIO DE TARIFA")                       # el precinto se ignora
    assert "Certificado generado" in r.text and "Abrir WhatsApp" in r.text and "no</strong> registra el envío" in r.text
    with dbmod.session_scope() as db:
        cert_id = db.scalar(select(Certificado.id))
    pdf = client.get(f"/tarifadas/certificados/{cert_id}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    descarga = client.get(f"/tarifadas/certificados/{cert_id}/pdf?descargar=1")
    assert descarga.headers["content-disposition"].startswith("attachment") and "no-store" in descarga.headers["cache-control"]
    # abrir WhatsApp: redirige con el mensaje y NO cambia el estado ni registra nada
    with dbmod.session_scope() as db:
        eventos_antes = db.scalar(text("SELECT count(*) FROM tarifada_eventos"))
    wa = client.get(f"/tarifadas/certificados/{cert_id}/whatsapp", follow_redirects=False)
    assert wa.status_code == 303 and wa.headers["location"].startswith(f"https://wa.me/549{TEL_NORMAL}?text=")
    with dbmod.session_scope() as db:
        assert db.get(Certificado, cert_id).estado == "generado" and db.get(Certificado, cert_id).enviado_en is None
        assert db.scalar(text("SELECT count(*) FROM tarifada_eventos")) == eventos_antes
    for accion, texto in (("enviado", "Envío registrado"), ("presentado", "presentó el certificado impreso"),
                          ("firmado", "firmado y sellado"), ("entregado", "entrega al cliente")):
        r = post(client, f"/tarifadas/certificados/{cert_id}/estado", t, accion=accion)
        assert texto in r.text, accion
    r = client.get(f"/tarifadas/campanas/{cid}")
    assert r.status_code == 200 and "Completo" in r.text
    assert client.get(f"/tarifadas/campanas/{cid}?situacion=entregado", headers={"HX-Request": "true"}).text.count("1 resultado") == 1
    ficha = client.get(f"/clientes/{ids['titular']}").text                               # historial del cliente
    assert "Certificados de tarifa" in ficha and f"{HOY.year}-0001" in ficha
    detalle = client.get(f"/tarifadas/certificados/{cert_id}").text
    assert "Datos impresos en el certificado" in detalle and "ZZ111ZZ" in detalle and "819999" not in detalle
    assert f'href="/ordenes/{oid}"' in detalle and HOY.strftime("%d/%m/%Y") in detalle        # orden de origen
    orden_html = client.get(f"/ordenes/{oid}").text                                          # y desde la orden
    assert "Tarifada diciembre 2026" in orden_html and f"/tarifadas/items/{iid}" in orden_html
    assert f"{HOY.year}-0001" in orden_html and "no se puede cancelar ni eliminar" in orden_html
    r = post(client, f"/ordenes/{oid}/estado", t, estado="cancelado")
    assert "no se puede cancelar" in r.text
    with dbmod.session_scope() as db:
        assert [e.usuario_nombre for e in db.scalars(select(TarifadaEvento))][-1] == "operador"


def test_telefono_y_correccion_por_pantalla(client, admin):
    ids = sembrar(admin, whatsapp=None)
    with dbmod.session_scope() as db:
        c = campana(db, admin)
        item = svc.incorporar(db, c, ids["asig"], admin)
        tarifar(db, admin, item)
        cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
        iid, cert_id = item.id, cert.id
    t = entrar(client)
    r = client.get(f"/tarifadas/items/{iid}")
    assert "pendiente de contacto" in r.text and "Abrir WhatsApp" not in r.text
    assert client.get(f"/tarifadas/certificados/{cert_id}/whatsapp").status_code == 404
    r = post(client, f"/tarifadas/items/{iid}/telefono", t, telefono="12")
    assert "no es válido" in r.text
    r = post(client, f"/tarifadas/items/{iid}/telefono", t, telefono=TEL)
    assert "Teléfono guardado en la ficha del cliente" in r.text and "Abrir WhatsApp" in r.text
    with dbmod.session_scope() as db:
        assert db.get(Entidad, ids["titular"]).whatsapp == TEL_NORMAL
    r = post(client, f"/tarifadas/certificados/{cert_id}/corregir", t, motivo="Marca mal cargada", reloj_marca="DIGITAC")
    assert "nueva versión" in r.text and f"{HOY.year}-0001 v2" in r.text and "reemplazado" in r.text


def test_pdf_y_pantallas_exigen_sesion(client, admin):
    ids = sembrar(admin)
    with dbmod.session_scope() as db:
        item = svc.incorporar(db, campana(db, admin), ids["asig"], admin)
        tarifar(db, admin, item)
        cert_id = svc.emitir(db, item, svc.datos_actuales(db, item), admin).id
    for url in (f"/tarifadas/certificados/{cert_id}/pdf", f"/tarifadas/certificados/{cert_id}",
                f"/tarifadas/certificados/{cert_id}/whatsapp", "/tarifadas", f"/tarifadas/items/{item.id}"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/login"), url
    entrar(client)
    r = client.post(f"/tarifadas/certificados/{cert_id}/estado", data={"accion": "enviado"})
    assert r.status_code == 403                                                           # sin CSRF
    with dbmod.session_scope() as db:
        assert db.get(Certificado, cert_id).estado == "generado"
    assert client.get("/tarifadas/certificados/99999/pdf").status_code == 404


def test_operador_no_corrige_certificado_firmado_por_pantalla(client, admin, operador):
    ids = sembrar(admin)
    with dbmod.session_scope() as db:
        item = svc.incorporar(db, campana(db, admin), ids["asig"], admin)
        tarifar(db, admin, item)
        cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
        for paso in ("enviado", "presentado", "firmado"):
            svc.avanzar(db, cert, paso, admin)
        cert_id, iid = cert.id, item.id
    t = entrar(client, "operador")
    assert "Corregir el certificado" not in client.get(f"/tarifadas/items/{iid}").text
    r = post(client, f"/tarifadas/certificados/{cert_id}/corregir", t, motivo="x", precinto="810009")
    assert "solo un administrador" in r.text
    with dbmod.session_scope() as db:
        assert db.scalar(text("SELECT count(*) FROM certificados")) == 1


# ------------------------------------------------------------------ migración 0005 sobre una base con datos

def test_migracion_0005_sobre_base_con_datos_preexistentes(sistema):
    """Base temporal (nunca la carpeta data): datos cargados con 0004, se baja y se vuelve a subir 0005 sin perder nada."""
    from alembic import command
    from app.core.migraciones import _config, revision_actual, revision_head
    from app.models import Usuario
    from app.models.constantes import Rol
    from app.services import usuarios
    tablas = ("entidades", "licencias", "vehiculos", "equipos", "asignaciones", "precintos", "ordenes_trabajo",
              "usuarios", "registro_actividad")

    def contar():
        with dbmod.get_engine().connect() as con:
            return {t: con.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tablas}

    command.downgrade(_config(), "0004")
    assert revision_actual() == "0004"
    with dbmod.session_scope() as db:                       # datos preexistentes, cargados en el esquema 0004
        admin = usuarios.crear_usuario(db, username="admin", password="Clave-Segura-1", nombre_completo="Admin",
                                       rol=Rol.ADMIN)
        for n in (1, 2):
            t, lic, v, e, a = unidad(db, admin, n)
            o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(a.id)}, admin)
            ordenes.registrar_cambio_precinto(db, o, f"81000{n}", None, None, admin)
            o.estado = "listo_para_entregar"                # directo: en 0004 todavía no existe campana_items
    antes = contar()
    command.upgrade(_config(), "head")
    assert revision_actual() == revision_head()                # 0005 y las posteriores (0006: recepciones)
    assert contar() == antes                                 # no se tocan los datos existentes
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert con.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        triggers = {r[0] for r in con.execute(text("SELECT name FROM sqlite_master WHERE type='trigger'"))}
        indice = con.execute(text("SELECT sql FROM sqlite_master WHERE name='uq_campana_items_orden_id'")).scalar()
        columnas = {r[1] for r in con.execute(text("PRAGMA table_info(campana_items)"))}
    assert {"trg_ordenes_tarifada_no_borrar", "trg_ordenes_tarifada_no_cancelar", "trg_ordenes_tarifada_estado",
            "trg_certificados_no_borrar",
            "trg_tarifada_eventos_no_borrar"} <= triggers
    assert "UNIQUE" in indice.upper() and "orden_id" in columnas
    with dbmod.session_scope() as db:                        # las órdenes que ya existían sirven para la tarifada
        admin = db.scalar(select(Usuario).where(Usuario.username == "admin"))
        c = campana(db, admin)
        svc.incorporar_todas(db, c, admin)
        item = db.scalars(select(svc.CampanaItem).order_by(svc.CampanaItem.id)).first()
        (o,), _ = svc.ordenes_para(db, item)
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)
        svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    command.downgrade(_config(), "0004")                     # vuelta atrás: quedan los datos de antes
    with dbmod.get_engine().connect() as con:
        triggers = {r[0] for r in con.execute(text("SELECT name FROM sqlite_master WHERE type='trigger'"))}
    assert not {t for t in triggers if "tarifada" in t or "certificados" in t}
    assert {k: v for k, v in contar().items() if k != "registro_actividad"} == \
        {k: v for k, v in antes.items() if k != "registro_actividad"}
    command.upgrade(_config(), "head")
    assert revision_actual() == revision_head()


# ------------------------------------------------------------------ B4: la orden es del titular de la licencia

def test_tarifada_rechaza_orden_a_nombre_de_otro_cliente(db, admin):
    t, item, e, v, lic = preparado(db, admin, tarifada=False)
    otro = entidades.crear(db, {"nombre": "Otro", "apellido": "Cliente"})
    o = ordenes.crear(db, {"tipo": "cambio_tarifa", "unidad": str(item.asignacion_id), "entidad_id": str(otro.id)},
                      admin)
    assert o.entidad_id == otro.id and o.licencia_id == lic.id and o.equipo_id == e.id
    ordenes.registrar_cambio_precinto(db, o, "810001", None, None, admin)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)
    with pytest.raises(ErrorValidacion, match="a nombre de otro cliente"):
        svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin)
    sirven, en_curso = svc.ordenes_para(db, item)
    assert sirven == [] and "otro cliente" in en_curso[0][1]
    vinculos = {"entidad_id": str(t.id), "licencia_numero": lic.numero, "vehiculo_id": str(v.id),
                "equipo_id": str(e.id)}
    ordenes.vincular(db, o, vinculos, admin)                                  # se corrige el cliente en la orden
    assert svc.registrar_tarifada(db, item, orden_id=o.id, actor=admin).numero == "810001"
    with pytest.raises(ErrorValidacion, match="No se puede cambiar el cliente"):   # vinculada: ya no se cambia
        ordenes.vincular(db, o, {**vinculos, "entidad_id": str(otro.id)}, admin)


def test_cambio_de_titular_despues_de_la_tarifada_no_bloquea_el_certificado(db, admin):
    _, item, _, _, lic = preparado(db, admin)
    nuevo = entidades.crear(db, {"nombre": "Nuevo", "apellido": "Titular"})
    licencias.cambiar_titular(db, lic, nuevo.id, HOY, "Venta", admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)        # la orden sigue siendo la del trabajo
    assert cert.entidad_id == nuevo.id and cert.datos["titular"] == nuevo.nombre_completo


# ------------------------------------------------------------------ M1: fecha de inicio de la campaña

def test_campana_no_acepta_fecha_de_inicio_futura(db, admin):
    with pytest.raises(ErrorValidacion, match="no puede ser futura"):
        svc.crear_campana(db, {"nombre": "Tarifada futura", "fecha_inicio": (HOY + timedelta(days=1)).isoformat()},
                          admin)
    assert svc.crear_campana(db, {"nombre": "Tarifada hoy"}, admin).fecha_inicio == HOY
    assert svc.crear_campana(db, {"nombre": "Tarifada pasada", "fecha_inicio": ANTES.isoformat()},
                             admin).fecha_inicio == ANTES


# ------------------------------------------------------------------ M2: indicadores = filtros

def _campana_variada(db, admin):
    """Un renglón en cada situación (y uno quitado), para comparar indicadores con filtros."""
    c = campana(db, admin)
    nombres = ["pendiente", "sin_cert", "generado", "presentado", "firmado", "entregado", "sin_tel", "excluido"]
    items = {}
    for n, nombre in enumerate(nombres, 1):
        _, _, _, _, a = unidad(db, admin, n, whatsapp=None if nombre in ("sin_tel", "pendiente") else TEL)
        items[nombre] = svc.incorporar(db, c, a.id, admin)
    svc.excluir(db, items["excluido"], "Dado de baja", admin)
    for nombre in ("sin_cert", "generado", "presentado", "firmado", "entregado", "sin_tel"):
        tarifar(db, admin, items[nombre], f"81000{nombres.index(nombre) + 1}")
    certs = {n: svc.emitir(db, items[n], svc.datos_actuales(db, items[n]), admin)
             for n in ("generado", "presentado", "firmado", "entregado", "sin_tel")}
    for n, pasos in (("presentado", ["enviado", "presentado"]), ("firmado", ["enviado", "presentado", "firmado"]),
                     ("entregado", ["presentado", "firmado", "entregado"])):
        for paso in pasos:
            svc.avanzar(db, certs[n], paso, admin)
    return c


def test_cada_indicador_cuenta_lo_mismo_que_su_filtro(db, admin):
    c = _campana_variada(db, admin)
    filas = svc.filas(db, c.id)
    r = svc.resumen(filas)
    for clave in svc.INDICADORES:
        assert r[clave] == len(svc.filtrar(filas, situacion=clave)), clave
    assert (r["incluidos"], r["excluidos"], r["tarifadas"], r["con_certificado"]) == (7, 1, 6, 5)
    assert (r["sin_telefono"], r["enviados"], r["firmados"], r["entregado"]) == (2, 2, 2, 1)
    assert r["pendiente_presentacion"] == 0 and r["pendiente_tarifada"] == 1 and r["sin_certificado"] == 1


def test_panel_numeros_coinciden_con_los_listados(client, admin):
    with dbmod.session_scope() as db:
        cid = _campana_variada(db, admin).id
    entrar(client)
    html = client.get(f"/tarifadas/campanas/{cid}").text
    tarjetas = dict(re.findall(r'data-indicador="(\w+)"><b>(\d+)</b>', html))
    assert set(tarjetas) == set(svc.INDICADORES)
    for clave, numero in tarjetas.items():
        assert f'href="/tarifadas/campanas/{cid}?situacion={clave}"' in html
        listado = client.get(f"/tarifadas/campanas/{cid}?situacion={clave}", headers={"HX-Request": "true"}).text
        total = int(re.search(r"(\d+) resultados?</p>", listado).group(1))
        assert total == int(numero), clave
        pagina = client.get(f"/tarifadas/campanas/{cid}?situacion={clave}").text
        assert f'value="{clave}" selected' in pagina, clave                 # el selector muestra el filtro


# ------------------------------------------------------------------ M4: el PDF imprime lo registrado, completo

def _textos_pdf(pdf: bytes) -> list[str]:
    crudos = re.findall(rb"\(((?:\\.|[^\\)])*)\) Tj", pdf)
    return [re.sub(rb"\\(.)", rb"\1", t).decode("cp1252") for t in crudos]


def _emitir_con(db, admin, **cambios):
    _, item, _, _, _ = preparado(db, admin)
    return svc.emitir(db, item, {**svc.datos_actuales(db, item), **cambios}, admin)


def test_pdf_observaciones_largas_completas_sin_cortar(db, admin):
    texto = " ".join(f"palabra{n}" for n in range(1, 40))                    # casi 400 caracteres
    assert 350 < len(texto) <= 400
    cert = _emitir_con(db, admin, observaciones=texto)
    impreso = " ".join(_textos_pdf(cert.pdf))
    assert texto.upper() in impreso and cert.datos["observaciones"] == texto
    assert cert.pdf.count(b"/Type /Page ") == 1


def test_pdf_respeta_saltos_de_linea(db, admin):
    cert = _emitir_con(db, admin, observaciones="Línea uno\r\nLínea dos\n\nLínea cuatro")
    textos = _textos_pdf(cert.pdf)
    i = textos.index("LÍNEA UNO")
    assert textos[i:i + 4] == ["LÍNEA UNO", "LÍNEA DOS", "", "LÍNEA CUATRO"]
    assert cert.datos["observaciones"] == "Línea uno\nLínea dos\n\nLínea cuatro"


def test_pdf_tildes_y_signos_habituales_sin_reemplazos(db, admin):
    texto = "¿Ajuste? ¡Sí! N.º 5 – precinto “nuevo” — 10 € ñandú pingüino 1ª 20° 50% (a/b) \\ ok…"
    cert = _emitir_con(db, admin, observaciones=texto, reloj_marca="Señal–Taxímetros")
    textos = _textos_pdf(cert.pdf)
    assert texto.upper() in " ".join(textos) and "SEÑAL–TAXÍMETROS" in textos
    crudo = texto.upper().encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    assert crudo in cert.pdf
    assert sum(t.count("?") for t in textos) == 1                             # solo el que se escribió


@pytest.mark.parametrize("malo", ["Gracias \U0001F600", "Campana \x07", "Ω ohm", "Ruta ✓"])
def test_pdf_rechaza_caracteres_que_no_puede_imprimir(db, admin, malo):
    _, item, _, _, _ = preparado(db, admin)
    with pytest.raises(ErrorValidacion, match="Observaciones.*no puede imprimir"):
        svc.emitir(db, item, {**svc.datos_actuales(db, item), "observaciones": malo}, admin)
    assert svc.certificado_vigente(db, item.id) is None
    with pytest.raises(ErrorValidacion, match="no puede imprimir"):        # el generador tampoco reemplaza
        certificado_pdf.generar({"numero": "2026-0001", "fecha": "01/12/2026", "observaciones": malo})


def test_pdf_avisa_si_las_observaciones_no_entran(db, admin):
    _, item, _, _, _ = preparado(db, admin)
    muchas = "\n".join(f"r {n}" for n in range(1, 31))                     # 30 renglones, < 400 caracteres
    with pytest.raises(ErrorValidacion, match="no entran en la página"):
        svc.emitir(db, item, {**svc.datos_actuales(db, item), "observaciones": muchas}, admin)
    assert svc.certificado_vigente(db, item.id) is None
    nueve = "\n".join(f"renglón {n}" for n in range(1, 10))               # entran achicando la letra
    cert = svc.emitir(db, item, {**svc.datos_actuales(db, item), "observaciones": nueve}, admin)
    assert all(f"RENGLÓN {n}" in _textos_pdf(cert.pdf) for n in range(1, 10))
    tramo = cert.pdf.split(b"OBSERVACIONES")[1].split(b"CERTIFICO")[0]
    assert b" 10.50 Tf" not in tramo and cert.pdf.count(b"/Type /Page ") == 1


def test_pdf_valores_largos_en_dos_renglones_o_aviso(db, admin):
    largo = ("Sociedad de Responsabilidad Limitada de Transporte de Pasajeros Número Uno del Sur Patagónico "
             "y Servicios Complementarios de Remises")
    cert = _emitir_con(db, admin, titular=largo)
    textos = _textos_pdf(cert.pdf)
    i = next(n for n, t in enumerate(textos) if t.startswith("SOCIEDAD"))
    assert f"{textos[i]} {textos[i + 1]}" == largo.upper()                     # dos renglones, completo
    _, item2, _, _, _ = preparado(db, admin, 2)
    with pytest.raises(ErrorValidacion, match="demasiado largo"):
        svc.emitir(db, item2, {**svc.datos_actuales(db, item2), "titular": " ".join([largo] * 4)}, admin)


def test_pdf_palabra_sin_espacios_se_parte_sin_perder_caracteres(db, admin):
    palabra = "X" * 150
    cert = _emitir_con(db, admin, observaciones=palabra)
    trozos = [t for t in _textos_pdf(cert.pdf) if t and set(t) == {"X"}]
    assert len(trozos) > 1 and "".join(trozos) == palabra


# ------------------------------------------------------------------ B2: huella SHA-256 del PDF real

def test_huella_sha256_corresponde_al_pdf_guardado(client, admin):
    import hashlib
    ids = sembrar(admin)
    with dbmod.session_scope() as db:
        item = svc.incorporar(db, campana(db, admin), ids["asig"], admin)
        tarifar(db, admin, item)
        v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
        v2 = svc.corregir(db, v1, {"dominio": "ZZ222ZZ"}, "Dominio mal tipeado", admin)
        ids_cert = (v1.id, v2.id)
    entrar(client)
    with dbmod.session_scope() as db:
        for cid in ids_cert:
            c = db.get(Certificado, cid)
            assert hashlib.sha256(c.pdf).hexdigest() == c.sha256                # el PDF guardado
            descargado = client.get(f"/tarifadas/certificados/{cid}/pdf").content
            assert descargado == c.pdf and hashlib.sha256(descargado).hexdigest() == c.sha256   # el que se entrega
            assert c.sha256 in client.get(f"/tarifadas/certificados/{cid}").text


# ------------------------------------------------------------------ M3: precinto histórico de la orden

def reparar(db, admin, item, precinto="820001"):
    """Reparación posterior a la tarifada: otra orden (no de tarifa) retira el precinto y coloca otro."""
    rep = ordenes.crear(db, {"tipo": "reparacion", "unidad": str(item.asignacion_id)}, admin)
    ordenes.registrar_cambio_precinto(db, rep, precinto, None, "Reparación", admin)
    return rep


def test_emision_con_el_precinto_de_la_orden_todavia_vigente(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    assert precintos.vigente(db, e.id).numero == "810001" and svc.precinto_distinto(db, item) is None
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    assert cert.datos["precinto"] == "810001" and cert.datos["precinto_id"] == precintos.vigente(db, e.id).id


def test_reparacion_posterior_bloquea_la_emision_con_mensaje_claro(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    historico_id = item.precinto_id
    rep = reparar(db, admin, item)
    db.commit()
    assert precintos.vigente(db, e.id).numero == "820001"                        # hoy está instalado otro
    with pytest.raises(ErrorValidacion) as error:
        svc.emitir(db, item, {**svc.datos_actuales(db, item), "precinto": "820001"}, admin)
    mensaje = str(error.value)
    assert "No se puede emitir" in mensaje and f"orden {o.numero} es el 810001" in mensaje
    assert "colocado hoy el 820001" in mensaje and rep.numero in mensaje and "Reparación" in mensaje
    assert "corríjalo desde la orden de trabajo" in mensaje
    db.rollback()
    db.expire_all()
    assert db.scalar(select(Certificado.id)) is None                          # nada se emitió ni se cambió solo
    assert db.get(svc.CampanaItem, item.id).precinto_id == historico_id
    assert svc.precinto_de_orden(db, o.id, e.id).id == historico_id
    aviso = svc.precinto_distinto(db, item)
    assert aviso["historico"].numero == "810001" and aviso["vigente"].numero == "820001"


def test_emision_bloqueada_si_el_taximetro_quedo_sin_precinto(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    precintos.retirar_vigente(db, e, HOY, "Prueba", admin)
    with pytest.raises(ErrorValidacion, match="no tiene ningún precinto vigente"):
        svc.emitir(db, item, svc.datos_actuales(db, item), admin)


def test_ficha_avisa_cuando_el_precinto_instalado_es_otro(client, admin):
    with dbmod.session_scope() as db:
        _, item, _, _, _ = preparado(db, admin)
        iid = item.id
    entrar(client)
    html = client.get(f"/tarifadas/items/{iid}").text
    assert 'data-aviso="precinto-distinto"' not in html                          # coinciden: sin aviso
    with dbmod.session_scope() as db:
        rep_numero = reparar(db, admin, db.get(svc.CampanaItem, iid)).numero
    html = client.get(f"/tarifadas/items/{iid}").text
    assert 'data-aviso="precinto-distinto"' in html and "Precinto registrado en la orden de trabajo" in html
    assert "810001" in html and "820001" in html and rep_numero in html and "Precinto instalado hoy" in html
    assert "no puede emitirse hasta resolver la diferencia" in html


def test_correccion_de_tipeo_despues_de_una_reparacion(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    ordenes.cambiar_estado(db, o, "entregado", admin)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    db.commit()
    pdf_v1, datos_v1, hash_v1 = v1.pdf, dict(v1.datos), v1.sha256
    reparar(db, admin, item)
    db.commit()
    antes = precintos.vigente(db, e.id)
    vigente_datos = (antes.id, antes.numero, antes.fecha_colocacion, antes.orden_id)
    equivocado = db.get(Precinto, item.precinto_id)
    equivocado_datos = (equivocado.numero, equivocado.fecha_colocacion, equivocado.fecha_retiro, equivocado.motivo)
    ordenes.cambiar_estado(db, o, "listo_para_entregar", admin)               # el administrador la reabre
    corregido = ordenes.registrar_cambio_precinto(db, o, "810077", None, "Número mal tipeado", admin)
    db.commit()
    db.expire_all()
    actual = precintos.vigente(db, e.id)                                       # el instalado hoy no cambió
    assert (actual.id, actual.numero, actual.fecha_colocacion, actual.orden_id) == vigente_datos
    eq = db.get(Precinto, equivocado.id)                                       # el equivocado queda en el historial
    assert (eq.numero, eq.fecha_colocacion, eq.fecha_retiro, eq.motivo) == equivocado_datos
    c = db.get(Precinto, corregido.id)                                         # mismo período que el corregido
    assert (c.numero, c.orden_id, c.fecha_colocacion, c.fecha_retiro) == ("810077", o.id, eq.fecha_colocacion,
                                                                            eq.fecha_retiro)
    assert c.motivo == "Número mal tipeado" and "810001" in c.observaciones
    assert svc.precinto_de_orden(db, o.id, e.id).id == c.id
    v2 = svc.corregir(db, db.get(Certificado, v1.id), {}, "Precinto corregido en la orden", admin)
    db.commit()
    assert (v2.version, v2.datos["precinto"], v2.datos["precinto_id"]) == (2, "810077", c.id) and b"810077" in v2.pdf
    assert b"820001" not in v2.pdf
    db.expire_all()
    viejo = db.get(Certificado, v1.id)                                         # la v1 queda intacta
    assert (viejo.pdf, viejo.datos, viejo.sha256) == (pdf_v1, datos_v1, hash_v1) and viejo.reemplazado_en is not None
    assert precintos.vigente(db, e.id).numero == "820001"
    assert db.get(svc.CampanaItem, item.id).precinto_id == c.id
    registro = db.scalar(select(RegistroActividad).where(RegistroActividad.accion == "precinto.corregir"))
    assert registro.usuario_id == admin.id and registro.fecha is not None
    assert (registro.detalle["anterior"], registro.detalle["numero"], registro.detalle["motivo"],
            registro.detalle["orden_id"], registro.detalle["vigente_sin_cambios"]) == (
        "810001", "810077", "Número mal tipeado", o.id, "820001")
    assert "810077" in " ".join(ev.detalle or "" for ev in svc.historial(db, item.id))


def test_correccion_historica_antes_de_emitir_y_validaciones(db, admin):
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    reparar(db, admin, item)
    with pytest.raises(ErrorValidacion, match="ya fue registrado"):            # el número sigue siendo único
        ordenes.registrar_cambio_precinto(db, o, "820001", None, None, admin)
    with pytest.raises(ErrorValidacion, match="futura"):
        ordenes.registrar_cambio_precinto(db, o, "810078", HOY + timedelta(days=1), None, admin)
    c = ordenes.registrar_cambio_precinto(db, o, "810078", None, None, admin)
    assert c.motivo == "Corrección del precinto 810001" and c.fecha_retiro is not None
    assert precintos.vigente(db, e.id).numero == "820001"
    assert svc.precinto_de_orden(db, o.id, e.id).id == c.id                    # la orden ya tiene el corregido
    with pytest.raises(ErrorValidacion, match="es el 810078, pero el taxímetro tiene colocado hoy el 820001"):
        svc.emitir(db, item, svc.datos_actuales(db, item), admin)           # sin certificado: sigue la diferencia


def test_version_nueva_rechazada_si_la_orden_coloco_otro_precinto_que_ya_se_retiro(db, admin):
    """Reemplazo dentro de la propia orden (precinto colocado de verdad) que después retiró una reparación: la
    versión nueva imprimiría un precinto que ya no está en el taxímetro. Distinto de corregir un error de tipeo."""
    _, item, e, _, _ = preparado(db, admin)
    o = db.get(OrdenTrabajo, item.orden_id)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    colocado = ordenes.registrar_cambio_precinto(db, o, "810077", None, "Se cambió el precinto", admin)
    assert colocado.fecha_retiro is None and not precintos.es_correccion_historica(colocado)   # colocado de verdad
    reparar(db, admin, item)
    db.commit()
    datos_v1 = dict(v1.datos)
    with pytest.raises(ErrorValidacion, match="No se puede generar la versión nueva") as error:
        svc.corregir(db, v1, {}, "Precinto cambiado en la orden", admin)
    assert "810077" in str(error.value) and "820001" in str(error.value)
    db.rollback()
    db.expire_all()
    viejo = db.get(Certificado, v1.id)
    assert viejo.reemplazado_en is None and viejo.datos == datos_v1                 # la v1 sigue vigente e intacta
    primero = db.scalar(select(Precinto).where(Precinto.orden_id == o.id, Precinto.numero == "810001"))
    with pytest.raises(ErrorValidacion, match="ya fue reemplazado en la propia orden"):     # ni en el servicio
        precintos.corregir_historico(db, primero, "810078", None, None, admin, orden_id=o.id)


def test_version_nueva_sin_cambio_de_precinto_despues_de_una_reparacion(db, admin):
    """Si la orden no cambió el precinto, corregir otro dato del certificado sigue siendo posible."""
    _, item, _, _, _ = preparado(db, admin)
    v1 = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    reparar(db, admin, item)
    v2 = svc.corregir(db, v1, {"observaciones": "Corrección de un dato"}, "Otro dato", admin)
    assert v2.version == 2 and v2.datos["precinto"] == "810001" and v1.datos["precinto"] == "810001"


def test_correccion_historica_no_pasa_la_fecha_del_retiro(db, admin):
    anterior = Precinto(equipo_id=1, numero="X", fecha_colocacion=ANTES, fecha_retiro=ANTES + timedelta(days=5))
    with pytest.raises(ErrorValidacion, match="posterior al retiro"):
        precintos.corregir_historico(db, anterior, "810099", ANTES + timedelta(days=6), None, admin)
    with pytest.raises(ErrorValidacion, match="sigue vigente"):
        precintos.corregir_historico(db, Precinto(equipo_id=1, numero="Y", fecha_colocacion=ANTES), "810098", None,
                                     None, admin)


def test_orden_sin_tarifada_registra_precinto_como_siempre(db, admin):
    """La corrección histórica solo aplica a órdenes vinculadas: las demás retiran el vigente y colocan el nuevo."""
    _, item, e, _, _ = preparado(db, admin, tarifada=False)
    libre = orden_tarifa(db, admin, item, "810001", estado="ingresado")
    reparar(db, admin, item)
    assert ordenes.precinto_reemplazado_despues(db, libre) is None
    nuevo = ordenes.registrar_cambio_precinto(db, libre, "810079", None, None, admin)
    assert nuevo.fecha_retiro is None and precintos.vigente(db, e.id).id == nuevo.id


def test_rutas_alternativas_siguen_funcionando_y_no_tocan_la_orden(client, admin):
    with dbmod.session_scope() as db:
        _, item, e, v, lic = preparado(db, admin)
        iid, eid, lid, vid, oid, historico_id = item.id, e.id, lic.id, v.id, item.orden_id, item.precinto_id
    t = entrar(client)
    r = post(client, f"/equipos/{eid}/precinto", t, numero="820002", motivo="Reparación")       # cambio suelto
    assert r.status_code == 200 and "Precinto nuevo registrado" in r.text
    r = post(client, f"/tarifadas/items/{iid}/certificado", t)                   # por pantalla: bloqueado y explicado
    assert "No se puede emitir el certificado" in r.text and "820002" in r.text
    with dbmod.session_scope() as db:
        aid = db.scalar(select(Asignacion.id).where(Asignacion.equipo_id == eid, Asignacion.fecha_fin.is_(None)))
    r = post(client, f"/licencias/{lid}/asignacion", t, asignacion_id=str(aid), vehiculo_id=str(vid), equipo_id="")
    assert "Cambio registrado" in r.text                                       # retiro del taxímetro
    with dbmod.session_scope() as db:
        assert precintos.vigente(db, eid) is None
        with pytest.raises(ErrorValidacion, match="ya no figura instalado"):    # sin instalar: no se emite
            svc.emitir(db, db.get(svc.CampanaItem, iid), {}, admin)
        aid = db.scalar(select(Asignacion.id).where(Asignacion.licencia_id == lid, Asignacion.fecha_fin.is_(None)))
    r = post(client, f"/licencias/{lid}/asignacion", t, asignacion_id=str(aid), vehiculo_id=str(vid),
             equipo_id=str(eid), precinto="820003")                            # reinstalación
    assert "Cambio registrado" in r.text
    with dbmod.session_scope() as db:
        vig = precintos.vigente(db, eid)
        assert (vig.numero, vig.motivo, vig.orden_id) == ("820003", "Instalación", None)
        item = db.get(svc.CampanaItem, iid)
        assert (item.orden_id, item.precinto_id) == (oid, historico_id)            # asociaciones intactas
        assert svc.precinto_de_orden(db, oid, eid).id == historico_id
        assert db.scalars(select(Precinto.numero).where(Precinto.orden_id == oid)).all() == ["810001"]
        with pytest.raises(ErrorValidacion, match="colocado hoy el 820003 \\(Instalación"):
            svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    html = client.get(f"/tarifadas/items/{iid}").text
    assert 'data-aviso="precinto-distinto"' in html and "820003" in html and "Instalación" in html
    html = client.get(f"/ordenes/{oid}").text
    assert "Precinto de la tarifada" in html and 'data-aviso="correccion-historica"' in html


# ------------------------------------------------------------------ B4: titular actual al emitir

def test_titular_actual_al_emitir_y_titular_historico_en_la_orden(db, admin):
    t, item, _, _, lic = preparado(db, admin)                    # orden y licencia del mismo titular al vincular
    o = db.get(OrdenTrabajo, item.orden_id)
    assert o.entidad_id == t.id
    nuevo = entidades.crear(db, {"nombre": "Nuevo", "apellido": "Titular"})
    licencias.cambiar_titular(db, lic, nuevo.id, HOY, "Venta", admin)
    cert = svc.emitir(db, item, svc.datos_actuales(db, item), admin)
    assert cert.entidad_id == nuevo.id and cert.datos["titular"] == nuevo.nombre_completo
    assert t.nombre_completo not in str(cert.datos)                           # sin copia del titular anterior
    db.expire_all()
    assert db.get(OrdenTrabajo, o.id).entidad_id == t.id                       # la orden conserva su titular
    assert db.get(svc.CampanaItem, item.id).orden_id == o.id                   # y la tarifada, su orden
