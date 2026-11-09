"""Dinero: SIEMPRE enteros en centavos de peso argentino (ARS) dentro del sistema.

    $ 1.234,56  <->  123456

- La base de datos, los servicios y los cálculos usan centavos (int).
- Solo la capa de entrada/salida (formularios, pantallas, CSV) convierte a pesos.
- Nunca usar float para importes.
- El IVA se maneja con alícuotas en puntos básicos: 21 % = 2100, 10,5 % = 1050.
  Redondeo: mitad hacia arriba al centavo. (Revisar el criterio con el contador.)
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

from app.core.errores import ErrorValidacion

CENTAVOS_POR_PESO = 100


def parsear_pesos(texto: str) -> Decimal:
    """Interpreta texto en formato argentino. Admite '$', espacios y miles con punto.

    '1.234,56' -> 1234.56 | '1234,5' -> 1234.5 | '1234.56' -> 1234.56 | '1.234' -> 1234
    Un único punto seguido de 1 o 2 dígitos se toma como decimal; en otro caso, como miles.
    """
    t = str(texto).replace("$", "").replace(" ", "").replace("\u00a0", "")
    if not t:
        raise ErrorValidacion("El importe está vacío")
    signo = 1
    if t.startswith("-"):
        signo, t = -1, t[1:]
    if "," in t:
        entero, _, decimales = t.rpartition(",")
        entero = entero.replace(".", "")
    elif t.count(".") == 1 and len(t.split(".")[1]) <= 2:
        entero, decimales = t.split(".")
    else:
        entero, decimales = t.replace(".", ""), ""
    if entero == "":
        entero = "0"
    if not entero.isdigit() or (decimales and not decimales.isdigit()):
        raise ErrorValidacion(f"Importe inválido: {texto!r}")
    if len(decimales) > 2:
        raise ErrorValidacion("El importe admite como máximo 2 decimales")
    return signo * Decimal(f"{entero}.{decimales or '0'}")


def _a_decimal(valor) -> Decimal:
    if isinstance(valor, bool):
        raise ErrorValidacion("Importe inválido")
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        return Decimal(str(valor))
    if isinstance(valor, str):
        return parsear_pesos(valor)
    raise ErrorValidacion("Importe inválido")


def pesos_a_centavos(valor) -> int:
    """Pesos (int, Decimal, str en formato argentino) -> centavos enteros."""
    try:
        return int((_a_decimal(valor) * CENTAVOS_POR_PESO).quantize(Decimal(1), ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ErrorValidacion("Importe inválido") from exc


def centavos_a_pesos(centavos: int) -> Decimal:
    return (Decimal(centavos) / CENTAVOS_POR_PESO).quantize(Decimal("0.01"))


def formatear_pesos(centavos: int) -> str:
    """123456 -> '$ 1.234,56'"""
    signo = "-" if centavos < 0 else ""
    absoluto = abs(centavos)
    entero = f"{absoluto // 100:,}".replace(",", ".")
    return f"{signo}$ {entero},{absoluto % 100:02d}"


# ---------------- IVA ----------------

class Desglose(NamedTuple):
    neto: int
    iva: int
    total: int
    alicuota_bp: int


def porcentaje_a_bp(porcentaje) -> int:
    """21 -> 2100 ; '10,5' -> 1050."""
    valor = (_a_decimal(porcentaje) * 100).quantize(Decimal(1), ROUND_HALF_UP)
    if not 0 <= valor <= 10000:
        raise ErrorValidacion("La alícuota debe estar entre 0 % y 100 %")
    return int(valor)


def _dividir_redondeando(numerador: int, divisor: int) -> int:
    signo = -1 if numerador < 0 else 1
    return signo * ((abs(numerador) * 2 + divisor) // (2 * divisor))


def calcular_iva_desde_neto(neto: int, alicuota_bp: int) -> Desglose:
    iva = _dividir_redondeando(neto * alicuota_bp, 10000)
    return Desglose(neto, iva, neto + iva, alicuota_bp)


def desglosar_iva_desde_total(total: int, alicuota_bp: int) -> Desglose:
    """Para precios finales: separa neto e IVA contenidos en el total."""
    neto = _dividir_redondeando(total * 10000, 10000 + alicuota_bp)
    return Desglose(neto, total - neto, total, alicuota_bp)
