from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errores import ErrorValidacion
from app.models import (Asignacion, AlertaRevision, Entidad, Equipo, Licencia, LicenciaTitular, Precinto,
                        PropiedadEquipo, Vehiculo)
from app.services import alertas, busqueda, dashboard, entidades, equipos, licencias, vehiculos


def cliente(db, nombre="Juan", apellido="Pérez", **extra):
    return entidades.crear(db, {"nombre": nombre, "apellido": apellido, **extra})


# ---------------- clientes
def test_crear_y_buscar_cliente_sin_tildes(db):
    cliente(db, "José", "Núñez")
    assert entidades.listar(db, "nunez jose").total == 1
    assert entidades.listar(db, "NUÑEZ").total == 1
    assert entidades.listar(db, "zzz").total == 0


def test_cliente_validaciones(db):
    with pytest.raises(ErrorValidacion):
        entidades.crear(db, {"nombre": "  "})
    with pytest.raises(ErrorValidacion):
        entidades.crear(db, {"nombre": "A", "email": "no-es-email"})


def test_editar_cliente_registra_cambios_y_telefono_nuevo(db, admin):
    c = cliente(db, telefono="111")
    entidades.actualizar(db, c, {"nombre": "Juan", "apellido": "Pérez", "telefono": "222"}, admin)
    db.flush()
    from app.models import RegistroActividad
    log = db.scalars(select(RegistroActividad).where(RegistroActividad.accion == "entidad.editar")).one()
    assert log.detalle["telefono"] == ["111", "222"]          # el valor anterior queda en el registro


def test_sermar_no_cambia_a_persona(db):
    sermar = db.scalar(select(Entidad).where(Entidad.es_propia.is_(True)))
    entidades.actualizar(db, sermar, {"nombre": "SERMAR", "tipo": "persona"})
    assert sermar.tipo == "organizacion" and sermar.es_propia


# ---------------- licencias
def test_licencia_con_titular_inicial_y_unicidad(db):
    c = cliente(db)
    lic = licencias.crear(db, {"numero": " 3100 ", "titular_id": c.id})
    assert lic.numero == "3100" and licencias.titular_vigente(db, lic.id).entidad_id == c.id
    with pytest.raises(ErrorValidacion, match="Ya existe"):
        licencias.crear(db, {"numero": "3100"})


def test_sermar_no_puede_ser_titular(db):
    sermar = db.scalar(select(Entidad).where(Entidad.es_propia.is_(True)))
    with pytest.raises(ErrorValidacion, match="SERMAR"):
        licencias.crear(db, {"numero": "1", "titular_id": sermar.id})
    lic = licencias.crear(db, {"numero": "2"})
    with pytest.raises(ErrorValidacion, match="SERMAR"):
        licencias.cambiar_titular(db, lic, sermar.id, None, None)


def test_cambiar_titular_conserva_historial(db):
    a, b = cliente(db, "Ana", "A"), cliente(db, "Beto", "B")
    lic = licencias.crear(db, {"numero": "10", "titular_id": a.id, "fecha_alta": "2020-01-01"})
    licencias.cambiar_titular(db, lic, b.id, "2024-06-01", "transferencia")
    hist = licencias.historial_titulares(db, lic.id)
    assert [h.entidad_id for h in hist] == [b.id, a.id]
    assert hist[1].fecha_fin == date(2024, 6, 1) and hist[0].fecha_fin is None
    with pytest.raises(ErrorValidacion, match="ya es el titular"):
        licencias.cambiar_titular(db, lic, b.id, None, None)
    with pytest.raises(ErrorValidacion, match="anterior"):
        licencias.cambiar_titular(db, lic, a.id, "2023-01-01", None)


def test_titular_con_varias_licencias(db):
    c = cliente(db)
    for n in ("1", "2", "3"):
        licencias.crear(db, {"numero": n, "titular_id": c.id})
    assert len(entidades.licencias_de(db, c.id)) == 3


# ---------------- vehículos
def test_vehiculo_patente_unica_normalizada(db):
    v = vehiculos.crear(db, {"patente": "ab 123 cd", "marca": "Toyota"})
    assert v.patente == "AB 123 CD" and v.patente_normalizada == "AB123CD"
    with pytest.raises(ErrorValidacion, match="Ya existe"):
        vehiculos.crear(db, {"patente": "AB123CD"})
    with pytest.raises(ErrorValidacion):
        vehiculos.crear(db, {"patente": "", "marca": ""})
    with pytest.raises(ErrorValidacion, match="año"):
        vehiculos.crear(db, {"patente": "ZZ999ZZ", "anio": "abc"})
    assert vehiculos.listar(db, "ab-123").total == 1


# ---------------- equipos
def test_id_reloj_repetido_genera_alerta_sin_bloquear(db):
    e1 = equipos.crear(db, {"id_reloj": "4444", "marca": "FUL-MAR"})
    assert not e1.requiere_revision
    e2 = equipos.crear(db, {"id_reloj": "4444"})
    db.flush()
    assert e1.requiere_revision and e2.requiere_revision
    abiertas = db.scalars(select(AlertaRevision).where(AlertaRevision.tipo == "id_reloj_repetido")).all()
    assert len(abiertas) == 2
    equipos.crear(db, {"id_reloj": "4444"})
    db.flush()
    assert len(db.scalars(select(AlertaRevision).where(AlertaRevision.tipo == "id_reloj_repetido")).all()) == 3  # sin duplicar alertas


def test_resolver_alerta_limpia_marca_de_revision(db, admin):
    e1, e2 = equipos.crear(db, {"id_reloj": "9"}), equipos.crear(db, {"id_reloj": "9"})
    for a in db.scalars(select(AlertaRevision)).all():
        alertas.resolver(db, a.id, estado="resuelta", nota="son relojes distintos", actor=admin)
    assert not e1.requiere_revision and not e2.requiere_revision
    assert alertas.contar_abiertas(db) == 0


def test_reconocer_marca():
    assert equipos.reconocer_marca("fulmar") == ("FUL-MAR", True)
    assert equipos.reconocer_marca("ful mar") == ("FUL-MAR", True)
    assert equipos.reconocer_marca("digitac") == ("DIGITAC", True)
    assert equipos.reconocer_marca("f") == ("F", False)          # ambigua: no se adivina
    assert equipos.reconocer_marca("DIGITAX") == ("DIGITAX", False)
    assert equipos.reconocer_marca(None) == (None, True)


def test_precinto_un_solo_vigente_por_equipo(db):
    e = equipos.crear(db, {"id_reloj": "1"})
    p1 = Precinto(equipo_id=e.id, numero="100")
    db.add(p1)
    db.flush()
    db.add(Precinto(equipo_id=e.id, numero="101"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_cambio_de_tarifa_retira_precinto_y_registra_el_nuevo(db):
    e = equipos.crear(db, {"id_reloj": "2"})
    p1 = Precinto(equipo_id=e.id, numero="200", fecha_colocacion=date(2025, 1, 1))
    db.add(p1)
    db.flush()
    p1.fecha_retiro, p1.motivo = date(2026, 2, 1), "cambio de tarifa"
    db.add(Precinto(equipo_id=e.id, numero="201", fecha_colocacion=date(2026, 2, 1)))
    db.flush()
    h = equipos.historial_precintos(db, e.id)
    assert [p.numero for p in h] == ["201", "200"]


# ---------------- búsqueda global y listados
def armar_caso(db):
    c = cliente(db, "Ramiro", "Ficticio")
    lic = licencias.crear(db, {"numero": "3000", "titular_id": c.id})
    v = vehiculos.crear(db, {"patente": "ZZ401ZZ", "marca": "Renault Logan"})
    e = equipos.crear(db, {"id_reloj": "90001", "marca": "FUL-MAR"})
    db.add_all([Asignacion(licencia_id=lic.id, vehiculo_id=v.id, equipo_id=e.id),
                Precinto(equipo_id=e.id, numero="800001"),
                PropiedadEquipo(equipo_id=e.id, entidad_id=c.id)])
    db.flush()
    return c, lic, v, e


def test_busqueda_global_por_los_cinco_criterios(db):
    c, lic, v, e = armar_caso(db)
    assert busqueda.buscar(db, "ficticio ramiro")["entidades"] == [c]
    assert busqueda.buscar(db, "3000")["licencias"] == [lic]
    assert busqueda.buscar(db, "zz 401 zz")["vehiculos"] == [v]
    assert [x for x, _ in busqueda.buscar(db, "90001")["equipos"]] == [e]
    por_precinto = busqueda.buscar(db, "800001")["equipos"]
    assert por_precinto[0][0] == e and "800001" in por_precinto[0][1]
    assert busqueda.buscar(db, "x")["total"] == 0                    # consulta demasiado corta
    assert busqueda.buscar(db, "%%")["total"] == 0                   # comodines no explotan


def test_listado_de_licencias_con_vehiculo_y_equipo(db):
    c, lic, v, e = armar_caso(db)
    pagina = licencias.listar(db, "zz401")
    (l, tit, veh, eq, n), = pagina.items
    assert (l, tit, veh, eq, n) == (lic, c, v, e, 1)
    assert licencias.listar(db, "90001").total == 1 and licencias.listar(db, "ficticio").total == 1


def test_listado_de_equipos_por_propietario_y_precinto(db):
    c, lic, v, e = armar_caso(db)
    for q in ("ficticio", "800001", "90001", "ful"):
        (fila,) = equipos.listar(db, q).items
        assert fila[0] == e and fila[1] == c and fila[2] == lic and fila[3].numero == "800001"


def test_paginacion(db):
    for i in range(30):
        cliente(db, f"N{i:02d}", "Z")
    p = entidades.listar(db, "z", pagina=2)
    assert p.total == 30 and p.paginas == 2 and len(p.items) == 5


def test_indicadores(db):
    armar_caso(db)
    ind = dashboard.indicadores(db)
    assert ind["clientes"] == 1 and ind["licencias"] == 1 and ind["equipos"] == 1 and ind["licencias_sin_titular"] == 0
    assert ind["equipos_sin_propietario"] == 0
