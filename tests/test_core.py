import pytest

from app.core.dinero import (calcular_iva_desde_neto, centavos_a_pesos, desglosar_iva_desde_total,
                             formatear_pesos, parsear_pesos, pesos_a_centavos, porcentaje_a_bp)
from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto


def test_normalizar_texto():
    assert normalizar_texto("  Pérez   Núñez ") == "PEREZ NUNEZ"
    assert normalizar_texto(None) == ""


def test_normalizar_codigo():
    assert normalizar_codigo("ab 123-cd") == "AB123CD"
    assert normalizar_codigo("  ") is None
    assert normalizar_codigo(None) is None


@pytest.mark.parametrize("texto,esperado", [
    ("1.234,56", 123456), ("1234,5", 123450), ("1234.56", 123456), ("1.234", 123400),
    ("$ 2.500", 250000), ("0,99", 99), (",50", 50), ("-10,25", -1025), ("1.234.567,89", 123456789),
])
def test_parsear_pesos(texto, esperado):
    assert pesos_a_centavos(texto) == esperado


@pytest.mark.parametrize("malo", ["", "abc", "12,345", "1,2,3x"])
def test_parsear_pesos_invalidos(malo):
    with pytest.raises(ErrorValidacion):
        parsear_pesos(malo)


def test_conversiones_y_formato():
    assert pesos_a_centavos(10) == 1000
    assert pesos_a_centavos(19.99) == 1999          # sin errores de float
    assert str(centavos_a_pesos(123456)) == "1234.56"
    assert formatear_pesos(123456) == "$ 1.234,56"
    assert formatear_pesos(-5) == "-$ 0,05"
    assert formatear_pesos(0) == "$ 0,00"


def test_iva():
    d = calcular_iva_desde_neto(100000, porcentaje_a_bp(21))
    assert (d.neto, d.iva, d.total) == (100000, 21000, 121000)
    d = desglosar_iva_desde_total(121000, 2100)
    assert (d.neto, d.iva, d.total) == (100000, 21000, 121000)
    assert porcentaje_a_bp("10,5") == 1050
    assert calcular_iva_desde_neto(1, 2100).iva == 0              # 0,21 centavo -> 0
    assert calcular_iva_desde_neto(50, 2100).iva == 11            # 10,5 -> 11 (mitad hacia arriba)
    d = desglosar_iva_desde_total(12345, 2100)
    assert d.neto + d.iva == d.total                              # siempre cierra
    assert calcular_iva_desde_neto(-100000, 2100).iva == -21000   # descuentos/notas
    with pytest.raises(ErrorValidacion):
        porcentaje_a_bp(150)
