"""Certificado rápido desde la orden de trabajo (0.8.0). Datos ficticios."""
import re
import threading
import unicodedata

import pytest
from sqlalchemy import func, select

from app.core import db as dbmod
from app.models import Adjunto, Entidad, Equipo, OrdenTrabajo, Precinto, Vehiculo
from app.services import (asignaciones, certificado_orden as svc, certificado_pdf, entidades, equipos, licencias,
                          ordenes, vehiculos)
from tests.conftest import TALLER_PRUEBA, escribir_taller, hacer_login, token_csrf


def orden_completa(db, admin):
    t = entidades.crear(db, {"nombre": "Prueba", "apellido": "Titular"})
    lic = licencias.crear(db, {"numero": "71", "titular_id": t.id, "fecha_alta": "2020-01-01"})
    v = vehiculos.crear(db, {"patente": "ZZ111ZZ", "marca": "Fiat"})
    e = equipos.crear(db, {"id_reloj": "90001", "marca": "FUL-MAR"})
    asignaciones.cambiar(db, lic, vehiculo_id=v.id, equipo_id=e.id, fecha=None, actor=admin, precinto_numero="800001")
    return ordenes.crear(db, {"licencia_id": lic.id, "tipo": "reparacion"}, admin)


def orden_minima(db, admin):
    c = entidades.crear(db, {"nombre": "Solo", "apellido": "Cliente"})
    return ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)


def textos(pdf: bytes) -> list[str]:
    """Los textos impresos, en orden."""
    crudos = re.findall(rb"Td \((.*?)\) Tj ET", pdf, re.S)
    return [re.sub(rb"\\(.)", rb"\1", c).decode("cp1252") for c in crudos]


def paginas_validas(pdf: bytes) -> bool:
    return pdf.startswith(b"%PDF-1.4") and pdf.rstrip().endswith(b"%%EOF") and b"/Count 1" in pdf


# ------------------------------------------------------------------ servicio

def test_datos_iniciales_salen_de_las_fichas(db, admin):
    o = orden_completa(db, admin)
    d = svc.datos_iniciales(db, o)
    assert (d["licencia"], d["dominio"], d["vehiculo_marca"]) == ("71", "ZZ111ZZ", "Fiat")
    assert (d["reloj_numero"], d["reloj_marca"], d["precinto"]) == ("90001", "FUL-MAR", "800001")
    assert "Titular" in d["titular"] and d["observaciones"] == "Reparación"
    ordenes.registrar_cambio_precinto(db, o, "800002", admin)
    assert svc.datos_iniciales(db, o)["precinto"] == "800002"               # siempre el último


def test_orden_minima_da_un_certificado_con_rayas(db, admin):
    o = orden_minima(db, admin)
    d = svc.datos_iniciales(db, o)
    assert "Cliente" in d["titular"] and d["precinto"] == d["licencia"] == d["reloj_numero"] == ""
    pdf = svc.generar(db, o, d, admin)
    assert paginas_validas(pdf) and f"CERTIFICADO {o.numero}" in textos(pdf) and textos(pdf).count("—") == 6


def test_sin_ningun_dato_tambien_se_genera(db, admin, sistema):
    sistema.taller_file.unlink()
    pdf = svc.generar(db, orden_minima(db, admin), {}, admin)
    assert paginas_validas(pdf) and "FECHA: —" in textos(pdf)
    assert certificado_pdf.DECLARACION in " ".join(textos(pdf))


def test_lo_editado_se_imprime_y_no_modifica_las_fichas(db, admin):
    o = orden_completa(db, admin)
    form = {**svc.datos_iniciales(db, o), "titular": "Otra Persona", "dominio": "ZZ999ZZ", "precinto": "899999",
            "reloj_marca": "Otra marca", "fecha": "2026-01-31", "observaciones": "Línea (uno)\nLínea dos ñ"}
    t = textos(svc.generar(db, o, form, admin))
    for esperado in ("OTRA PERSONA", "ZZ999ZZ", "899999", "OTRA MARCA", "FECHA: 31/01/2026", "LÍNEA (UNO)", "LÍNEA DOS Ñ"):
        assert esperado in t, esperado
    db.expire_all()
    assert o.vehiculo.patente == "ZZ111ZZ" and o.equipo.marca == "FUL-MAR" and "Titular" in o.entidad.nombre_completo
    assert [p.numero for p in db.scalars(select(Precinto))] == ["800001"]
    assert {m: db.scalar(select(func.count()).select_from(m)) for m in (Vehiculo, Equipo)} == {Vehiculo: 1, Equipo: 1}


@pytest.mark.parametrize("cambios,impreso", [
    ({"titular": "Ana \U0001F600 Prueba"}, "ANA ? PRUEBA"),
    ({"fecha": "mañana"}, "FECHA: MAÑANA"),
    ({"dominio": "  zz   111  "}, "ZZ 111"),
])
def test_datos_raros_no_impiden_generar(db, admin, cambios, impreso):
    o = orden_completa(db, admin)
    assert impreso in textos(svc.generar(db, o, {**svc.datos_iniciales(db, o), **cambios}, admin))


@pytest.mark.parametrize("campo", ["titular", "dominio", "observaciones"])
@pytest.mark.parametrize("valor", ["palabra " * 2000, "X" * 9000, "a\n" * 900])
def test_textos_larguisimos_se_achican_y_se_cortan_dentro_de_la_pagina(db, admin, campo, valor):
    pdf = svc.generar(db, orden_minima(db, admin), {campo: valor}, admin)
    assert paginas_validas(pdf) and any(t.endswith("…") for t in textos(pdf))
    alturas = [float(y) for y in re.findall(rb"Tf [\d.-]+ ([\d.-]+) Td", pdf)]
    assert min(alturas) >= certificado_pdf.PIE
    assert certificado_pdf.LEYENDA_SELLO in textos(pdf)


def test_observaciones_que_entran_no_se_cortan(db, admin):
    palabras = [f"palabra{i}" for i in range(130)]
    t = textos(svc.generar(db, orden_minima(db, admin), {"observaciones": " ".join(palabras)}, admin))
    assert " ".join(palabras).upper() in " ".join(t) and not any("…" in x for x in t)


def test_la_copia_se_guarda_en_la_orden_una_sola_vez_si_es_identica(db, admin, sistema):
    o = orden_completa(db, admin)
    form = svc.datos_iniciales(db, o)
    svc.generar(db, o, form, admin)
    assert db.scalar(select(func.count()).select_from(Adjunto)) == 0                    # sin tildar, no queda copia
    pdf = svc.generar(db, o, form, admin, guardar_copia=True)
    svc.generar(db, o, form, admin, guardar_copia=True)
    (a,) = db.scalars(select(Adjunto)).all()
    assert (a.entidad_tipo, a.entidad_id, a.categoria) == ("orden", o.id, "certificado")
    assert a.nombre_original == f"certificado_{o.numero}.pdf" and (sistema.uploads / a.ruta_relativa).read_bytes() == pdf
    svc.generar(db, o, {**form, "precinto": "800009"}, admin, guardar_copia=True)       # otro contenido: otra copia
    assert db.scalar(select(func.count()).select_from(Adjunto)) == 2


def _dentro_de_la_pagina(pdf: bytes) -> bool:
    limite = certificado_pdf.ANCHO - certificado_pdf.MARGEN + 0.5
    for fuente, tam, x, texto in re.findall(rb"/F(\d) ([\d.]+) Tf ([\d.-]+) [\d.-]+ Td \((.*?)\) Tj ET", pdf, re.S):
        plano = re.sub(rb"\\(.)", rb"\1", texto).decode("cp1252")
        x = float(x)
        if x < certificado_pdf.MARGEN - 0.5 or x + certificado_pdf.ancho_texto(plano, float(tam), fuente == b"2") > limite:
            return False
    return True


def test_encabezado_y_fecha_largos_no_se_salen(db, admin, sistema):
    o = orden_minima(db, admin)
    assert _dentro_de_la_pagina(svc.generar(db, o, {}, admin))
    escribir_taller(sistema, {k: f"{v} " + "Texto largo " * 5 for k, v in TALLER_PRUEBA.items()})
    pdf = svc.generar(db, o, {"fecha": "1" * 40}, admin)
    assert _dentro_de_la_pagina(pdf) and f"FECHA: {'1' * 40}" in textos(pdf)
    escribir_taller(sistema, {k: "Texto largo " * 60 for k in TALLER_PRUEBA})
    pdf = svc.generar(db, o, {"fecha": "1" * 400}, admin)
    assert _dentro_de_la_pagina(pdf) and any(t.startswith("FECHA: 1") and t.endswith("…") for t in textos(pdf))


def test_tildes_descompuestas_y_letras_griegas_no_impiden_generar(db, admin, sistema):
    escribir_taller(sistema, {**TALLER_PRUEBA, "nombre": unicodedata.normalize("NFD", "Taller Ñandú")})
    pdf = svc.generar(db, orden_minima(db, admin), {"titular": chr(0x390) + chr(0x3B0) + " X"}, admin)
    assert "TALLER ÑANDÚ" in textos(pdf) and any(t.startswith("?") and t.endswith(" X") for t in textos(pdf))


def test_aviso_cuando_el_titular_no_es_el_cliente(db, admin):
    assert "no tiene licencia" in svc.aviso_titular(db, orden_minima(db, admin))
    o = orden_completa(db, admin)
    assert svc.aviso_titular(db, o) is None
    o.entidad_id = entidades.crear(db, {"nombre": "Otro", "apellido": "Cliente"}).id
    db.flush()
    db.refresh(o)
    aviso = svc.aviso_titular(db, o)
    assert "Titular" in aviso and "Otro" in aviso


def test_dos_pedidos_a_la_vez_guardan_una_sola_copia(admin, sistema):
    with dbmod.session_scope() as db:
        o = orden_minima(db, admin)
        oid, antes = o.id, o.actualizado_en
    barrera, errores = threading.Barrier(4), []

    def pedir():
        try:
            with dbmod.session_scope() as db:
                o = db.get(OrdenTrabajo, oid)
                barrera.wait()
                svc.generar(db, o, {"titular": "Igual"}, admin, guardar_copia=True)
        except Exception as exc:
            errores.append(exc)

    hilos = [threading.Thread(target=pedir) for _ in range(4)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    with dbmod.session_scope() as db:
        assert errores == [] and db.scalar(select(func.count()).select_from(Adjunto)) == 1
        assert db.get(OrdenTrabajo, oid).actualizado_en == antes                 # generar no modifica la orden
    assert len([a for a in sistema.uploads.rglob("*") if a.is_file()]) == 1


def test_si_no_se_confirma_no_queda_el_archivo(admin, sistema, monkeypatch):
    from app.api.comun import intentar
    with dbmod.session_scope() as db:
        oid = orden_minima(db, admin).id
    db = dbmod.get_sessionmaker()()
    archivos = lambda: [a for a in sistema.uploads.rglob("*") if a.is_file()]     # noqa: E731

    def falla_al_confirmar():
        raise RuntimeError("disco lleno")
    monkeypatch.setattr(db, "commit", falla_al_confirmar)
    with pytest.raises(RuntimeError):
        intentar(db, lambda: svc.generar(db, db.get(OrdenTrabajo, oid), {}, admin, guardar_copia=True))
    assert archivos() == [] and db.scalar(select(func.count()).select_from(Adjunto)) == 0
    monkeypatch.undo()
    assert intentar(db, lambda: svc.generar(db, db.get(OrdenTrabajo, oid), {}, admin, guardar_copia=True))[1] is None
    db.rollback()                                                                # ya confirmado: el archivo queda
    assert len(archivos()) == 1
    db.close()


# ------------------------------------------------------------------ pantalla

def test_certificado_por_pantalla(client, admin, operador):
    with dbmod.session_scope() as db:
        o = orden_completa(db, admin)
        oid, numero = o.id, o.numero
    hacer_login(client, "operador")
    t = token_csrf(client)
    url = f"/ordenes/{oid}/certificado"
    assert f'href="{url}"' in client.get(f"/ordenes/{oid}").text
    pagina = client.get(url)
    assert pagina.status_code == 200 and "required" not in pagina.text
    for valor in ("71", "ZZ111ZZ", "90001", "800001"):
        assert f'value="{valor}"' in pagina.text, valor
    r = client.post(url, data={"csrf_token": t, "titular": "Editado a Mano", "accion": "ver"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == f'inline; filename="certificado_{numero}.pdf"'
    assert "EDITADO A MANO" in textos(r.content) and "certificado_" not in client.get(f"/ordenes/{oid}").text
    r = client.post(url, data={"csrf_token": t, "titular": "Editado a Mano", "accion": "descargar", "guardar_copia": "1"})
    assert r.headers["content-disposition"].startswith("attachment;")
    assert f"certificado_{numero}.pdf" in client.get(f"/ordenes/{oid}").text              # la copia se puede reimprimir
    with dbmod.session_scope() as db:
        aid = db.scalar(select(Adjunto.id))
        assert "Titular" in db.scalar(select(Entidad).where(Entidad.es_propia.is_(False))).nombre_completo
    assert client.get(f"/adjuntos/{aid}/archivo").content == r.content


def test_certificado_de_una_orden_cerrada(client, admin):
    with dbmod.session_scope() as db:
        o = orden_minima(db, admin)
        ordenes.cambiar_estado(db, o, "entregado", admin)
        oid = o.id
    hacer_login(client)
    r = client.post(f"/ordenes/{oid}/certificado", data={"csrf_token": token_csrf(client), "guardar_copia": "1"})
    assert paginas_validas(r.content)
    with dbmod.session_scope() as db:
        assert db.get(OrdenTrabajo, oid).estado == "entregado"


def test_pantalla_avisa_los_datos_del_taller_que_faltan(client, admin, sistema):
    with dbmod.session_scope() as db:
        oid = orden_minima(db, admin).id
    hacer_login(client)
    url = f"/ordenes/{oid}/certificado"
    assert "Faltan datos del taller" not in client.get(url).text
    sistema.taller_file.unlink()
    pagina = client.get(url).text
    assert "Faltan datos del taller" in pagina and "CUIT del taller" in pagina
    assert paginas_validas(client.post(url, data={"csrf_token": token_csrf(client)}).content)


def test_certificado_exige_sesion_y_csrf(client, admin):
    with dbmod.session_scope() as db:
        oid = orden_minima(db, admin).id
    url = f"/ordenes/{oid}/certificado"
    for r in (client.get(url, follow_redirects=False), client.post(url, data={}, follow_redirects=False)):
        assert r.status_code in (303, 403) and not r.content.startswith(b"%PDF")
    hacer_login(client)
    assert client.post(url, data={"titular": "x"}).status_code == 403
    assert client.get("/ordenes/99999/certificado").status_code == 404


def test_plantilla_sin_javascript_en_linea(client, admin):
    with dbmod.session_scope() as db:
        oid = orden_minima(db, admin).id
    hacer_login(client)
    principal = client.get(f"/ordenes/{oid}/certificado").text.split("<main", 1)[1].split("</main>")[0]
    assert "<script" not in principal and not re.search(r"\son\w+=", principal)
