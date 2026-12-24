"""Etapa 4: asignaciones, precintos, propiedad y compraventa de taxímetros."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.errores import ErrorValidacion
from app.models import (AlertaRevision, Asignacion, AsignacionExcepcion, Entidad, Equipo, PropiedadEquipo, Precinto,
                        RegistroActividad)
from app.models.constantes import Rol
from app.services import asignaciones, entidades, equipos, licencias, precintos, propiedad, transacciones, usuarios, vehiculos

HOY = date.today()
AYER = HOY - timedelta(days=1)
HACE_UN_ANIO = HOY - timedelta(days=365)


def persona(db, n="Ana"):
    return entidades.crear(db, {"nombre": n, "apellido": "Test"})


def lic(db, numero, titular=None):
    return licencias.crear(db, {"numero": numero, "titular_id": titular.id if titular else "", "fecha_alta": HACE_UN_ANIO.isoformat()})


def eq(db, id_reloj):
    return equipos.crear(db, {"id_reloj": id_reloj, "marca": "FUL-MAR"})


def veh(db, patente):
    return vehiculos.crear(db, {"patente": patente, "marca": "Toyota"})


def sermar(db):
    return propiedad.entidad_propia(db)


# ---------------- precintos
def filas(db, e):
    return [(p.numero, p.fecha_retiro) for p in db.scalars(select(Precinto).where(Precinto.equipo_id == e.id).order_by(Precinto.id))]


def test_precinto_se_sobrescribe_y_queda_solo_el_ultimo(db, admin):
    e = eq(db, "1")
    p1 = precintos.cambiar_precinto(db, e, "100", HACE_UN_ANIO, "Instalación", admin)
    p2 = precintos.cambiar_precinto(db, e, "101", actor=admin)                         # alcanza con el número
    assert p2.id == p1.id and precintos.ultimo(db, e.id) == p2 and p2.fecha_colocacion == HOY
    assert filas(db, e) == [("101", None)] and p2.numero_normalizado == "101"
    log = db.scalars(select(RegistroActividad).where(RegistroActividad.accion == "precinto.colocar")
                     .order_by(RegistroActividad.id.desc())).first()
    assert log.detalle["anterior"] == "100" and log.detalle["numero"] == "101"          # el anterior, solo en la actividad


def test_precinto_numeros_repetidos_permitidos(db, admin):
    e1, e2 = eq(db, "1"), eq(db, "2")
    precintos.cambiar_precinto(db, e1, "555", actor=admin)
    precintos.cambiar_precinto(db, e2, "555", actor=admin)                               # en otro reloj
    precintos.cambiar_precinto(db, e1, " 555 ", actor=admin)                             # y en el mismo
    assert precintos.ultimo(db, e1.id).numero == precintos.ultimo(db, e2.id).numero == "555"
    with pytest.raises(ErrorValidacion, match="Ingrese"):
        precintos.cambiar_precinto(db, e1, "  ", actor=admin)
    assert precintos.ultimo(db, e1.id).numero == "555"


def test_precinto_sin_control_de_fecha(db, admin):
    """Pedido del usuario (0.8.0): la fecha del precinto es un dato libre, no se controla."""
    e = eq(db, "1")
    futura = HOY + timedelta(days=30)
    assert precintos.cambiar_precinto(db, e, "100", futura, actor=admin).fecha_colocacion == futura
    assert precintos.cambiar_precinto(db, e, "101", HACE_UN_ANIO, actor=admin).fecha_colocacion == HACE_UN_ANIO


def test_precintos_historicos_se_conservan_sin_tocarse(db, admin):
    """Base de una versión anterior: filas retiradas. No se modifican, aunque el reloj no tenga precinto en uso."""
    e = eq(db, "1")
    db.add_all([Precinto(equipo_id=e.id, numero="801", fecha_colocacion=HACE_UN_ANIO, fecha_retiro=AYER),
                Precinto(equipo_id=e.id, numero="800", fecha_retiro=HACE_UN_ANIO)])       # cargado después, más viejo
    db.flush()
    assert precintos.ultimo(db, e.id).numero == "801"
    precintos.cambiar_precinto(db, e, "802", actor=admin)
    precintos.cambiar_precinto(db, e, "803", actor=admin)
    assert filas(db, e) == [("801", AYER), ("800", HACE_UN_ANIO), ("803", None)]
    assert precintos.ultimo(db, e.id).numero == "803"
    assert equipos.listar(db, "803").total == 1 and equipos.listar(db, "801").total == 0  # se busca solo por el último


# ---------------- asignaciones
def test_instalar_sin_precinto_y_define_propietario(db, admin):
    t = persona(db)
    l, e, v = lic(db, "10", t), eq(db, "1"), veh(db, "AA111AA")
    a = asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=None, actor=admin)   # el precinto es opcional
    assert a.fecha_inicio == HOY and precintos.ultimo(db, e.id) is None
    assert propiedad.vigente(db, e.id).entidad_id == t.id               # el titular es el dueño
    assert e.ubicacion == "en_vehiculo"


def test_cambio_de_taximetro_conserva_historial_y_libera_el_viejo(db, admin):
    t = persona(db)
    l, e1, e2, v = lic(db, "10", t), eq(db, "1"), eq(db, "2"), veh(db, "AA111AA")
    asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e1.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="1")
    asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e2.id, fecha=AYER, actor=admin, precinto_numero="2")
    hist = licencias.historial_asignaciones(db, l.id)
    assert len(hist) == 2 and hist[1].fecha_fin == AYER and hist[0].equipo_id == e2.id and hist[0].fecha_fin is None
    assert precintos.ultimo(db, e1.id).numero == "1"                     # retirarlo no borra su último número
    assert e1.ubicacion == "taller"
    l2 = lic(db, "11", persona(db, "Beto"))                              # el equipo viejo puede ir a otra licencia
    asignaciones.cambiar(db, l2, vehiculo_id=None, equipo_id=e1.id, fecha=HOY, actor=admin, precinto_numero="3")


def test_equipo_no_puede_estar_en_dos_licencias(db, admin):
    l1, l2, e = lic(db, "1", persona(db)), lic(db, "2", persona(db, "B")), eq(db, "1")
    asignaciones.cambiar(db, l1, vehiculo_id=None, equipo_id=e.id, fecha=None, actor=admin, precinto_numero="1")
    with pytest.raises(ErrorValidacion, match="ya está instalado en la licencia 1"):
        asignaciones.cambiar(db, l2, vehiculo_id=None, equipo_id=e.id, fecha=None, actor=admin, precinto_numero="2")


def test_solo_el_vehiculo_no_pide_precinto(db, admin):
    l, e, v1, v2 = lic(db, "1", persona(db)), eq(db, "1"), veh(db, "AA111AA"), veh(db, "BB222BB")
    asignaciones.cambiar(db, l, vehiculo_id=v1.id, equipo_id=e.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="1")
    asignaciones.cambiar(db, l, vehiculo_id=v2.id, equipo_id=e.id, fecha=AYER, actor=admin)      # cambia solo el auto
    assert precintos.ultimo(db, e.id).numero == "1" and len(licencias.historial_asignaciones(db, l.id)) == 2
    with pytest.raises(ErrorValidacion, match="No hay cambios"):
        asignaciones.cambiar(db, l, vehiculo_id=v2.id, equipo_id=e.id, fecha=None, actor=admin)


def test_vehiculo_en_dos_licencias_solo_con_excepcion_de_administrador(db, admin, operador):
    l1, l2, v = lic(db, "1", persona(db)), lic(db, "2", persona(db, "B")), veh(db, "AA111AA")
    asignaciones.cambiar(db, l1, vehiculo_id=v.id, equipo_id=None, fecha=None, actor=admin)
    with pytest.raises(ErrorValidacion, match="Un administrador puede autorizar"):
        asignaciones.cambiar(db, l2, vehiculo_id=v.id, equipo_id=None, fecha=None, actor=admin)
    with pytest.raises(ErrorValidacion, match="Solo un administrador"):
        asignaciones.cambiar(db, l2, vehiculo_id=v.id, equipo_id=None, fecha=None, actor=operador, motivo_excepcion="x")
    nueva = asignaciones.cambiar(db, l2, vehiculo_id=v.id, equipo_id=None, fecha=None, actor=admin,
                                 motivo_excepcion="Comparten el auto por turnos")
    (exc,) = asignaciones.excepciones_de(db, [nueva.id])
    assert exc.autorizado_por_id == admin.id and "turnos" in exc.motivo and exc.autorizado_en
    assert exc.asignacion_conflicto_id == asignaciones.vigente(db, l1.id).id    # a qué asignaciones corresponde


def test_superposicion_de_fechas_historicas(db, admin):
    l1, l2, e = lic(db, "1", persona(db)), lic(db, "2", persona(db, "B")), eq(db, "1")
    asignaciones.cambiar(db, l1, vehiculo_id=None, equipo_id=e.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="1")
    asignaciones.cambiar(db, l1, vehiculo_id=None, equipo_id=None, fecha=AYER, actor=admin)     # lo retiran ayer
    with pytest.raises(ErrorValidacion, match="se superpone"):
        asignaciones.cambiar(db, l2, vehiculo_id=None, equipo_id=e.id, fecha=HACE_UN_ANIO + timedelta(days=30),
                             actor=admin, precinto_numero="2")
    asignaciones.cambiar(db, l2, vehiculo_id=None, equipo_id=e.id, fecha=AYER, actor=admin, precinto_numero="2")  # mismo día: ok


def test_fechas_invalidas(db, admin):
    t = persona(db)
    l = lic(db, "1", t)
    e = eq(db, "1")
    with pytest.raises(ErrorValidacion, match="futura"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=HOY + timedelta(days=3), actor=admin, precinto_numero="1")
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=AYER, actor=admin, precinto_numero="1")
    with pytest.raises(ErrorValidacion, match="anterior al inicio"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=None, fecha=HACE_UN_ANIO, actor=admin)


def test_retirar_taximetro_deja_el_vehiculo(db, admin):
    l, e, v = lic(db, "1", persona(db)), eq(db, "1"), veh(db, "AA111AA")
    asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=e.id, fecha=AYER, actor=admin, precinto_numero="1")
    nueva = asignaciones.cambiar(db, l, vehiculo_id=v.id, equipo_id=None, fecha=HOY, actor=admin)
    assert nueva.vehiculo_id == v.id and nueva.equipo_id is None and precintos.ultimo(db, e.id).numero == "1"


def test_licencia_de_baja_o_equipo_retirado_no_aceptan_cambios(db, admin):
    l, e = lic(db, "1", persona(db)), eq(db, "1")
    e.estado = "retirado"
    with pytest.raises(ErrorValidacion, match="retirado"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=None, actor=admin, precinto_numero="1")
    l.estado = "baja"
    with pytest.raises(ErrorValidacion, match="baja"):
        asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=None, fecha=None, actor=admin)


def test_equipo_de_otro_dueno_instalado_genera_aviso(db, admin):
    ana, beto = persona(db), persona(db, "Beto")
    e = eq(db, "1")
    propiedad.transferir(db, e, beto.id, None, "compró")
    l = lic(db, "1", ana)
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=None, actor=admin, precinto_numero="1")
    assert propiedad.vigente(db, e.id).entidad_id == beto.id            # se respeta al dueño real
    assert db.scalar(select(AlertaRevision).where(AlertaRevision.tipo == "propietario_distinto"))


# ---------------- titular y propiedad
def test_cambiar_titular_lleva_el_taximetro_al_nuevo_dueno(db, admin):
    a, b = persona(db), persona(db, "Beto")
    l, e = lic(db, "1", a), eq(db, "1")
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="1")
    licencias.cambiar_titular(db, l, b.id, HOY, "transferencia", admin)
    hist = equipos.historial_propiedad(db, e.id)
    assert [h.entidad_id for h in hist] == [b.id, a.id] and hist[1].fecha_fin == HOY       # historial completo
    assert asignaciones.vigente(db, l.id).equipo_id == e.id                                # sigue instalado, sin tocar


def test_cambiar_titular_respeta_si_el_dueno_era_otro(db, admin):
    a, b, c = persona(db), persona(db, "Beto"), persona(db, "Carla")
    l, e = lic(db, "1", a), eq(db, "1")
    propiedad.transferir(db, e, c.id, None, "compró")
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="1")
    licencias.cambiar_titular(db, l, b.id, HOY, None, admin)
    assert propiedad.vigente(db, e.id).entidad_id == c.id


def test_transferir_valida(db):
    a = persona(db)
    e = eq(db, "1")
    propiedad.transferir(db, e, a.id, None, None)
    with pytest.raises(ErrorValidacion, match="ya es"):
        propiedad.transferir(db, e, a.id, None, None)
    with pytest.raises(ErrorValidacion, match="no existe"):
        propiedad.transferir(db, e, 99999, None, None)


# ---------------- compraventa
def tx_datos(e, v, c, **extra):
    return {"tipo": "venta_sermar", "equipo_id": e.id, "vendedor_id": v.id, "comprador_id": c.id,
            "precio": "150.000,50", "forma_pago": "transferencia", **extra}


def test_venta_de_sermar_transfiere_propiedad_y_guarda_importe_en_centavos(db, admin):
    s, cli = sermar(db), persona(db)
    e = eq(db, "1")
    propiedad.transferir(db, e, s.id, None, "stock del taller")
    tx = transacciones.crear(db, tx_datos(e, s, cli), admin)
    assert tx.estado == "pendiente" and tx.precio_centavos == 15000050
    assert propiedad.vigente(db, e.id).entidad_id == s.id                    # todavía no cambió
    transacciones.concretar(db, tx, admin)
    p = propiedad.vigente(db, e.id)
    assert p.entidad_id == cli.id and p.transaccion_id == tx.id and tx.estado == "concretada"
    assert len(equipos.historial_propiedad(db, e.id)) == 2


def test_la_transaccion_no_altera_el_historial_tecnico(db, admin):
    ana, beto = persona(db), persona(db, "Beto")
    l, e = lic(db, "1", ana), eq(db, "1")
    asignaciones.cambiar(db, l, vehiculo_id=None, equipo_id=e.id, fecha=HACE_UN_ANIO, actor=admin, precinto_numero="77")
    antes = (len(licencias.historial_asignaciones(db, l.id)), filas(db, e))
    tx = transacciones.crear(db, tx_datos(e, ana, beto, tipo="entre_taxistas", concretar="1"), admin)
    despues = (len(licencias.historial_asignaciones(db, l.id)), filas(db, e))
    assert antes == despues and propiedad.vigente(db, e.id).entidad_id == beto.id
    assert db.scalar(select(AlertaRevision).where(AlertaRevision.tipo == "propietario_distinto"))  # sigue en la licencia de Ana


def test_reglas_de_partes_segun_el_tipo(db, admin):
    s, a, b = sermar(db), persona(db), persona(db, "Beto")
    e = eq(db, "1")
    with pytest.raises(ErrorValidacion, match="vendedor debe ser SERMAR"):
        transacciones.crear(db, tx_datos(e, a, b, tipo="venta_sermar"), admin)
    with pytest.raises(ErrorValidacion, match="comprador debe ser SERMAR"):
        transacciones.crear(db, tx_datos(e, a, b, tipo="compra_sermar"), admin)
    with pytest.raises(ErrorValidacion, match="ni el vendedor ni el comprador"):
        transacciones.crear(db, tx_datos(e, s, a, tipo="intermediacion"), admin)
    with pytest.raises(ErrorValidacion, match="misma parte"):
        transacciones.crear(db, tx_datos(e, a, a, tipo="entre_taxistas"), admin)
    with pytest.raises(ErrorValidacion, match="Elija el tipo"):
        transacciones.crear(db, tx_datos(e, a, b, tipo=""), admin)


def test_solo_el_propietario_puede_vender(db, admin):
    a, b, c = persona(db), persona(db, "Beto"), persona(db, "Carla")
    e = eq(db, "1")
    propiedad.transferir(db, e, a.id, None, None)
    with pytest.raises(ErrorValidacion, match="propietario actual"):
        transacciones.crear(db, tx_datos(e, b, c, tipo="entre_taxistas"), admin)


def test_intermediacion_cobra_comision_y_compra_de_sermar(db, admin):
    s, a, b = sermar(db), persona(db), persona(db, "Beto")
    e = eq(db, "1")
    propiedad.transferir(db, e, a.id, None, None)
    tx = transacciones.crear(db, tx_datos(e, a, b, tipo="intermediacion", comision="5.000", concretar="1"), admin)
    assert tx.comision_centavos == 500000 and propiedad.vigente(db, e.id).entidad_id == b.id
    with pytest.raises(ErrorValidacion, match="no lleva comisión"):
        transacciones.crear(db, tx_datos(e, b, a, tipo="entre_taxistas", comision="1"), admin)
    with pytest.raises(ErrorValidacion, match="solo corresponde a una intermediación"):
        transacciones.crear(db, tx_datos(e, b, s, tipo="compra_sermar", comision="1"), admin)
    compra = transacciones.crear(db, tx_datos(e, b, s, tipo="compra_sermar", concretar="1"), admin)
    assert propiedad.vigente(db, e.id).entidad_id == s.id and compra.estado == "concretada"


def test_anular_solo_pendientes_y_no_se_concreta_dos_veces(db, admin):
    s, a = sermar(db), persona(db)
    e = eq(db, "1")
    propiedad.transferir(db, e, s.id, None, None)
    tx = transacciones.crear(db, tx_datos(e, s, a), admin)
    transacciones.anular(db, tx, admin)
    with pytest.raises(ErrorValidacion, match="pendientes"):
        transacciones.concretar(db, tx, admin)
    tx2 = transacciones.crear(db, tx_datos(e, s, a, concretar="1"), admin)
    with pytest.raises(ErrorValidacion, match="no se anula"):
        transacciones.anular(db, tx2, admin)
    with pytest.raises(ErrorValidacion, match="pendientes"):
        transacciones.concretar(db, tx2, admin)


def test_importes_invalidos(db, admin):
    s, a = sermar(db), persona(db)
    e = eq(db, "1")
    propiedad.transferir(db, e, s.id, None, None)
    with pytest.raises(ErrorValidacion):
        transacciones.crear(db, tx_datos(e, s, a, precio="-5"), admin)
    with pytest.raises(ErrorValidacion, match="Forma de pago"):
        transacciones.crear(db, tx_datos(e, s, a, forma_pago="trueque"), admin)
