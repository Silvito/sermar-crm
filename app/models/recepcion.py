"""Recepción digital: lo que informa, desde el formulario público del QR, quien deja un taxímetro para tarifar.

- Los datos ORIGINALES (lo que la persona escribió, la relación con el vehículo y el aviso que aceptó) no cambian
  nunca: los protege un trigger de la base (migración 0006). Son la constancia histórica.
- La gestión interna (estado, vínculos con licencia/vehículo/titular, contacto corregido, observaciones, orden de
  trabajo generada) va en columnas aparte. Vincular NO modifica las fichas de clientes, licencias ni vehículos.
- Una recepción no es una orden de trabajo: la orden se genera después, con el mecanismo existente
  (ordenes.crear), y queda referenciada en orden_id (único: una recepción, una orden como máximo).
- RecepcionEvento: historial de cambios (quién y cuándo). No se modifica ni se borra (triggers).
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base, ahora
from app.models.constantes import EstadoRecepcion, EventoRecepcion, RelacionRecepcion, en_lista

# Columnas que nunca cambian después de recibida (las protege trg_recepciones_datos_originales).
CAMPOS_ORIGINALES = ("licencia_informada", "licencia_normalizada", "patente_informada", "patente_normalizada",
                     "nombre_informado", "nombre_normalizado", "telefono_informado", "telefono_normalizado",
                     "relacion", "relacion_detalle", "aviso_version", "aviso_texto", "aviso_sha256",
                     "aviso_aceptado_en", "coincidencias", "comprobante_sha256", "creado_en")


class Recepcion(Base, Auditable):
    __tablename__ = "recepciones"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoRecepcion.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("relacion", RelacionRecepcion.TODOS), name="relacion_valida"),
        CheckConstraint("relacion <> 'otro' OR length(trim(coalesce(relacion_detalle, ''))) > 0",
                        name="detalle_de_otro"),
        # Una orden de trabajo sale de una sola recepción (y una recepción genera una sola orden).
        Index("uq_recepciones_orden_id", "orden_id", unique=True),
        Index("ix_recepciones_licencia_normalizada", "licencia_normalizada"),
        Index("ix_recepciones_patente_normalizada", "patente_normalizada"),
        Index("ix_recepciones_telefono_normalizado", "telefono_normalizado"),
        Index("ix_recepciones_estado", "estado"),
        # Cada comprobante del formulario se usa una sola vez: lo garantiza la base, y recién al confirmar.
        Index("uq_recepciones_comprobante_sha256", "comprobante_sha256", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # ---- datos originales (constancia: no cambian) ----
    licencia_informada: Mapped[str] = mapped_column(String(20))
    licencia_normalizada: Mapped[str] = mapped_column(String(20))
    patente_informada: Mapped[str] = mapped_column(String(15))
    patente_normalizada: Mapped[str] = mapped_column(String(15))
    nombre_informado: Mapped[str] = mapped_column(String(120))
    nombre_normalizado: Mapped[str] = mapped_column(String(120))
    telefono_informado: Mapped[str] = mapped_column(String(40))       # tal como lo escribió
    telefono_normalizado: Mapped[str] = mapped_column(String(10))     # 10 cifras: área + número
    relacion: Mapped[str] = mapped_column(String(25))
    relacion_detalle: Mapped[str | None] = mapped_column(String(80))
    aviso_version: Mapped[str] = mapped_column(String(20))
    aviso_texto: Mapped[str] = mapped_column(Text)                    # el texto exacto que aceptó
    aviso_sha256: Mapped[str] = mapped_column(String(64))
    aviso_aceptado_en: Mapped[datetime] = mapped_column(DateTime)
    coincidencias: Mapped[dict] = mapped_column(JSON)                 # lo que el sistema detectó al recibirla
    comprobante_sha256: Mapped[str | None] = mapped_column(String(64))  # huella del comprobante del formulario
    # ---- gestión interna ----
    estado: Mapped[str] = mapped_column(String(15), default=EstadoRecepcion.PENDIENTE)
    posible_duplicado_de_id: Mapped[int | None] = mapped_column(ForeignKey("recepciones.id"))
    licencia_id: Mapped[int | None] = mapped_column(ForeignKey("licencias.id"))
    vehiculo_id: Mapped[int | None] = mapped_column(ForeignKey("vehiculos.id"))
    entidad_id: Mapped[int | None] = mapped_column(ForeignKey("entidades.id"))   # titular vigente al vincular
    telefono_contacto: Mapped[str] = mapped_column(String(10))       # contacto de la operación (WhatsApp)
    revisado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    revisado_en: Mapped[datetime | None] = mapped_column(DateTime)
    observaciones_internas: Mapped[str | None] = mapped_column(Text)
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"))
    ot_generada_en: Mapped[datetime | None] = mapped_column(DateTime)
    ot_generada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    motivo_cancelacion: Mapped[str | None] = mapped_column(Text)

    licencia: Mapped["Licencia | None"] = relationship()  # noqa: F821
    vehiculo: Mapped["Vehiculo | None"] = relationship()  # noqa: F821
    entidad: Mapped["Entidad | None"] = relationship()  # noqa: F821
    orden: Mapped["OrdenTrabajo | None"] = relationship()  # noqa: F821

    @property
    def relacion_legible(self) -> str:
        texto = RelacionRecepcion.ETIQUETAS.get(self.relacion, self.relacion)
        return f"{texto}: {self.relacion_detalle}" if self.relacion == RelacionRecepcion.OTRO else texto

    @property
    def estado_legible(self) -> str:
        return EstadoRecepcion.ETIQUETAS.get(self.estado, self.estado)


class RecepcionEvento(Base):
    __tablename__ = "recepcion_eventos"
    __table_args__ = (CheckConstraint(en_lista("tipo", EventoRecepcion.TODOS), name="tipo_valido"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    recepcion_id: Mapped[int] = mapped_column(ForeignKey("recepciones.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(25))
    estado_anterior: Mapped[str | None] = mapped_column(String(15))
    estado_nuevo: Mapped[str | None] = mapped_column(String(15))
    detalle: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nombre: Mapped[str] = mapped_column(String(50), default="formulario")


class RecepcionHabilitacion(Base):
    """Habilitación administrativa de la recepción digital: UNA fila (id = 1). Fuente única de verdad: se cambia
    en la misma transacción que su registro de actividad (si algo falla, no cambia nada) y el proceso público la lee
    en cada solicitud. Las confirmaciones toman primero el bloqueo de escritura de esta fila: una deshabilitación ya
    confirmada nunca deja pasar una recepción nueva."""
    __tablename__ = "recepcion_habilitacion"
    __table_args__ = (CheckConstraint("id = 1", name="fila_unica"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    habilitada: Mapped[bool] = mapped_column(Boolean, default=False)
    cambiado_en: Mapped[datetime | None] = mapped_column(DateTime)
    cambiado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
