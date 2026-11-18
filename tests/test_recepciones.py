"""Recepción digital: reglas del servicio (validación, coincidencias, estados, orden de trabajo, certificado).
Datos ficticios: patentes ZZ…, teléfonos con 499 después del código de área, relojes 9xxxx, precintos 8xxxxx."""
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from app.core import db as dbmod
from app.core.errores import ErrorValidacion
from app.models import (Entidad, Licencia, OrdenTrabajo, Precinto, Recepcion, RecepcionEvento, RegistroActividad,
                        Vehiculo)
from app.models.constantes import EstadoRecepcion as ER, RelacionRecepcion
from app.services import (asignaciones, entidades, equipos, licencias, ordenes, recepciones as svc, tarifadas,
                          vehiculos)

ANTES = date.today() - timedelta(days=90)
TEL_FICHA = "297 499-0001"
TEL_RECEPCION = "297 499-0002"
DATOS = {"licencia": "71", "patente": "ZZ 111 ZZ", "nombre": "Prueba Entregador", "telefono": TEL_RECEPCION,
         "relacion": RelacionRecepcion.CHOFER, "relacion_detalle": ""}


def unidad(db, admin, n=1, whatsapp=TEL_FICHA):
    """Titular con licencia «7n» y una unidad: vehículo ZZ nnn ZZ + reloj 9000n con precinto 80000n."""
    t = entidades.crear(db, {"nombre": "Prueba", "apellido": f"Titular{n}", "whatsapp": whatsapp})
    lic = licencias.crear(db, {"numero": f"7{n}", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v = vehiculos.crear(db, {"patente": f"ZZ{n}{n}{n}ZZ", "marca": "Fiat"})
    e = equipos.crear(db, {"id_reloj": f"9000{n}", "marca": "FUL-MAR"})
    a = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e.id, fecha=ANTES, actor=admin,
                             precinto_numero=f"80000{n}", agregar=True)
    return t, lic, v, e, a


def recibir(db, **cambios) -> Recepcion:
    return svc.registrar(db, {**DATOS, **cambios}, "Aviso de prueba", True)


def contar(db, modelo) -> int:
    return db.scalar(select(func.count()).select_from(modelo))


# ------------------------------------------------------------------ validación

def test_campos_obligatorios(db):
    _, errores = svc.validar_formulario({})
    assert set(errores) == {"licencia", "patente", "nombre", "telefono", "relacion"}


@pytest.mark.parametrize("telefono", ["297 499-0002", "0297 15 499 0002", "+54 9 297 499 0002", "2974990002"])
def test_telefono_valido_se_normaliza_y_conserva_el_original(db, telefono):
    limpio, errores = svc.validar_formulario({**DATOS, "telefono": telefono})
    assert not errores and limpio["telefono"] == telefono
    r = recibir(db, telefono=telefono)
    assert r.telefono_informado == telefono and r.telefono_normalizado == "2974990002" == r.telefono_contacto


@pytest.mark.parametrize("telefono", ["99999", "hola", "11 499", "297 499-0002 int 5 x 99 99 99 99 99 99 99"])
def test_telefono_invalido(telefono):
    _, errores = svc.validar_formulario({**DATOS, "telefono": telefono})
    assert "telefono" in errores


def test_selector_de_relacion_solo_acepta_las_opciones(db):
    for valor in RelacionRecepcion.TODOS:
        _, errores = svc.validar_formulario({**DATOS, "relacion": valor, "relacion_detalle": "Vecino"})
        assert "relacion" not in errores
    for valor in ("jefe", "Titular de la licencia", "", "<b>"):
        _, errores = svc.validar_formulario({**DATOS, "relacion": valor})
        assert "relacion" in errores


def test_otro_exige_detalle_y_las_demas_opciones_lo_ignoran(db):
    _, errores = svc.validar_formulario({**DATOS, "relacion": "otro", "relacion_detalle": " "})
    assert "relacion_detalle" in errores
    r = recibir(db, relacion="otro", relacion_detalle="Mecánico de confianza")
    assert r.relacion_detalle == "Mecánico de confianza" and r.relacion_legible.endswith("Mecánico de confianza")
    limpio, errores = svc.validar_formulario({**DATOS, "relacion": "chofer", "relacion_detalle": "algo"})
    assert not errores and limpio["relacion_detalle"] == ""
    with pytest.raises(IntegrityError):                       # también lo exige la base
        db.execute(text("UPDATE recepciones SET relacion_detalle = NULL WHERE id = :i"), {"i": r.id})
        db.flush()


@pytest.mark.parametrize("nombre", ["Prueba", "<script>alert(1)</script> Prueba", "Prueba 123", "x" * 121])
def test_nombre_invalido(nombre):
    _, errores = svc.validar_formulario({**DATOS, "nombre": nombre})
    assert "nombre" in errores


@pytest.mark.parametrize("campo, valor", [("patente", "ZZ"), ("patente", "ZZZZZZ"), ("patente", "ZZ'; DROP--"),
                                          ("licencia", "abc"), ("licencia", "7" * 21), ("licencia", "71'--")])
def test_licencia_y_patente_invalidas(campo, valor):
    _, errores = svc.validar_formulario({**DATOS, campo: valor})
    assert campo in errores


def test_registrar_valida_otra_vez_y_exige_aceptacion(db):
    with pytest.raises(ErrorValidacion):
        svc.registrar(db, {**DATOS, "telefono": "99999"}, "Aviso", True)
    with pytest.raises(ErrorValidacion, match="aviso de privacidad"):
        svc.registrar(db, DATOS, "Aviso", False)
    assert contar(db, Recepcion) == 0


# ------------------------------------------------------------------ registro y coincidencias

def test_todo_coincide_queda_pendiente_vinculada_y_sin_tocar_fichas(db, admin):
    t, lic, v, e, a = unidad(db, admin, whatsapp="297 499-0002")
    antes = {m: contar(db, m) for m in (Entidad, Licencia, Vehiculo, OrdenTrabajo, Precinto)}
    r = recibir(db)
    assert r.estado == ER.PENDIENTE
    assert (r.licencia_id, r.vehiculo_id, r.entidad_id) == (lic.id, v.id, t.id)
    assert r.coincidencias["telefono"] == "coincide" and r.coincidencias["patente"] == "coincide"
    assert r.licencia_informada == "71" and r.patente_informada == "ZZ 111 ZZ" and r.patente_normalizada == "ZZ111ZZ"
    assert r.aviso_texto == "Aviso de prueba" and r.aviso_version == svc.AVISO_VERSION and len(r.aviso_sha256) == 64
    assert {m: contar(db, m) for m in antes} == antes          # no crea clientes, licencias, vehículos, órdenes ni precintos
    db.refresh(t)
    assert t.whatsapp == "297 499-0002"
    assert [ev.tipo for ev in svc.historial(db, r.id)] == ["recibida"]


def test_licencia_inexistente_queda_para_revisar_sin_crear_titular(db):
    antes = contar(db, Entidad)
    r = recibir(db, licencia="79")
    assert r.estado == ER.PARA_REVISAR and r.licencia_id is None and r.entidad_id is None
    assert any("no está cargada" in m for m in r.coincidencias["motivos"])
    assert contar(db, Entidad) == antes and contar(db, Licencia) == 0


def test_telefono_distinto_avisa_y_no_reemplaza_la_ficha(db, admin):
    t, *_ = unidad(db, admin, whatsapp=TEL_FICHA)
    r = recibir(db)
    assert r.estado == ER.PARA_REVISAR and r.coincidencias["telefono"] == "distinto"
    db.refresh(t)
    assert t.whatsapp == TEL_FICHA


def test_ficha_sin_telefono_se_puede_incorporar_a_mano(db, admin):
    t, *_ = unidad(db, admin, whatsapp=None)
    r = recibir(db)
    assert r.estado == ER.PENDIENTE and r.coincidencias["telefono"] == "ficha_sin_telefono"
    assert any("no tiene teléfono" in a for a in r.coincidencias["avisos"])
    svc.telefono_a_ficha(db, r, admin)
    db.refresh(t)
    assert t.whatsapp == "2974990002"
    with pytest.raises(ErrorValidacion, match="ya tiene un teléfono"):     # nunca reemplaza
        svc.telefono_a_ficha(db, recibir(db, telefono="297 499-0003"), admin)


def test_patente_que_no_coincide_queda_para_revisar(db, admin):
    unidad(db, admin, whatsapp="297 499-0002")
    unidad(db, admin, n=2)
    r = recibir(db, patente="ZZ 222 ZZ")
    assert r.estado == ER.PARA_REVISAR and r.coincidencias["patente"] == "no_coincide" and r.vehiculo_id is None
    assert r.coincidencias["patente_en_otras_licencias"] == ["72"]


def test_posible_duplicado_se_marca_sin_bloquear(db, admin):
    unidad(db, admin, whatsapp="297 499-0002")
    r1 = recibir(db)
    r2 = recibir(db)
    assert r2.posible_duplicado_de_id == r1.id and r2.estado == ER.PARA_REVISAR
    assert r1.posible_duplicado_de_id is None
    r3 = recibir(db, telefono="297 499-0004")                 # otro contacto: no es duplicado
    assert r3.posible_duplicado_de_id is None
    svc.cambiar_estado(db, r1, ER.CANCELADA, "Cargada dos veces", admin)
    svc.cambiar_estado(db, r2, ER.CANCELADA, "Cargada dos veces", admin)
    assert recibir(db).posible_duplicado_de_id is None        # las canceladas no cuentan
    assert contar(db, Recepcion) == 4


def test_duplicado_fuera_de_la_ventana_no_cuenta(db, admin):
    unidad(db, admin, whatsapp="297 499-0002")
    r1 = recibir(db)
    db.execute(text("DROP TRIGGER trg_recepciones_datos_originales"))     # solo en la base temporal de la prueba
    db.execute(text("UPDATE recepciones SET creado_en = :f WHERE id = :i"),
               {"f": r1.creado_en - svc.VENTANA_DUPLICADOS - timedelta(minutes=1), "i": r1.id})
    assert recibir(db).posible_duplicado_de_id is None


def test_licencia_se_reconoce_sin_ceros_ni_espacios(db, admin):
    _, lic, *_ = unidad(db, admin)
    assert svc.buscar_licencia(db, "071") == lic and svc.buscar_licencia(db, " 71 ") == lic
    assert svc.buscar_licencia(db, "710") is None


# ------------------------------------------------------------------ conservación (base de datos)

def test_datos_originales_no_se_modifican_ni_se_borran(db, admin):
    r = recibir(db)
    db.commit()
    for columna in ("nombre_informado", "telefono_informado", "licencia_informada", "aviso_texto", "relacion"):
        with pytest.raises(DatabaseError):
            db.execute(text(f"UPDATE recepciones SET {columna} = 'otro' WHERE id = :i"), {"i": r.id})
        db.rollback()
    with pytest.raises(DatabaseError):
        db.execute(text("DELETE FROM recepciones WHERE id = :i"), {"i": r.id})
    db.rollback()
    with pytest.raises(DatabaseError):
        db.execute(text("UPDATE recepcion_eventos SET detalle = 'x'"))
    db.rollback()
    with pytest.raises(DatabaseError):
        db.execute(text("DELETE FROM recepcion_eventos"))
    db.rollback()
    db.execute(text("UPDATE recepciones SET observaciones_internas = 'se puede' WHERE id = :i"), {"i": r.id})


def test_corregir_contacto_conserva_lo_informado(db, admin):
    r = recibir(db)
    with pytest.raises(ErrorValidacion, match="motivo"):
        svc.corregir_contacto(db, r, "297 499-0005", "", admin)
    with pytest.raises(ErrorValidacion, match="no es válido"):
        svc.corregir_contacto(db, r, "99999", "lo dijo", admin)
    svc.corregir_contacto(db, r, "297 499-0005", "Lo confirmó por teléfono", admin)
    assert r.telefono_contacto == "2974990005" and r.telefono_informado == TEL_RECEPCION
    assert svc.historial(db, r.id)[-1].usuario_nombre == "admin"


# ------------------------------------------------------------------ estados

def test_transiciones_controladas(db, admin, operador):
    r = recibir(db, licencia="79")                            # para revisar, sin licencia
    with pytest.raises(ErrorValidacion, match="vincule"):
        svc.cambiar_estado(db, r, ER.LISTA, None, operador)
    with pytest.raises(ErrorValidacion, match="No se puede pasar"):
        svc.cambiar_estado(db, r, ER.PENDIENTE, None, operador)
    with pytest.raises(ErrorValidacion, match="Generar Orden"):
        svc.cambiar_estado(db, r, ER.OT_GENERADA, None, admin)
    with pytest.raises(ErrorValidacion, match="motivo"):
        svc.cambiar_estado(db, r, ER.CANCELADA, "", operador)
    svc.cambiar_estado(db, r, ER.CANCELADA, "No dejó el reloj", operador)
    assert r.estado == ER.CANCELADA and r.motivo_cancelacion == "No dejó el reloj" and r.revisado_por_id == operador.id
    with pytest.raises(ErrorValidacion, match="administrador"):
        svc.cambiar_estado(db, r, ER.PARA_REVISAR, "Volvió", operador)
    assert svc.transiciones_posibles(r, operador) == [] and svc.transiciones_posibles(r, admin) == [ER.PARA_REVISAR]
    svc.cambiar_estado(db, r, ER.PARA_REVISAR, "Volvió con el reloj", admin)
    with pytest.raises(ErrorValidacion):
        svc.cambiar_estado(db, r, "inventado", None, admin)
    eventos = [(e.estado_anterior, e.estado_nuevo, e.usuario_nombre) for e in svc.historial(db, r.id)]
    assert eventos[1:] == [("para_revisar", "cancelada", "operador"), ("cancelada", "para_revisar", "admin")]
    assert db.scalar(select(func.count()).where(RegistroActividad.accion == "recepcion.estado")) == 2


def test_vincular_licencia_existente_y_pasar_a_lista(db, admin, operador):
    r = recibir(db, licencia="79")
    with pytest.raises(ErrorValidacion, match="No existe"):
        svc.vincular_licencia(db, r, "79", operador)
    t, lic, v, *_ = unidad(db, admin)                         # el personal carga la licencia con las pantallas de siempre
    svc.vincular_licencia(db, r, "71", operador)
    assert (r.licencia_id, r.entidad_id, r.vehiculo_id) == (lic.id, t.id, v.id)
    svc.cambiar_estado(db, r, ER.LISTA, None, operador)
    assert r.estado == ER.LISTA and r.licencia_informada == "79"   # lo informado no cambia


def test_cambio_de_estado_simultaneo_no_se_pisa(sistema, admin):
    s1, s2 = dbmod.get_sessionmaker()(), dbmod.get_sessionmaker()()
    try:
        rid = recibir(s1).id
        s1.commit()
        a1, a2 = s1.get(Recepcion, rid), s2.get(Recepcion, rid)
        svc.cambiar_estado(s1, a1, ER.CANCELADA, "Primero", admin)
        s1.commit()
        with pytest.raises(ErrorValidacion, match="cambió mientras tanto"):
            svc.cambiar_estado(s2, a2, ER.CANCELADA, "Segundo", admin)    # s2 todavía la ve «para revisar»
    finally:
        s1.close()
        s2.close()


# ------------------------------------------------------------------ orden de trabajo

def lista_para_ot(db, admin, **cambios):
    unidad(db, admin, whatsapp="297 499-0002")
    r = recibir(db, **cambios)
    svc.cambiar_estado(db, r, ER.LISTA, None, admin)
    return r


def test_generar_ot_usa_el_circuito_existente_y_la_vincula(db, admin):
    r = lista_para_ot(db, admin)
    precintos_antes = contar(db, Precinto)
    orden = svc.generar_ot(db, r, {}, admin)
    assert orden.numero.startswith("OT-") and orden.tipo == "cambio_tarifa" and orden.estado == "ingresado"
    assert (orden.licencia_id, orden.vehiculo_id, orden.entidad_id) == (r.licencia_id, r.vehiculo_id, r.entidad_id)
    assert orden.equipo_id is not None and f"Recepción digital N.º {r.id}" in orden.observaciones
    assert r.estado == ER.OT_GENERADA and r.orden_id == orden.id and r.ot_generada_por_id == admin.id
    assert contar(db, Precinto) == precintos_antes            # los precintos siguen siendo de la orden
    assert svc.de_orden(db, orden.id) == r
    with pytest.raises(ErrorValidacion, match="ya generó"):
        svc.generar_ot(db, r, {}, admin)
    assert contar(db, OrdenTrabajo) == 1
    assert svc.historial(db, r.id)[-1].tipo == "ot_generada"


def test_generar_ot_exige_lista_y_tipo_valido(db, admin):
    unidad(db, admin, whatsapp="297 499-0002")
    r = recibir(db)
    with pytest.raises(ErrorValidacion, match="Lista para generar"):
        svc.generar_ot(db, r, {}, admin)
    svc.cambiar_estado(db, r, ER.LISTA, None, admin)
    with pytest.raises(ErrorValidacion, match="tipo"):
        svc.generar_ot(db, r, {"tipo": "inventado"}, admin)
    with pytest.raises(ErrorValidacion, match="unidad"):
        svc.generar_ot(db, r, {"unidad": "999999"}, admin)
    assert svc.generar_ot(db, r, {"tipo": "reparacion"}, admin).tipo == "reparacion"


def test_generar_ot_simultaneo_crea_una_sola_orden(sistema, admin):
    with dbmod.session_scope() as db:
        rid = lista_para_ot(db, admin).id
    s1, s2 = dbmod.get_sessionmaker()(), dbmod.get_sessionmaker()()
    try:
        a1, a2 = s1.get(Recepcion, rid), s2.get(Recepcion, rid)
        svc.generar_ot(s1, a1, {}, admin)
        s1.commit()
        with pytest.raises(ErrorValidacion):
            svc.generar_ot(s2, a2, {}, admin)
        s2.rollback()
        assert s2.scalar(select(func.count()).select_from(OrdenTrabajo)) == 1
    finally:
        s1.close()
        s2.close()


def test_la_base_impide_dos_recepciones_con_la_misma_orden(db, admin):
    r = lista_para_ot(db, admin)
    orden = svc.generar_ot(db, r, {}, admin)
    otra = recibir(db, telefono="297 499-0006")
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE recepciones SET orden_id = :o WHERE id = :i"), {"o": orden.id, "i": otra.id})


def test_eliminar_la_orden_devuelve_la_recepcion_a_lista(db, admin):
    r = lista_para_ot(db, admin)
    orden = svc.generar_ot(db, r, {}, admin)
    assert ordenes.resumen_eliminacion(db, orden)["recepciones"] == 1
    numero = orden.numero
    ordenes.eliminar(db, orden, admin)
    db.commit()
    db.refresh(r)
    assert r.estado == ER.LISTA and r.orden_id is None
    assert svc.historial(db, r.id)[-1].tipo == "ot_eliminada"
    assert db.execute(text("PRAGMA foreign_key_check")).fetchall() == []
    assert svc.generar_ot(db, r, {}, admin).numero != numero   # se puede generar otra (el número no se reutiliza)


# ------------------------------------------------------------------ certificado: contacto de la operación

def _tarifada_desde_recepcion(db, admin, whatsapp_ficha):
    t, lic, v, e, a = unidad(db, admin, whatsapp=whatsapp_ficha)
    r = recibir(db, telefono="297 499-0009")
    svc.cambiar_estado(db, r, ER.LISTA, None, admin)
    orden = svc.generar_ot(db, r, {}, admin)
    ordenes.registrar_cambio_precinto(db, orden, "810001", None, None, admin)
    ordenes.cambiar_estado(db, orden, "listo_para_entregar", admin)
    c = tarifadas.crear_campana(db, {"nombre": "Tarifada de prueba", "fecha_inicio": date.today().isoformat()}, admin)
    item = tarifadas.incorporar(db, c, a.id, admin)
    tarifadas.registrar_tarifada(db, item, orden_id=orden.id, actor=admin)
    cert = tarifadas.emitir(db, item, tarifadas.datos_actuales(db, item), admin)
    return t, r, item, cert


def test_certificado_se_envia_al_whatsapp_de_la_recepcion_sin_tocar_la_ficha(db, admin):
    t, r, item, cert = _tarifada_desde_recepcion(db, admin, TEL_FICHA)
    assert tarifadas.contacto_de(db, item) == ("2974990009", tarifadas.ORIGEN_RECEPCION)
    assert "wa.me/5492974990009" in tarifadas.enlace_whatsapp(db, cert)
    (fila,) = tarifadas.filas(db)
    assert fila.telefono == "2974990009" and fila.situacion == "pendiente_envio"
    tarifadas.avanzar(db, cert, "enviado", admin)
    db.refresh(t)
    assert t.whatsapp == TEL_FICHA                             # la ficha no cambió
    svc.corregir_contacto(db, r, "297 499-0008", "Cambió de número", admin)
    assert "wa.me/5492974990008" in tarifadas.enlace_whatsapp(db, cert)


def test_certificado_de_recepcion_se_envia_aunque_la_ficha_no_tenga_telefono(db, admin):
    t, r, item, cert = _tarifada_desde_recepcion(db, admin, None)
    assert tarifadas.filas(db)[0].situacion == "pendiente_envio"
    assert tarifadas.avanzar(db, cert, "enviado", admin).estado == "enviado"
    db.refresh(t)
    assert t.whatsapp is None


def test_sin_recepcion_el_certificado_sigue_usando_la_ficha(db, admin):
    t, lic, v, e, a = unidad(db, admin, whatsapp=TEL_FICHA)
    c = tarifadas.crear_campana(db, {"nombre": "Tarifada de prueba", "fecha_inicio": date.today().isoformat()}, admin)
    item = tarifadas.incorporar(db, c, a.id, admin)
    assert tarifadas.contacto_de(db, item) == ("2974990001", tarifadas.ORIGEN_FICHA)


# ------------------------------------------------------------------ aviso de privacidad

def test_aviso_usa_los_datos_configurados_del_taller(sistema):
    from tests.conftest import TALLER_PRUEBA, escribir_taller
    texto = svc.texto_aviso()
    for clave in ("nombre", "subtitulo", "cuit", "direccion", "telefono"):
        assert TALLER_PRUEBA[clave] in texto
    assert "25.326" in texto and "publicidad" in texto and "certificado" in texto
    escribir_taller(sistema, {})                               # sin configuración: no se inventa nada
    with pytest.raises(ErrorValidacion):
        svc.texto_aviso()


# ------------------------------------------------------------------ migración 0006

def test_migracion_0006_ida_y_vuelta_y_proteccion_de_datos(sistema, admin):
    from alembic import command
    from app.core.migraciones import _config, revision_actual, revision_head
    from sqlalchemy import inspect
    with dbmod.session_scope() as db:
        unidad(db, admin)
    tablas = ("entidades", "licencias", "vehiculos", "equipos", "asignaciones", "precintos", "usuarios")

    def contar_previas():
        with dbmod.get_engine().connect() as con:
            return {t: con.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tablas}
    antes = contar_previas()
    command.downgrade(_config(), "0005")                       # vacías: se pueden quitar
    assert revision_actual() == "0005"
    assert not {"recepciones", "recepcion_eventos"} & set(inspect(dbmod.get_engine()).get_table_names())
    command.upgrade(_config(), "head")                         # sobre una base con datos
    assert revision_actual() == revision_head() and contar_previas() == antes
    with dbmod.get_engine().connect() as con:
        assert con.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert con.execute(text("PRAGMA foreign_key_check")).fetchall() == []
    with dbmod.session_scope() as db:
        recibir(db)
    with pytest.raises(Exception, match="tiene datos"):        # con recepciones, la vuelta atrás se niega
        command.downgrade(_config(), "0005")
    assert revision_actual() == revision_head()
    with dbmod.session_scope() as db:
        assert contar(db, Recepcion) == 1 and contar(db, RecepcionEvento) == 1
