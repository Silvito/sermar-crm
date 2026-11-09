"""Valores permitidos. Se guardan como texto legible y se validan con CHECK en la base."""


def en_lista(columna: str, valores) -> str:
    return f"{columna} IN ({', '.join(repr(v) for v in valores)})"


class Rol:
    ADMIN = "administrador"
    OPERADOR = "operador"
    TODOS = (ADMIN, OPERADOR)


class TipoEntidad:
    PERSONA = "persona"
    ORGANIZACION = "organizacion"
    TODOS = (PERSONA, ORGANIZACION)


class EstadoEntidad:
    ACTIVO = "activo"
    INACTIVO = "inactivo"
    TODOS = (ACTIVO, INACTIVO)


class EstadoLicencia:
    ACTIVA = "activa"
    SUSPENDIDA = "suspendida"
    BAJA = "baja"
    TODOS = (ACTIVA, SUSPENDIDA, BAJA)


class EstadoVehiculo:
    ACTIVO = "activo"
    BAJA = "baja"
    TODOS = (ACTIVO, BAJA)


class EstadoEquipo:
    DESCONOCIDO = "desconocido"  # p. ej. equipos importados del Excel sin dato
    NUEVO = "nuevo"
    USADO = "usado"
    REPARADO = "reparado"
    VENDIDO = "vendido"
    RETIRADO = "retirado"
    TODOS = (DESCONOCIDO, NUEVO, USADO, REPARADO, VENDIDO, RETIRADO)


class UbicacionEquipo:
    """Ubicación FÍSICA. Es distinta de la propiedad y de la instalación en una licencia."""
    DESCONOCIDA = "desconocida"
    TALLER = "taller"
    DEPOSITO = "deposito"
    CON_CLIENTE = "con_cliente"
    EN_VEHICULO = "en_vehiculo"
    TODOS = (DESCONOCIDA, TALLER, DEPOSITO, CON_CLIENTE, EN_VEHICULO)


class Origen:
    MANUAL = "manual"
    IMPORTADO = "importado"
    TODOS = (MANUAL, IMPORTADO)


class EstadoAlerta:
    ABIERTA = "abierta"
    RESUELTA = "resuelta"
    DESCARTADA = "descartada"
    TODOS = (ABIERTA, RESUELTA, DESCARTADA)


class CategoriaAdjunto:
    FOTO = "foto"
    DOCUMENTO = "documento"
    CERTIFICADO = "certificado"
    OTRO = "otro"
    TODOS = (FOTO, DOCUMENTO, CERTIFICADO, OTRO)
