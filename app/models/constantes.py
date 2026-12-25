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


class TipoTransaccion:
    VENTA_SERMAR = "venta_sermar"          # SERMAR vende a un cliente
    COMPRA_SERMAR = "compra_sermar"        # SERMAR compra a un cliente
    ENTRE_TAXISTAS = "entre_taxistas"      # venta entre dos taxistas, sin intervención de SERMAR
    INTERMEDIACION = "intermediacion"      # SERMAR intermedia entre dos partes (puede cobrar comisión)
    TODOS = (VENTA_SERMAR, COMPRA_SERMAR, ENTRE_TAXISTAS, INTERMEDIACION)


class EstadoTransaccion:
    PENDIENTE = "pendiente"
    CONCRETADA = "concretada"
    ANULADA = "anulada"
    TODOS = (PENDIENTE, CONCRETADA, ANULADA)


class FormaPago:
    EFECTIVO = "efectivo"
    TRANSFERENCIA = "transferencia"
    TARJETA = "tarjeta"
    CHEQUE = "cheque"
    OTRO = "otro"
    TODOS = (EFECTIVO, TRANSFERENCIA, TARJETA, CHEQUE, OTRO)


class TipoOrden:
    REPARACION = "reparacion"
    DIAGNOSTICO = "diagnostico"
    INSTALACION = "instalacion"
    TODOS = (REPARACION, DIAGNOSTICO, INSTALACION)       # los que se pueden elegir (0.8.0)
    DEFECTO = REPARACION
    NOMBRES = {REPARACION: "Reparación", DIAGNOSTICO: "Diagnóstico", INSTALACION: "Nueva instalación"}
    # Solo para órdenes creadas antes de la 0.8.0: conservan su tipo, no se ofrecen ni se aceptan en órdenes nuevas.
    HISTORICOS = ("desinstalacion", "cambio_taximetro", "cambio_vehiculo", "cambio_tarifa", "mantenimiento",
                  "instalacion_accesorios", "electricidad_automotriz", "otros")
    ADMITIDOS = TODOS + HISTORICOS                       # los que acepta la base (CHECK de la migración 0003)

    @classmethod
    def nombre(cls, tipo: str) -> str:
        return cls.NOMBRES.get(tipo) or tipo.replace("_", " ").capitalize()


class EstadoOrden:
    INGRESADO = "ingresado"
    EN_DIAGNOSTICO = "en_diagnostico"
    PRESUPUESTADO = "presupuestado"
    ESPERANDO_APROBACION = "esperando_aprobacion"
    APROBADO = "aprobado"
    EN_REPARACION = "en_reparacion"
    ESPERANDO_REPUESTOS = "esperando_repuestos"
    LISTO = "listo_para_entregar"
    ENTREGADO = "entregado"
    CANCELADO = "cancelado"
    TODOS = (INGRESADO, EN_DIAGNOSTICO, PRESUPUESTADO, ESPERANDO_APROBACION, APROBADO, EN_REPARACION,
             ESPERANDO_REPUESTOS, LISTO, ENTREGADO, CANCELADO)
    CERRADOS = (ENTREGADO, CANCELADO)
    ABIERTOS = (INGRESADO, EN_DIAGNOSTICO, PRESUPUESTADO, ESPERANDO_APROBACION, APROBADO, EN_REPARACION,
                ESPERANDO_REPUESTOS, LISTO)
    # Desde la 0.9.0 se eligen solo cuatro (y cancelar, aparte). «Terminado» es el valor de siempre «entregado»: cierra la
    # orden. Los demás quedan para las órdenes viejas: no se reescriben, se muestran y se filtran dentro de su grupo.
    ELEGIBLES = (INGRESADO, EN_REPARACION, LISTO, ENTREGADO)
    NOMBRES = {INGRESADO: "Ingresado", EN_REPARACION: "En reparación", LISTO: "Listo para entregar",
               ENTREGADO: "Terminado", CANCELADO: "Cancelado"}
    NOMBRES_VIEJOS = {EN_DIAGNOSTICO: "En diagnóstico", PRESUPUESTADO: "Presupuestado", APROBADO: "Aprobado",
                      ESPERANDO_APROBACION: "Esperando aprobación", ESPERANDO_REPUESTOS: "Esperando repuestos"}
    GRUPO = {EN_DIAGNOSTICO: INGRESADO, PRESUPUESTADO: INGRESADO, ESPERANDO_APROBACION: INGRESADO, APROBADO: INGRESADO,
             ESPERANDO_REPUESTOS: EN_REPARACION}

    @classmethod
    def grupo(cls, estado: str) -> str:
        return cls.GRUPO.get(estado, estado)

    @classmethod
    def del_grupo(cls, estado: str) -> tuple[str, ...]:
        """Los estados guardados que se muestran con ese nombre (para filtrar y contar)."""
        return tuple(e for e in cls.TODOS if estado in (e, cls.GRUPO.get(e)))


class TipoItem:
    SERVICIO = "servicio"
    PRODUCTO = "producto"
    MANO_OBRA = "mano_obra"
    OTRO = "otro"
    TODOS = (SERVICIO, PRODUCTO, MANO_OBRA, OTRO)


class EstadoPresupuesto:
    BORRADOR = "borrador"
    ENVIADO = "enviado"
    APROBADO = "aprobado"
    RECHAZADO = "rechazado"
    TODOS = (BORRADOR, ENVIADO, APROBADO, RECHAZADO)
    EDITABLES = (BORRADOR, ENVIADO)


class ModoPrecio:
    FINAL = "final"                          # precio final, sin desglosar IVA
    FINAL_DISCRIMINADO = "final_discriminado"  # precio final; se muestra el IVA contenido
    NETO_MAS_IVA = "neto_mas_iva"            # precios netos; se suma el IVA
    TODOS = (FINAL, FINAL_DISCRIMINADO, NETO_MAS_IVA)


class TipoPago:
    SENA = "sena"
    PARCIAL = "parcial"
    SALDO = "saldo"
    TODOS = (SENA, PARCIAL, SALDO)


class TipoMovimiento:
    ENTRADA = "entrada"
    AJUSTE_POSITIVO = "ajuste_positivo"
    AJUSTE_NEGATIVO = "ajuste_negativo"
    CONSUMO_ORDEN = "consumo_orden"
    DEVOLUCION_ORDEN = "devolucion_orden"
    TODOS = (ENTRADA, AJUSTE_POSITIVO, AJUSTE_NEGATIVO, CONSUMO_ORDEN, DEVOLUCION_ORDEN)
    SUMAN = (ENTRADA, AJUSTE_POSITIVO, DEVOLUCION_ORDEN)


class EstadoItemTarifada:
    """Renglón de una campaña de tarifa (un taxímetro en servicio)."""
    PENDIENTE = "pendiente"      # incluido en la campaña, la tarifada todavía no se hizo
    TARIFADA = "tarifada"        # tarifada realizada (precinto nuevo registrado)
    EXCLUIDO = "excluido"        # quitado de la campaña con motivo (no se borra)
    TODOS = (PENDIENTE, TARIFADA, EXCLUIDO)


class EstadoCertificado:
    """Hechos reales, en orden. «Enviado» no es «recibido»; «presentado» no es «firmado»; «firmado» no es «entregado»."""
    GENERADO = "generado"
    ENVIADO = "enviado"          # el operador confirmó que lo envió por WhatsApp
    PRESENTADO = "presentado"    # el cliente trajo el certificado impreso
    FIRMADO = "firmado"          # firmado y sellado por el responsable técnico
    ENTREGADO = "entregado"      # devuelto al cliente firmado y sellado
    TODOS = (GENERADO, ENVIADO, PRESENTADO, FIRMADO, ENTREGADO)


class EventoTarifada:
    INCORPORADO = "incorporado"
    TARIFADA = "tarifada"
    CERTIFICADO = "certificado_generado"
    TELEFONO = "telefono_cargado"
    DATOS = "datos_completados"
    ENVIADO = "enviado"
    REENVIADO = "reenviado"
    PRESENTADO = "presentado"
    FIRMADO = "firmado"
    ENTREGADO = "entregado"
    CORREGIDO = "corregido"
    EXCLUIDO = "excluido"
    TODOS = (INCORPORADO, TARIFADA, CERTIFICADO, TELEFONO, DATOS, ENVIADO, REENVIADO, PRESENTADO, FIRMADO,
             ENTREGADO, CORREGIDO, EXCLUIDO)


class EstadoRecepcion:
    """Recepción digital (formulario público del QR). Una recepción NO es una orden de trabajo."""
    PENDIENTE = "pendiente"            # recién recibida, sin observaciones
    PARA_REVISAR = "para_revisar"      # hay algo que verificar (licencia, patente, teléfono, duplicado)
    LISTA = "lista_para_ot"            # verificada: se puede generar la orden de trabajo
    OT_GENERADA = "ot_generada"        # ya tiene su orden (estado final)
    CANCELADA = "cancelada"            # descartada con motivo (no se borra)
    TODOS = (PENDIENTE, PARA_REVISAR, LISTA, OT_GENERADA, CANCELADA)
    ABIERTOS = (PENDIENTE, PARA_REVISAR, LISTA)
    ETIQUETAS = {PENDIENTE: "Pendiente", PARA_REVISAR: "Para revisar", LISTA: "Lista para generar OT",
                 OT_GENERADA: "OT generada", CANCELADA: "Cancelada"}


class RelacionRecepcion:
    """Relación con el vehículo de quien entrega el taxímetro (no tiene por qué ser el titular)."""
    TITULAR = "titular"
    CHOFER = "chofer"
    FAMILIAR = "familiar"
    EMPLEADO = "empleado_representante"
    OTRO = "otro"
    TODOS = (TITULAR, CHOFER, FAMILIAR, EMPLEADO, OTRO)
    ETIQUETAS = {TITULAR: "Titular de la licencia", CHOFER: "Chofer", FAMILIAR: "Familiar del titular",
                 EMPLEADO: "Empleado / Representante", OTRO: "Otro"}


class EventoRecepcion:
    RECIBIDA = "recibida"
    ESTADO = "estado"
    VINCULADA = "licencia_vinculada"
    CONTACTO = "contacto_corregido"
    TELEFONO_FICHA = "telefono_en_ficha"
    OBSERVACIONES = "observaciones"
    OT_GENERADA = "ot_generada"
    OT_ELIMINADA = "ot_eliminada"
    TODOS = (RECIBIDA, ESTADO, VINCULADA, CONTACTO, TELEFONO_FICHA, OBSERVACIONES, OT_GENERADA, OT_ELIMINADA)
