from sqlalchemy import select

from app.core import db as dbmod
from app.models import Asignacion, Entidad, Equipo, Licencia, Precinto, PropiedadEquipo
from app.services import entidades, equipos, licencias, vehiculos
from tests.conftest import hacer_login, token_csrf
from tests.test_importacion import ENC, hacer_excel


def sembrar():
    with dbmod.session_scope() as db:
        c = entidades.crear(db, {"nombre": "Ramiro", "apellido": "Ficticio", "telefono": "297-1"})
        lic = licencias.crear(db, {"numero": "3000", "titular_id": c.id})
        v = vehiculos.crear(db, {"patente": "ZZ401ZZ", "marca": "Renault"})
        e = equipos.crear(db, {"id_reloj": "90001", "marca": "FUL-MAR"})
        e2 = equipos.crear(db, {"id_reloj": "90001"})
        db.add_all([Asignacion(licencia_id=lic.id, vehiculo_id=v.id, equipo_id=e.id, origen="importado"),
                    Precinto(equipo_id=e.id, numero="800001", origen="importado"),
                    PropiedadEquipo(equipo_id=e.id, entidad_id=c.id)])
        db.flush()
        return {"c": c.id, "lic": lic.id, "v": v.id, "e": e.id, "e2": e2.id}


def entrar(client, admin):
    assert hacer_login(client).status_code == 303


def test_todas_las_pantallas_responden(client, admin):
    ids = sembrar()
    entrar(client, admin)
    urls = ["/", "/clientes", f"/clientes/{ids['c']}", f"/clientes/{ids['c']}/editar", "/clientes/nuevo",
            "/licencias", f"/licencias/{ids['lic']}", "/licencias/nueva", "/vehiculos", f"/vehiculos/{ids['v']}",
            f"/vehiculos/{ids['v']}/editar", "/vehiculos/nuevo", "/equipos", f"/equipos/{ids['e']}",
            f"/equipos/{ids['e']}/editar", "/equipos/nuevo", "/equipos?revision=1", "/revision",
            "/revision?estado=", "/buscar?q=ficticio", "/buscar/rapida?q=90001", "/importar"]
    for url in urls:
        r = client.get(url)
        assert r.status_code == 200, url
    assert client.get("/clientes/99999").status_code == 404


def test_pantalla_de_equipo_muestra_chapas_y_alerta(client, admin):
    ids = sembrar()
    entrar(client, admin)
    html = client.get(f"/equipos/{ids['e']}").text
    assert 'class="chapa reloj"' in html and "800001" in html and "marcado para revisar" in html
    assert "Ficticio" in html and "importado" in html and "fecha desconocida" in html


def test_listado_htmx_devuelve_solo_la_tabla(client, admin):
    sembrar()
    entrar(client, admin)
    completa = client.get("/licencias?q=3000").text
    parcial = client.get("/licencias?q=3000", headers={"HX-Request": "true"}).text
    assert "<html" in completa and "<html" not in parcial and "3000" in parcial
    assert "ZZ401ZZ" in parcial and "90001" in parcial


def test_busqueda_rapida_y_completa(client, admin):
    sembrar()
    entrar(client, admin)
    assert "800001" not in client.get("/buscar/rapida?q=a").text            # muy corta
    r = client.get("/buscar/rapida?q=800001").text
    assert "90001" in r and "precinto 800001" in r
    assert "Ficticio" in client.get("/buscar?q=ficticio").text
    assert "No se encontró nada" in client.get("/buscar?q=nadaquever").text


def test_crear_cliente_licencia_vehiculo_equipo_por_formulario(client, admin, db):
    entrar(client, admin)
    t = token_csrf(client)
    r = client.post("/clientes/nuevo", data={"csrf_token": t, "nombre": "Ana", "apellido": "<b>Gómez</b>"}, follow_redirects=False)
    assert r.status_code == 303
    cid = int(r.headers["location"].rsplit("/", 1)[1])
    assert "&lt;b&gt;Gómez&lt;/b&gt;" in client.get(f"/clientes/{cid}").text       # se escapa HTML (anti-XSS)
    r = client.post("/licencias/nueva", data={"csrf_token": t, "numero": "123", "titular_id": cid}, follow_redirects=False)
    assert r.status_code == 303 and "/licencias/" in r.headers["location"]
    r = client.post("/vehiculos/nuevo", data={"csrf_token": t, "patente": "ab123cd", "marca": "Ford"}, follow_redirects=False)
    assert r.status_code == 303
    r = client.post("/equipos/nuevo", data={"csrf_token": t, "id_reloj": "55", "marca": "digitac"}, follow_redirects=False)
    assert r.status_code == 303
    assert db.scalar(select(Licencia).where(Licencia.numero == "123")) is not None


def test_errores_de_validacion_se_muestran_sin_perder_datos(client, admin):
    sembrar()
    entrar(client, admin)
    t = token_csrf(client)
    r = client.post("/licencias/nueva", data={"csrf_token": t, "numero": "3000"})
    assert r.status_code == 422 and "Ya existe la licencia 3000" in r.text and 'value="3000"' in r.text
    r = client.post("/vehiculos/nuevo", data={"csrf_token": t, "patente": "zz-401-zz"})
    assert r.status_code == 422 and "Ya existe un vehículo" in r.text
    r = client.post("/clientes/nuevo", data={"csrf_token": t, "nombre": ""})
    assert r.status_code == 422 and "obligatorio" in r.text


def test_formularios_exigen_csrf(client, admin):
    entrar(client, admin)
    for url, datos in (("/clientes/nuevo", {"nombre": "X"}), ("/licencias/nueva", {"numero": "9"}),
                       ("/vehiculos/nuevo", {"patente": "AA111AA"}), ("/equipos/nuevo", {"id_reloj": "1"})):
        assert client.post(url, data=datos).status_code == 403
        assert client.post(url, data={**datos, "csrf_token": "falso"}).status_code == 403


def test_cambiar_titular_desde_la_pantalla(client, admin, db):
    ids = sembrar()
    with dbmod.session_scope() as s:
        otro = entidades.crear(s, {"nombre": "Beto", "apellido": "Ruiz"}).id
    entrar(client, admin)
    t = token_csrf(client)
    r = client.post(f"/licencias/{ids['lic']}/cambiar-titular", data={"csrf_token": t, "titular_id": otro, "fecha": "2099-01-10",
                                                                    "motivo": "transferencia"}, follow_redirects=True)
    assert "Titular actualizado" in r.text and "transferencia" in r.text and "Ficticio" in r.text   # el anterior sigue en el historial


def test_resolver_aviso_desde_la_pantalla(client, admin):
    sembrar()
    entrar(client, admin)
    t = token_csrf(client)
    assert "ID_RELOJ repetido" in client.get("/revision").text
    with dbmod.get_sessionmaker()() as s:
        from app.models import AlertaRevision
        aid = s.scalar(select(AlertaRevision.id))
    r = client.post(f"/revision/{aid}", data={"csrf_token": t, "estado": "resuelta", "nota": "son distintos"}, follow_redirects=True)
    assert r.status_code == 200
    assert "son distintos" in client.get("/revision?estado=resuelta").text


def test_operador_trabaja_pero_no_importa_ni_hace_backups(client, operador):
    sembrar()
    assert hacer_login(client, "operador").status_code == 303
    assert client.get("/clientes").status_code == 200
    assert client.get("/importar").status_code == 403
    assert client.get("/api/backups").status_code == 403
    assert "Importar Excel" not in client.get("/").text and "Copias de seguridad" not in client.get("/").text


def test_modulos_exigen_sesion(client):
    for url in ("/clientes", "/licencias", "/vehiculos", "/equipos", "/revision", "/buscar?q=ab", "/importar"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 303 and "/login" in r.headers["location"], url


def test_flujo_completo_de_importacion_por_la_web(client, admin, db):
    entrar(client, admin)
    t = token_csrf(client)
    contenido = hacer_excel()
    r = client.post("/importar/subir", data={"csrf_token": t}, files={"archivo": ("Clientes.xlsx", contenido)}, follow_redirects=False)
    assert r.status_code == 303
    base = r.headers["location"]
    pantalla = client.get(base).text
    assert "Hoja y columnas" in pantalla and "verdaderos" in pantalla and "LICENCIA" in pantalla
    form = {"csrf_token": t, "hoja": "verdaderos", **{f"col_{c}": str(i) for i, c in enumerate(
        ["licencia", "id_reloj", "marca_reloj", "titular", "precinto", "auto_marca", "patente"])}}
    r = client.post(f"{base}/analizar", data=form, follow_redirects=True)
    assert "Revisión antes de importar" in r.text and "Retenidas" in r.text and "ya está repetida" not in r.text
    assert "está repetida en el archivo" in client.get(f"{base}/revision?estado=retenida").text
    # sin la casilla de confirmación no se importa
    client.post(f"{base}/confirmar", data={"csrf_token": t})
    assert db.scalar(select(Licencia.id)) is None
    r = client.post(f"{base}/confirmar", data={"csrf_token": t, "entiendo": "1"}, follow_redirects=True)
    assert "Importación terminada" in r.text and "sermar_preimportacion_" in r.text
    db.expire_all()
    assert len(db.scalars(select(Licencia)).all()) == 6
    csv = client.get(f"{base}/informe.csv")
    assert csv.status_code == 200 and "attachment" in csv.headers["content-disposition"] and "retenida" in csv.text
    assert "Para revisar" in client.get("/").text and "Avisos abiertos" in client.get("/").text


def test_importar_rechaza_archivo_invalido(client, admin):
    entrar(client, admin)
    t = token_csrf(client)
    r = client.post("/importar/subir", data={"csrf_token": t}, files={"archivo": ("virus.exe", b"MZ")}, follow_redirects=True)
    assert "Solo se aceptan" in r.text
