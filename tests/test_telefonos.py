"""Teléfonos para WhatsApp. Todos los números son ficticios (499 después del código de área)."""
import re

import pytest

from app.core.errores import ErrorValidacion
from app.services import entidades, telefonos


@pytest.mark.parametrize("entrada,esperado", [
    ("297 499-0001", "2974990001"), ("0297-15-499-0001", "2974990001"), ("+54 9 297 4990001", "2974990001"),
    ("5492974990001", "2974990001"), ("11 4999-0001", "1149990001"), ("0011 15 4999 0001", "1149990001"),
    ("9990001", None), ("", None), (None, None), ("abc", None), ("0800 999 0001", None),
])
def test_normalizar_telefono(entrada, esperado):
    assert telefonos.normalizar_telefono(entrada) == esperado


def test_telefono_de_prefiere_el_whatsapp_y_si_no_usa_el_telefono(db):
    t = entidades.crear(db, {"nombre": "Prueba", "apellido": "Uno", "telefono": "297 499-0002"})
    assert telefonos.telefono_de(t) == "2974990002"
    t.whatsapp = "297 499-0001"
    assert telefonos.telefono_de(t) == "2974990001"


def test_guardar_telefono_valida_y_carga_la_ficha(db, admin):
    t = entidades.crear(db, {"nombre": "Prueba", "apellido": "Dos"})
    with pytest.raises(ErrorValidacion) as error:
        telefonos.guardar_telefono(db, t, "123", admin)
    ejemplo = re.search(r"por ejemplo ([\d ]+) \(", error.value.mensaje).group(1)
    assert telefonos.normalizar_telefono(ejemplo) == "2974990001"
    assert telefonos.guardar_telefono(db, t, "0297 15 499 0001", admin) == "2974990001" == t.whatsapp


def test_telefonos_de_ejemplo_son_ficticios_y_validos():
    ejemplos = re.findall(r"«([^»]+)»", telefonos.normalizar_telefono.__doc__)
    assert len(ejemplos) == 4 and {telefonos.normalizar_telefono(e) for e in ejemplos} == {"2974990001"}
