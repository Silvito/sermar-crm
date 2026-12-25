"""Logo y colores de SERMAR (0.11.0): pantallas, hojas para imprimir y certificado."""
import re
import zlib

import pytest

from app.core.config import APP_VERSION, BASE_DIR
from app.services import certificado_pdf as cp, entidades, ordenes, presupuestos
from tests.conftest import hacer_login
from tests.test_certificado_orden import paginas_validas, textos

IMG = BASE_DIR / "app/static/img"
CSS = (BASE_DIR / "app/static/css/app.css").read_text(encoding="utf-8")
DATOS = {"numero": "0000-01", "fecha": "25/12/2026", "titular": "Titular, Prueba", "observaciones": "Prueba"}


def logos(html: str) -> list[str]:
    return re.findall(r'<img[^>]*src="(/static/img/[^"]+)"[^>]*alt="SERMAR"', html)


def test_logo_en_pantallas_y_hojas(client, admin, db):
    html = client.get("/login").text
    assert logos(html) == ["/static/img/logo.png"] and f"app.css?v={APP_VERSION}" in html      # sin estilos viejos guardados
    for archivo in ("logo.png", "logo-completo.jpg", "icono.png"):                             # se ven sin iniciar sesión
        r = client.get(f"/static/img/{archivo}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/") and len(r.content) < 150_000
    c = entidades.crear(db, {"nombre": "Prueba", "apellido": "Ficticia"})
    o = ordenes.crear(db, {"entidad_id": c.id, "tipo": "reparacion"}, admin)
    p = presupuestos.crear(db, {"entidad_id": c.id}, admin)
    db.commit()
    hacer_login(client)
    assert logos(client.get("/").text) == ["/static/img/logo.png"]
    for url in (f"/ordenes/{o.id}/imprimir", f"/presupuestos/{p.id}/imprimir"):
        assert logos(client.get(url).text) == ["/static/img/logo-completo.jpg"], url


def _logo_del_pdf(pdf: bytes) -> float | None:
    """Alto con el que se imprime el logo (None si no está)."""
    m = re.search(rb"q [\d.]+ 0 0 ([\d.]+) [\d.]+ [\d.]+ cm /Logo Do Q", pdf)
    return float(m[1]) if m else None


def test_certificado_lleva_el_logo_entero(sistema):
    pdf = cp.generar(DATOS)
    jpeg = (IMG / "logo-completo.jpg").read_bytes()
    assert paginas_validas(pdf) and jpeg in pdf and b"/Width 862 /Height 611" in pdf and _logo_del_pdf(pdf) == cp.ALTO_LOGO
    xref = int(re.search(rb"startxref\n(\d+)", pdf)[1])                                        # posiciones correctas
    posiciones = re.findall(rb"(\d{10}) 00000 n", pdf[xref:])
    assert len(posiciones) == 8
    assert all(pdf[int(p):].startswith(b"%d 0 obj" % n) for n, p in enumerate(posiciones, 1))


def test_con_observaciones_largas_se_achica_el_logo_y_no_el_lugar(sistema, monkeypatch):
    largo = {**DATOS, "observaciones": " ".join(f"palabra{n}" for n in range(190))}
    con_logo = cp.generar(largo)
    assert _logo_del_pdf(con_logo) < cp.ALTO_LOGO
    monkeypatch.setattr(cp, "LOGO", IMG / "no-existe.jpg")
    obs = lambda pdf: [t for t in textos(pdf) if t.startswith("PALABRA")]      # noqa: E731
    assert obs(con_logo) == obs(cp.generar(largo))                             # mismo texto que sin logo


@pytest.mark.parametrize("contenido", [None, b"", b"no es una imagen", b"\xff\xd8\xff", b"\x89PNG" + zlib.compress(b"x")])
def test_sin_logo_el_certificado_sale_con_el_nombre(sistema, tmp_path, monkeypatch, contenido):
    archivo = tmp_path / "logo.jpg"
    if contenido is not None:
        archivo.write_bytes(contenido)
    monkeypatch.setattr(cp, "LOGO", archivo)
    pdf = cp.generar(DATOS)
    assert paginas_validas(pdf) and _logo_del_pdf(pdf) is None and b"/XObject" not in pdf


def _luminancia(color: str) -> float:
    color = color.lstrip("#")
    color = "".join(c * 2 for c in color) if len(color) == 3 else color
    canales = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in canales)
    return .2126 * r + .7152 * g + .0722 * b


def test_letras_legibles():
    """Contraste de al menos 4,5 a 1 (el mínimo recomendado para leer sin esfuerzo)."""
    v = dict(re.findall(r"--([\w-]+):(#[0-9a-f]{3,6})", CSS))
    pares = [("texto", "papel"), ("texto", "superficie"), ("apagado", "papel"), ("marca-osc", "marca-suave"),
             ("superficie", "tinta"), ("superficie", "marca"), ("ambar-claro", "tinta"), ("ambar-osc", "superficie"),
             ("error", "superficie"), ("ok", "superficie"), ("aviso", "papel")]
    for letra, fondo in pares:
        a, b = sorted((_luminancia(v[letra]), _luminancia(v[fondo])), reverse=True)
        assert (a + .05) / (b + .05) >= 4.5, f"{letra} sobre {fondo}"
    assert set(re.findall(r"var\(--([\w-]+)\)", CSS)) <= set(v) | {"radio"}               # sin colores que no existen
