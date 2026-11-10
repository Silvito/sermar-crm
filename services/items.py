"""Resolución común de renglones (órdenes y presupuestos): arma las instantáneas de precio y costo."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dinero import pesos_a_centavos
from app.core.errores import ErrorValidacion
from app.models import Producto, Servicio
from app.models.constantes import TipoItem
from app.services import servicios
from app.services.comun import limpiar


def cantidad_entera(valor, nombre: str = "La cantidad") -> int:
    try:
        n = int(("" if valor is None else str(valor)).strip() or "1")
    except ValueError as exc:
        raise ErrorValidacion(f"{nombre} debe ser un número entero") from exc
    if n <= 0:
        raise ErrorValidacion(f"{nombre} debe ser mayor que cero")
    return n


def resolver(db: Session, datos: dict) -> dict:
    """-> campos del renglón. El precio sale del tarifario/producto, salvo que se ingrese uno a mano."""
    tipo = datos.get("tipo")
    if tipo not in TipoItem.TODOS:
        raise ErrorValidacion("Elija el tipo de renglón")
    cantidad = cantidad_entera(datos.get("cantidad"))
    manual = limpiar(datos.get("precio"))
    precio_manual = pesos_a_centavos(manual) if manual else None
    if precio_manual is not None and precio_manual < 0:
        raise ErrorValidacion("El precio no puede ser negativo")
    campos = {"tipo": tipo, "cantidad": cantidad, "servicio_id": None, "producto_id": None, "costo_unitario_centavos": 0}
    if tipo == TipoItem.SERVICIO:
        servicio = db.get(Servicio, int(datos.get("servicio_id") or 0))
        if servicio is None or not servicio.activo:
            raise ErrorValidacion("Elija un servicio del catálogo")
        vigente = servicios.precio_vigente(db, servicio.id)
        precio = precio_manual if precio_manual is not None else (vigente.precio_centavos if vigente else None)
        if precio is None:
            raise ErrorValidacion("El servicio no tiene precio vigente")
        campos.update(servicio_id=servicio.id, descripcion=servicio.nombre, precio_unitario_centavos=precio)
    elif tipo == TipoItem.PRODUCTO:
        producto = db.get(Producto, int(datos.get("producto_id") or 0))
        if producto is None or not producto.activo:
            raise ErrorValidacion("Elija un producto del inventario")
        campos.update(producto_id=producto.id, descripcion=producto.nombre, costo_unitario_centavos=producto.costo_centavos,
                      precio_unitario_centavos=precio_manual if precio_manual is not None else producto.precio_venta_centavos)
    else:
        descripcion = limpiar(datos.get("descripcion"))
        if not descripcion:
            raise ErrorValidacion("Escriba la descripción del renglón")
        if precio_manual is None:
            raise ErrorValidacion("Ingrese el importe")
        campos.update(descripcion=descripcion[:255], precio_unitario_centavos=precio_manual)
    return campos
