"""Certificados de precintado (CP-AAAA-0001): emisión por rotura y por nueva instalación, instantánea, PDF,
anulación con reemplazo, pantallas y migración 0007.
Todo sobre bases TEMPORALES (fixture `sistema`). Datos ficticios: patentes ZZ…, relojes 9xxxx, precintos 8xxxxx."""
import hashlib
import re
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from app.core import db as dbmod
from app.core.config import BASE_DIR
from app.core.errores import ErrorValidacion
from app.models import Asignacion, CertificadoPrecinto, Precinto, RegistroActividad, Secuencia, Usuario
from app.services import asignaciones, certificados_precinto as svc, equipos, precintos, tarifadas
from tests.conftest import hacer_login, token_csrf
from tests.test_tarifadas import ANTES, HOY, preparado, unidad

ANIO = HOY.year


def rotura(db, admin, asig, numero="820001", **extra):
    return svc.emitir(db, {"motivo": "rotura_precinto", "unidad": str(asig.id), "precinto": numero, **extra}, admin)


def instalacion(db, admin, asig, **extra):
    return svc.emitir(db, {"motivo": "nueva_instalacion", "unidad": str(asig.id), **extra}, admin)


def numeros(db, equipo_id):
    return [(p.numero, p.fecha_retiro) for p in db.scalars(select(Precinto).where(Precinto.equipo_id == equipo_id)
                                                               .order_by(Precinto.id))]


# ------------------------------------------------------------------ emisión por rotura

def test_rotura_coloca_precinto_nuevo_y_emite_certificado(db, admin):
    t, lic, v, e, a = unidad(db, admin)
    anterior = precintos.vigente(db, e.id)
    cert = rotura(db, admin, a)
    db.commit()
    nuevo = precintos.vigente(db, e.id)
    assert cert.numero == f"CP-{ANIO}-0001" and cert.motivo == "rotura_precinto"
    assert nuevo.numero == "820001" and nuevo.motivo == "Rotura de precinto" and nuevo.orden_id is None
    db.refresh(anterior)
    assert anterior.fecha_retiro == HOY                                    # el anterior queda en el historial
    assert cert.precinto_id == nuevo.id and cert.precinto_anterior_id == anterior.id
    assert cert.entidad_id == t.id and cert.licencia_id == lic.id and cert.equipo_id == e.id
    d = cert.datos
    assert (d["titular"], d["licencia"], d["dominio"], d["vehiculo_marca"], d["reloj_numero"], d["reloj_marca"]) == \
        (t.nombre_completo, "71", "ZZ111ZZ", "Fiat Cronos", "90001", "FUL-MAR")
    assert d["precinto"] == "820001" and d["precinto_anterior"] == "800001"
    assert d["observaciones"] == "ROTURA DE PRECINTO" and d["fecha"] == HOY.isoformat()
    assert cert.pdf.startswith(b"%PDF") and cert.sha256 == hashlib.sha256(cert.pdf).hexdigest()
    assert f"CP-{ANIO}-0001".encode() in cert.pdf and b"ROTURA DE PRECINTO" in cert.pdf
    assert db.scalar(select(RegistroActividad).where(RegistroActividad.accion == "certificado_precinto.emitir"))


def test_observaciones_y_fecha_se_pueden_editar(db, admin):
    *_, a = unidad(db, admin)
    ayer = HOY - timedelta(days=1)
    cert = rotura(db, admin, a, observaciones="Precinto dañado por el cliente", fecha=ayer.isoformat())
    assert cert.datos["observaciones"] == "Precinto dañado por el cliente" and cert.fecha_emision == ayer
    assert cert.precinto.fecha_colocacion == ayer


def test_rotura_sin_precinto_previo_deja_el_anterior_vacio(db, admin):
    *_, e, a = unidad(db, admin)
    precintos.retirar_vigente(db, e, HOY, "Prueba")
    cert = rotura(db, admin, a)
    assert cert.precinto_anterior_id is None and cert.datos["precinto_anterior"] is None


@pytest.mark.parametrize("extra, mensaje", [
    ({"precinto": ""}, "Ingrese el número del precinto nuevo"),
    ({"precinto": "800001"}, "ya fue registrado antes"),
    ({"fecha": (HOY + timedelta(days=1)).isoformat()}, "no puede ser futura"),
    ({"motivo": "otro"}, "Elija el motivo"),
    ({"observaciones": "Con emoji 🙂"}, "no puede imprimir"),
])
def test_rotura_rechazada_no_cambia_nada(db, admin, extra, mensaje):
    *_, e, a = unidad(db, admin)
    db.commit()
    antes = numeros(db, e.id)
    with pytest.raises(ErrorValidacion, match=mensaje):
        svc.emitir(db, {"motivo": "rotura_precinto", "unidad": str(a.id), "precinto": "820001", **extra}, admin)
    db.rollback()
    assert numeros(db, e.id) == antes and db.scalar(select(CertificadoPrecinto)) is None


def test_sin_datos_del_taller_no_se_emite_ni_cambia_el_precinto(sistema, db, admin):
    *_, e, a = unidad(db, admin)
    db.commit()
    antes = numeros(db, e.id)
    sistema.taller_file.unlink()
    with pytest.raises(ErrorValidacion, match="no se generó"):
        rotura(db, admin, a)
    db.rollback()
    assert numeros(db, e.id) == antes and db.scalar(select(CertificadoPrecinto)) is None


# ------------------------------------------------------------------ condición previa

def test_exige_unidad_vigente_con_taximetro_y_titular(db, admin):
    t, lic, v, e, a = unidad(db, admin)
    with pytest.raises(ErrorValidacion, match="Elija la unidad"):
        svc.emitir(db, {"motivo": "rotura_precinto", "precinto": "820001"}, admin)
    solo_auto = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=None, fecha=HOY, actor=admin,
                                     asignacion_id=a.id)
    with pytest.raises(ErrorValidacion, match="no tiene taxímetro"):
        rotura(db, admin, solo_auto)
    with pytest.raises(ErrorValidacion, match="ya no está en servicio"):
        rotura(db, admin, a)
    db.rollback()
    t2, lic2, v2, e2, a2 = unidad(db, admin, 2)
    db.execute(text("UPDATE licencia_titulares SET fecha_fin = :h WHERE licencia_id = :l"), {"h": HOY, "l": lic2.id})
    with pytest.raises(ErrorValidacion, match="no tiene titular"):
        rotura(db, admin, a2)


# ------------------------------------------------------------------ nueva instalación

def test_nueva_instalacion_certifica_el_precinto_de_la_instalacion(db, admin):
    *_, e, a = unidad(db, admin)
    p = precintos.vigente(db, e.id)
    cantidad = len(numeros(db, e.id))
    cert = instalacion(db, admin, a)
    assert cert.precinto_id == p.id and cert.datos["precinto"] == "800001"
    assert len(numeros(db, e.id)) == cantidad                              # no se registró otro precinto
    assert cert.datos["observaciones"] == "NUEVA INSTALACIÓN" and cert.precinto_anterior_id is None
    with pytest.raises(ErrorValidacion, match="No hay un precinto de instalación"):
        instalacion(db, admin, a)                                          # ya tiene certificado


def test_nueva_instalacion_toma_como_anterior_el_que_retiro_la_instalacion(db, admin):
    t, lic, v, e, a = unidad(db, admin)
    e2 = equipos.crear(db, {"id_reloj": "90009", "marca": "FUL-MAR"})
    previo = precintos.cambiar_precinto(db, e2, "800009", ANTES - timedelta(days=30), "En taller", admin)
    a2 = asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e2.id, fecha=HOY, actor=admin,
                              precinto_numero="800010", asignacion_id=a.id)
    cert = instalacion(db, admin, a2)
    assert cert.precinto.numero == "800010" and cert.precinto_anterior_id == previo.id
    assert cert.datos["precinto_anterior"] == "800009"


def test_nueva_instalacion_rechaza_precinto_que_no_es_de_la_instalacion(db, admin):
    *_, e, a = unidad(db, admin)
    precintos.cambiar_precinto(db, e, "820005", HOY, "Cambio de tarifa", admin)
    with pytest.raises(ErrorValidacion, match="No hay un precinto de instalación"):
        instalacion(db, admin, a)
    assert svc.precinto_de_instalacion(db, a) is None


# ------------------------------------------------------------------ instantánea, numeración y base

def test_cambios_posteriores_no_modifican_el_certificado(db, admin):
    t, lic, v, e, a = unidad(db, admin)
    cert = rotura(db, admin, a)
    db.commit()
    datos, huella = dict(cert.datos), cert.sha256
    v.marca, v.patente, e.marca, t.apellido = "Otra", "ZZ999ZZ", "DIGITAC", "Cambiado"
    precintos.cambiar_precinto(db, e, "820099", HOY, "Cambio de tarifa", admin)
    db.commit()
    db.refresh(cert)
    assert cert.datos == datos and cert.sha256 == huella and hashlib.sha256(cert.pdf).hexdigest() == huella


def test_numeracion_propia_correlativa_e_independiente_de_tarifadas(db, admin):
    *_, a1 = unidad(db, admin, 1)
    *_, a2 = unidad(db, admin, 2)
    assert rotura(db, admin, a1, "820001").numero == f"CP-{ANIO}-0001"
    assert rotura(db, admin, a2, "820002").numero == f"CP-{ANIO}-0002"
    _, item, *_ = preparado(db, admin, 3)
    assert tarifadas.emitir(db, item, tarifadas.datos_actuales(db, item), admin).numero == f"{ANIO}-0001"
    claves = {s.clave: s.ultimo for s in db.scalars(select(Secuencia))}
    assert claves[svc.CLAVE_SECUENCIA] == 2 and claves[tarifadas.CLAVE_CERTIFICADO] == 1


def test_certificado_no_se_puede_modificar_ni_borrar(db, admin):
    *_, a = unidad(db, admin)
    rotura(db, admin, a)
    db.commit()
    for sql in ("UPDATE certificados_precinto SET pdf = x'00'", "UPDATE certificados_precinto SET datos = '{}'",
                "UPDATE certificados_precinto SET numero = 'CP-1999-0001'",
                "UPDATE certificados_precinto SET precinto_id = 1", "UPDATE certificados_precinto SET motivo = 'x'"):
        with pytest.raises(DatabaseError, match="no se modifica"):
            db.execute(text(sql))
        db.rollback()
    with pytest.raises(DatabaseError, match="no se borran"):
        db.execute(text("DELETE FROM certificados_precinto"))
    db.rollback()


def test_base_impide_dos_certificados_activos_del_mismo_precinto(db, admin):
    *_, a = unidad(db, admin)
    rotura(db, admin, a)
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(text("INSERT INTO certificados_precinto (numero, motivo, fecha_emision, licencia_id, equipo_id, "
                        "entidad_id, precinto_id, datos, pdf, sha256, creado_en, actualizado_en) SELECT "
                        "'CP-1999-0001', motivo, fecha_emision, licencia_id, equipo_id, entidad_id, precinto_id, datos, "
                        "pdf, sha256, creado_en, actualizado_en FROM certificados_precinto"))
    db.rollback()


def test_aviso_de_tarifada_pendiente_no_bloquea(db, admin):
    _, item, e, *_ = preparado(db, admin)
    asig = db.get(Asignacion, item.asignacion_id)
    avisos = svc.aviso_tarifadas(db, e.id)
    assert len(avisos) == 1 and "810001" in avisos[0] and "todavía no tiene certificado" in avisos[0]
    cert = rotura(db, admin, asig)
    assert cert.numero == f"CP-{ANIO}-0001"
    with pytest.raises(ErrorValidacion, match="No se puede emitir el certificado"):   # regla de tarifadas, sin cambios
        tarifadas.emitir(db, item, tarifadas.datos_actuales(db, item), admin)


# ------------------------------------------------------------------ anulación y reemplazo

def test_anular_solo_administrador_con_motivo_y_estado_del_precinto(db, admin, operador):
    *_, a = unidad(db, admin)
    cert = rotura(db, admin, a)
    for actor, form, mensaje in ((operador, {"motivo": "x", "precinto_estado": "correcto"}, "Solo un administrador"),
                                 (admin, {"precinto_estado": "correcto"}, "motivo"),
                                 (admin, {"motivo": "Error"}, "Indique si el precinto")):
        with pytest.raises(ErrorValidacion, match=mensaje):
            svc.anular(db, cert, form, actor)
    assert not cert.anulado


def test_anular_con_precinto_correcto_y_reemplazo(db, admin):
    *_, e, a = unidad(db, admin)
    cert = rotura(db, admin, a, observaciones="Texto equivocado")
    db.commit()
    historial = numeros(db, e.id)
    svc.anular(db, cert, {"motivo": "Observaciones mal escritas", "precinto_estado": "correcto"}, admin)
    db.commit()
    assert cert.anulado and cert.motivo_anulacion == "Observaciones mal escritas" and cert.anulado_por_id == admin.id
    assert numeros(db, e.id) == historial                                  # el precinto no se tocó
    assert precintos.vigente(db, e.id).numero == "820001"                  # el anterior NO vuelve a quedar vigente
    with pytest.raises(ErrorValidacion, match="ya estaba anulado"):
        svc.anular(db, cert, {"motivo": "otra vez", "precinto_estado": "correcto"}, admin)
    nuevo = svc.emitir(db, {"reemplaza": str(cert.id)}, admin)
    db.commit()
    assert nuevo.numero == f"CP-{ANIO}-0002" and nuevo.reemplaza_id == cert.id and nuevo.precinto_id == cert.precinto_id
    assert nuevo.motivo == cert.motivo and nuevo.datos["observaciones"] == "ROTURA DE PRECINTO"
    assert nuevo.datos["reemplaza"] == cert.numero and cert.numero.encode() in nuevo.pdf
    assert b"reemplaza a la emitida" in nuevo.pdf
    assert svc.reemplazo_de(db, cert).id == nuevo.id
    with pytest.raises(ErrorValidacion, match="ya no se puede reemplazar"):
        svc.emitir(db, {"reemplaza": str(cert.id)}, admin)
    assert db.scalar(select(RegistroActividad).where(RegistroActividad.accion == "certificado_precinto.anular"))


def test_instalacion_anulada_solo_se_recertifica_como_reemplazo(db, admin):
    *_, a = unidad(db, admin)
    cert = instalacion(db, admin, a)
    svc.anular(db, cert, {"motivo": "Fecha mal", "precinto_estado": "correcto"}, admin)
    with pytest.raises(ErrorValidacion, match="No hay un precinto de instalación"):
        instalacion(db, admin, a)
    assert svc.emitir(db, {"reemplaza": str(cert.id)}, admin).reemplaza_id == cert.id


def test_anular_con_numero_mal_cargado_registra_el_correcto(db, admin):
    *_, e, a = unidad(db, admin)
    cert = rotura(db, admin, a, numero="820011")
    svc.anular(db, cert, {"motivo": "Se tipeó mal", "precinto_estado": "numero_mal", "precinto_correcto": "820012"},
               admin)
    db.commit()
    mal = db.get(Precinto, cert.precinto_id)
    correcto = precintos.vigente(db, e.id)
    assert mal.fecha_retiro == mal.fecha_colocacion                         # queda retirado en el historial
    assert correcto.numero == "820012" and correcto.fecha_colocacion == mal.fecha_colocacion
    assert "820011 se cargó mal" in correcto.observaciones and not precintos.es_correccion_historica(correcto)
    assert cert.precinto_correccion_id == correcto.id
    nuevo = svc.emitir(db, {"reemplaza": str(cert.id)}, admin)
    assert nuevo.precinto_id == correcto.id and nuevo.datos["precinto"] == "820012"
    assert nuevo.datos["precinto_anterior"] == "800001"


@pytest.mark.parametrize("form, mensaje", [
    ({"precinto_correcto": ""}, "Ingrese el número correcto"),
    ({"precinto_correcto": "800001"}, "ya fue registrado antes"),
])
def test_anular_con_numero_mal_valida_el_numero(db, admin, form, mensaje):
    *_, a = unidad(db, admin)
    cert = rotura(db, admin, a)
    db.commit()
    with pytest.raises(ErrorValidacion, match=mensaje):
        svc.anular(db, cert, {"motivo": "x", "precinto_estado": "numero_mal", **form}, admin)
    db.rollback()
    db.refresh(cert)
    assert not cert.anulado


def test_anular_con_numero_mal_si_el_precinto_ya_no_esta_vigente(db, admin):
    *_, e, a = unidad(db, admin)
    cert = rotura(db, admin, a)
    precintos.cambiar_precinto(db, e, "820050", HOY, "Cambio de tarifa", admin)
    with pytest.raises(ErrorValidacion, match="ya no es el vigente"):
        svc.anular(db, cert, {"motivo": "x", "precinto_estado": "numero_mal", "precinto_correcto": "820051"}, admin)
    svc.anular(db, cert, {"motivo": "x", "precinto_estado": "correcto"}, admin)
    assert cert.anulado and svc.precinto_para_reemplazo(db, cert) is None    # su precinto ya no está colocado


def test_certificado_anulado_queda_fijo_en_la_base(db, admin):
    *_, a = unidad(db, admin)
    cert = rotura(db, admin, a)
    svc.anular(db, cert, {"motivo": "x", "precinto_estado": "correcto"}, admin)
    db.commit()
    for sql in ("UPDATE certificados_precinto SET motivo_anulacion = 'otro'",
                "UPDATE certificados_precinto SET anulado_en = NULL"):
        with pytest.raises(DatabaseError, match="anulado no se modifica"):
            db.execute(text(sql))
        db.rollback()
    otro = rotura(db, admin, a, "820077")
    db.commit()
    with pytest.raises(IntegrityError):                                    # anular exige motivo (base)
        db.execute(text("UPDATE certificados_precinto SET anulado_en = '2026-01-01' WHERE id = :i"), {"i": otro.id})
    db.rollback()


# ------------------------------------------------------------------ pantallas

def entrar(client, usuario="admin"):
    assert hacer_login(client, usuario).status_code == 303
    return token_csrf(client)


def post(client, url, t, **datos):
    return client.post(url, data={"csrf_token": t, **datos}, follow_redirects=True)


def sembrar(admin, n=1):
    with dbmod.session_scope() as db:
        *_, e, a = unidad(db, admin, n)
        return {"equipo": e.id, "asig": a.id}


def test_flujo_por_pantalla(client, admin, operador):
    ids = sembrar(admin)
    t = entrar(client, "operador")
    assert 'href="/precintados"' in client.get("/").text
    assert "Todavía no se emitió" in client.get("/precintados").text
    r = client.get("/precintados/nuevo?licencia_numero=71")                # una sola unidad: se elige sola
    assert "90001" in r.text and "Rotura de precinto" in r.text and 'name="precinto"' not in r.text
    r = client.get(f"/precintados/nuevo?licencia_numero=71&unidad={ids['asig']}&motivo=rotura_precinto")
    assert 'name="precinto"' in r.text and "ROTURA DE PRECINTO" in r.text and "800001" in r.text
    r = post(client, "/precintados/nuevo", t, licencia_numero="71", unidad=str(ids["asig"]), motivo="rotura_precinto",
             precinto="800001", observaciones="ROTURA DE PRECINTO")
    assert "ya fue registrado antes" in r.text and 'name="precinto"' in r.text          # vuelve al formulario
    r = post(client, "/precintados/nuevo", t, licencia_numero="71", unidad=str(ids["asig"]), motivo="rotura_precinto",
             precinto="820001", observaciones="Precinto roto")
    assert f"Certificado CP-{ANIO}-0001 emitido" in r.text and "PRECINTO ROTO" not in r.text
    assert "Precinto roto" in r.text and "Anular el certificado" not in r.text           # el operador no anula
    with dbmod.session_scope() as db:
        cid = db.scalar(select(CertificadoPrecinto.id))
    pdf = client.get(f"/precintados/{cid}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert "no-store" in pdf.headers["cache-control"]
    assert client.get(f"/precintados/{cid}/pdf?descargar=1").headers["content-disposition"].startswith("attachment")
    assert f"CP-{ANIO}-0001" in client.get("/precintados?q=90001").text
    assert "Ningún certificado coincide" in client.get("/precintados?q=99999").text
    ficha = client.get(f"/equipos/{ids['equipo']}").text
    assert f"CP-{ANIO}-0001" in ficha and f"/precintados/nuevo?equipo_id={ids['equipo']}" in ficha
    r = client.post(f"/precintados/{cid}/anular", data={"csrf_token": t, "motivo": "x", "precinto_estado": "correcto"})
    assert r.status_code == 403
    client.post("/logout", data={"csrf_token": t})
    t = entrar(client, "admin")
    assert "Anular el certificado" in client.get(f"/precintados/{cid}").text
    r = post(client, f"/precintados/{cid}/anular", t, motivo="Dato equivocado", precinto_estado="correcto")
    assert "anulado" in r.text and "Emitir el certificado de reemplazo" in r.text
    r = client.get(f"/precintados/nuevo?reemplaza={cid}")
    assert "Reemplazo del certificado" in r.text and 'name="precinto"' not in r.text
    r = post(client, "/precintados/nuevo", t, reemplaza=str(cid), observaciones="ROTURA DE PRECINTO")
    assert f"Certificado CP-{ANIO}-0002 emitido" in r.text and "Reemplaza a" in r.text
    assert "Reemplazado por" in client.get(f"/precintados/{cid}").text


def test_nueva_instalacion_y_entrada_desde_la_ficha_por_pantalla(client, admin):
    ids = sembrar(admin)
    t = entrar(client)
    r = client.get(f"/precintados/nuevo?equipo_id={ids['equipo']}")
    assert "Precinto vigente" in r.text and "800001" in r.text
    r = client.get(f"/precintados/nuevo?licencia_numero=71&unidad={ids['asig']}&motivo=nueva_instalacion")
    assert "Colocado en la instalación" in r.text and 'name="precinto"' not in r.text and "NUEVA INSTALACIÓN" in r.text
    r = post(client, "/precintados/nuevo", t, licencia_numero="71", unidad=str(ids["asig"]), motivo="nueva_instalacion",
             observaciones="NUEVA INSTALACIÓN")
    assert f"Certificado CP-{ANIO}-0001 emitido" in r.text
    r = client.get(f"/precintados/nuevo?licencia_numero=71&unidad={ids['asig']}&motivo=nueva_instalacion")
    assert "No hay un precinto de instalación" in r.text and "Emitir certificado" not in r.text
    assert "No existe la licencia" in client.get("/precintados/nuevo?licencia_numero=7").text


def test_pantalla_avisa_tarifada_pendiente(client, admin):
    with dbmod.session_scope() as db:
        _, item, *_ = preparado(db, admin)
        asig = item.asignacion_id
    entrar(client)
    r = client.get(f"/precintados/nuevo?licencia_numero=71&unidad={asig}&motivo=rotura_precinto")
    assert "todavía no tiene certificado" in r.text and "Emitir certificado" in r.text


def test_pantallas_exigen_sesion_y_csrf(client, admin):
    ids = sembrar(admin)
    with dbmod.session_scope() as db:
        cid = rotura(db, admin, db.get(Asignacion, ids["asig"])).id
    for url in ("/precintados", "/precintados/nuevo", f"/precintados/{cid}", f"/precintados/{cid}/pdf"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/login"), url
    entrar(client)
    for url in ("/precintados/nuevo", f"/precintados/{cid}/anular"):
        assert client.post(url, data={"motivo": "x", "precinto_estado": "correcto"}).status_code == 403, url
    with dbmod.session_scope() as db:
        assert not db.get(CertificadoPrecinto, cid).anulado
    assert client.get("/precintados/99999").status_code == 404


def test_plantillas_nuevas_sin_javascript_en_linea():
    for archivo in (BASE_DIR / "app" / "templates" / "precintados").glob("*.html"):
        contenido = archivo.read_text(encoding="utf-8")
        assert not re.search(r"\son[a-z]+\s*=", contenido, re.I) and "<script" not in contenido, archivo.name


# ------------------------------------------------------------------ migración 0007

def test_migracion_0007_sobre_base_con_datos(sistema):
    import importlib.util
    from alembic import command
    from app.core.migraciones import _config, revision_actual, revision_head
    from app.models.constantes import Rol
    from app.services import usuarios
    spec = importlib.util.spec_from_file_location("m0007", BASE_DIR / "migrations" / "versions"
                                                  / "0007_certificados_precinto.py")
    m0007 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0007)
    tablas = ("entidades", "licencias", "vehiculos", "equipos", "asignaciones", "precintos", "certificados",
              "recepciones", "registro_actividad")

    def esquema():
        with dbmod.get_engine().connect() as con:
            filas = con.execute(text("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
            return {(t, n, " ".join((s or "").split())) for t, n, s in filas}

    def contar():
        with dbmod.get_engine().connect() as con:
            return {t: con.execute(text(f"SELECT count(*) FROM {t}")).scalar() for t in tablas}

    def salud():
        with dbmod.get_engine().connect() as con:
            assert con.execute(text("PRAGMA integrity_check")).scalar() == "ok"
            assert con.execute(text("PRAGMA foreign_key_check")).fetchall() == []

    assert revision_head() == "0007"
    head = esquema()
    command.downgrade(_config(), "0006")
    previo = esquema()
    assert not {n for _, n, _ in previo} & ({m0007.TABLA} | set(m0007.INDICES) | set(m0007.NOMBRES_TRIGGERS))
    with dbmod.session_scope() as db:                       # datos cargados con el esquema 0006
        admin = usuarios.crear_usuario(db, username="admin", password="Clave-Segura-1", nombre_completo="Admin",
                                       rol=Rol.ADMIN)
        for n in (1, 2):
            unidad(db, admin, n)
    datos = contar()
    command.upgrade(_config(), "head")
    assert revision_actual() == "0007" and esquema() == head and contar() == datos
    with dbmod.get_engine().connect() as con:
        assert m0007.verificar_estructura(con) == []
    salud()
    with dbmod.session_scope() as db:                       # con certificados emitidos, no se vuelve atrás
        admin = db.scalar(select(Usuario))
        rotura(db, admin, db.scalar(select(Asignacion).where(Asignacion.fecha_fin.is_(None))))
    with pytest.raises(Exception, match="hay certificados de precintado emitidos"):
        command.downgrade(_config(), "0006")
    assert revision_actual() == "0007" and esquema() == head
    salud()


def test_reintento_de_migracion_0007_se_detiene_si_quedo_la_tabla(sistema):
    from alembic import command
    from app.core.migraciones import _config, revision_actual
    command.downgrade(_config(), "0006")
    with dbmod.get_engine().begin() as con:
        con.execute(text("CREATE TABLE certificados_precinto (id INTEGER PRIMARY KEY)"))
    with pytest.raises(Exception, match="intento anterior"):
        command.upgrade(_config(), "0007")
    assert revision_actual() == "0006"
