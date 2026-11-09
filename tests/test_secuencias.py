import threading
from datetime import date

from app.core import db as dbmod
from app.services.secuencias import siguiente_numero_orden


def test_formato_y_reinicio_anual(db):
    assert siguiente_numero_orden(db, date(2026, 3, 1)) == "OT-2026-0001"
    assert siguiente_numero_orden(db, date(2026, 12, 31)) == "OT-2026-0002"
    assert siguiente_numero_orden(db, date(2027, 1, 1)) == "OT-2027-0001"
    assert siguiente_numero_orden(db, date(2026, 6, 1)) == "OT-2026-0003"


def test_rollback_no_consume_numero(db):
    assert siguiente_numero_orden(db, date(2026, 1, 1)) == "OT-2026-0001"
    db.rollback()
    assert siguiente_numero_orden(db, date(2026, 1, 1)) == "OT-2026-0001"


def test_concurrencia_sin_duplicados(sistema):
    fabrica = dbmod.get_sessionmaker()
    obtenidos, errores = [], []

    def trabajador():
        try:
            for _ in range(10):
                with fabrica() as s:
                    numero = siguiente_numero_orden(s, date(2026, 5, 5))
                    s.commit()
                    obtenidos.append(numero)
        except Exception as exc:  # pragma: no cover
            errores.append(exc)

    hilos = [threading.Thread(target=trabajador) for _ in range(8)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert not errores
    assert len(obtenidos) == 80 and len(set(obtenidos)) == 80
    assert sorted(obtenidos)[-1] == "OT-2026-0080"
