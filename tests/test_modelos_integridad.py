from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Asignacion, Entidad, Equipo, Licencia, LicenciaTitular, Precinto,
                        PropiedadEquipo, Vehiculo)


def persona(db, nombre="Juan", apellido="Pérez"):
    e = Entidad(nombre=nombre, apellido=apellido)
    db.add(e)
    db.flush()
    return e


def lic(db, numero="100"):
    x = Licencia(numero=numero)
    db.add(x)
    db.flush()
    return x


def equipo(db, id_reloj="500"):
    x = Equipo(marca="FUL-MAR", id_reloj=id_reloj)
    db.add(x)
    db.flush()
    return x


def test_claves_foraneas_activas(db):
    db.add(LicenciaTitular(licencia_id=999, entidad_id=999))
    with pytest.raises(IntegrityError):
        db.flush()


def test_sermar_existe_y_no_es_titular_de_nada(db):
    sermar = db.scalar(select(Entidad).where(Entidad.es_propia.is_(True)))
    assert sermar is not None and sermar.tipo == "organizacion" and sermar.nombre == "SERMAR"
    assert db.scalar(select(LicenciaTitular).where(LicenciaTitular.entidad_id == sermar.id)) is None
    assert db.scalar(select(Licencia)) is None


def test_solo_una_entidad_propia(db):
    db.add(Entidad(nombre="Otra", es_propia=True))
    with pytest.raises(IntegrityError):
        db.flush()


def test_normalizacion_automatica(db):
    e = persona(db, "José", "Núñez")
    assert e.nombre_normalizado == "NUNEZ JOSE"
    v = Vehiculo(patente="ab 123 cd")
    db.add(v)
    db.flush()
    assert v.patente_normalizada == "AB123CD"


def test_numero_de_licencia_unico(db):
    lic(db, "7001")
    db.add(Licencia(numero="7001"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_titular_con_varias_licencias_y_cambio_de_titular(db):
    a, b = persona(db, "Ana", "Gómez"), persona(db, "Beto", "Ruiz")
    l1, l2 = lic(db, "1"), lic(db, "2")
    db.add_all([LicenciaTitular(licencia_id=l1.id, entidad_id=a.id), LicenciaTitular(licencia_id=l2.id, entidad_id=a.id)])
    db.flush()  # un titular, dos licencias

    # Una segunda titularidad vigente de la misma licencia está prohibida...
    db.add(LicenciaTitular(licencia_id=l1.id, entidad_id=b.id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()

    # ...pero cerrar el período y abrir otro conserva el historial.
    a, b = persona(db, "Ana", "Gómez"), persona(db, "Beto", "Ruiz")
    l1 = lic(db, "1")
    vigente = LicenciaTitular(licencia_id=l1.id, entidad_id=a.id, fecha_inicio=date(2020, 1, 1))
    db.add(vigente)
    db.flush()
    vigente.fecha_fin = date(2024, 5, 1)
    db.add(LicenciaTitular(licencia_id=l1.id, entidad_id=b.id, fecha_inicio=date(2024, 5, 1)))
    db.flush()
    assert len(db.scalars(select(LicenciaTitular).where(LicenciaTitular.licencia_id == l1.id)).all()) == 2


def test_propietario_vigente_unico_y_historial_de_propiedad(db):
    a, b = persona(db, "A", "A"), persona(db, "B", "B")
    q = equipo(db)
    p1 = PropiedadEquipo(equipo_id=q.id, entidad_id=a.id)
    db.add(p1)
    db.flush()
    db.add(PropiedadEquipo(equipo_id=q.id, entidad_id=b.id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_venta_entre_taxistas_conserva_propietarios_anteriores(db):
    a, b = persona(db, "A", "A"), persona(db, "B", "B")
    q = equipo(db)
    p1 = PropiedadEquipo(equipo_id=q.id, entidad_id=a.id, fecha_inicio=date(2022, 1, 1))
    db.add(p1)
    db.flush()
    p1.fecha_fin = date(2025, 3, 3)
    db.add(PropiedadEquipo(equipo_id=q.id, entidad_id=b.id, fecha_inicio=date(2025, 3, 3), motivo="venta"))
    db.flush()
    historia = db.scalars(select(PropiedadEquipo).where(PropiedadEquipo.equipo_id == q.id)).all()
    assert [h.entidad_id for h in historia] == [a.id, b.id]


def test_id_reloj_puede_repetirse(db):
    equipo(db, "777")
    equipo(db, "777")  # no debe fallar: se detecta y se revisa a mano
    assert len(db.scalars(select(Equipo).where(Equipo.id_reloj_normalizado == "777")).all()) == 2


def test_equipo_no_puede_estar_instalado_en_dos_licencias(db):
    l1, l2, q = lic(db, "1"), lic(db, "2"), equipo(db)
    db.add(Asignacion(licencia_id=l1.id, equipo_id=q.id))
    db.flush()
    db.add(Asignacion(licencia_id=l2.id, equipo_id=q.id))
    with pytest.raises(IntegrityError):
        db.flush()


def test_licencia_puede_tener_varias_unidades_vigentes(db):
    """Una licencia puede tener varios vehículos y taxímetros en servicio a la vez."""
    l1, q1, q2 = lic(db, "1"), equipo(db, "1"), equipo(db, "2")
    db.add_all([Asignacion(licencia_id=l1.id, equipo_id=q1.id), Asignacion(licencia_id=l1.id, equipo_id=q2.id)])
    db.flush()
    # lo que sigue prohibido: el mismo taxímetro en dos unidades
    db.add(Asignacion(licencia_id=l1.id, equipo_id=q1.id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_cambio_de_taximetro_en_una_licencia_conserva_historial(db):
    l1, q1, q2 = lic(db, "1"), equipo(db, "1"), equipo(db, "2")
    a1 = Asignacion(licencia_id=l1.id, equipo_id=q1.id, fecha_inicio=date(2023, 1, 1))
    db.add(a1)
    db.flush()
    a1.fecha_fin = date(2025, 1, 1)
    db.add(Asignacion(licencia_id=l1.id, equipo_id=q2.id, fecha_inicio=date(2025, 1, 1)))
    db.flush()
    # el equipo viejo queda libre para otra licencia
    l2 = lic(db, "2")
    db.add(Asignacion(licencia_id=l2.id, equipo_id=q1.id, fecha_inicio=date(2025, 2, 1)))
    db.flush()


def test_asignacion_requiere_vehiculo_o_equipo(db):
    db.add(Asignacion(licencia_id=lic(db).id))
    with pytest.raises(IntegrityError):
        db.flush()


def test_fechas_incoherentes_rechazadas(db):
    l1, a = lic(db), persona(db)
    db.add(LicenciaTitular(licencia_id=l1.id, entidad_id=a.id, fecha_inicio=date(2024, 1, 2), fecha_fin=date(2024, 1, 1)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_precintos_historicos_y_fecha_desconocida(db):
    q = equipo(db)
    db.add_all([
        Precinto(equipo_id=q.id, numero="A-001", origen="importado",       # fecha desconocida: NULL
                 fecha_retiro=date(2025, 1, 1), motivo="cambio de tarifa"),
        Precinto(equipo_id=q.id, numero="A-002", fecha_colocacion=date(2025, 1, 1)),
    ])
    db.flush()
    p = db.scalars(select(Precinto).where(Precinto.equipo_id == q.id).order_by(Precinto.id)).all()
    assert p[0].fecha_colocacion is None and p[0].origen == "importado"
    assert p[1].numero_normalizado == "A002"


def test_estado_invalido_rechazado(db):
    db.add(Equipo(estado="inventado"))
    with pytest.raises(IntegrityError):
        db.flush()


def test_pragmas(db):
    assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
    assert db.execute(text("PRAGMA journal_mode")).scalar() == "wal"
