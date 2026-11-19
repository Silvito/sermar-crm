from app.models.base import Base
from app.models.usuario import RegistroActividad, Usuario
from app.models.entidad import Entidad
from app.models.licencia import Licencia, LicenciaTitular
from app.models.vehiculo import Vehiculo
from app.models.equipo import Equipo, Precinto, PropiedadEquipo
from app.models.asignacion import Asignacion, AsignacionExcepcion
from app.models.sistema import Adjunto, AlertaRevision, Secuencia
from app.models.taller import (MovimientoInventario, OrdenItem, OrdenTrabajo, Pago, Presupuesto, PresupuestoItem,
                               Producto, Servicio, ServicioPrecio, TransaccionEquipo)
from app.models.tarifada import CampanaItem, CampanaTarifa, Certificado, TarifadaEvento
from app.models.recepcion import Recepcion, RecepcionEvento, RecepcionHabilitacion
from app.models.certificado_precinto import CertificadoPrecinto
from app.models.importacion import EstadoFila, EstadoLote, ImportFila, ImportLote
from app.models import normalizacion  # noqa: F401  (registra los eventos)

__all__ = [
    "Base", "Usuario", "RegistroActividad", "Entidad", "Licencia", "LicenciaTitular",
    "Vehiculo", "Equipo", "Precinto", "PropiedadEquipo", "Asignacion", "AsignacionExcepcion",
    "Adjunto", "AlertaRevision", "Secuencia", "MovimientoInventario", "OrdenItem", "OrdenTrabajo", "Pago", "Presupuesto", "PresupuestoItem", "Producto", "Servicio", "ServicioPrecio", "TransaccionEquipo", "ImportLote", "ImportFila", "EstadoFila", "EstadoLote",
    "CampanaTarifa", "CampanaItem", "Certificado", "TarifadaEvento", "Recepcion", "RecepcionEvento", "RecepcionHabilitacion",
    "CertificadoPrecinto",
]
