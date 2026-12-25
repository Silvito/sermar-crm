"""Etapas 4 y 5: operaciones comerciales, servicios, inventario, órdenes, presupuestos y pagos.
Importes SIEMPRE en centavos enteros (ver app/core/dinero.py)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Auditable, Base, ahora
from app.models.constantes import (EstadoOrden, EstadoPresupuesto, EstadoTransaccion, FormaPago, ModoPrecio,
                                   TipoItem, TipoMovimiento, TipoOrden, TipoPago, TipoTransaccion, en_lista)


class TransaccionEquipo(Base, Auditable):
    """Compraventa o intermediación de un taxímetro. Concretarla cambia la PROPIEDAD y nada más:
    no toca instalaciones ni precintos (el historial técnico del equipo se conserva)."""
    __tablename__ = "transacciones_equipo"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoTransaccion.TODOS), name="tipo_valido"),
        CheckConstraint(en_lista("estado", EstadoTransaccion.TODOS), name="estado_valido"),
        CheckConstraint("vendedor_id <> comprador_id", name="partes_distintas"),
        CheckConstraint("precio_centavos >= 0 AND comision_centavos >= 0", name="importes_validos"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    equipo_id: Mapped[int] = mapped_column(ForeignKey("equipos.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    vendedor_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"), index=True)
    comprador_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date)
    precio_centavos: Mapped[int] = mapped_column(Integer, default=0)
    forma_pago: Mapped[str | None] = mapped_column(String(15))
    comision_centavos: Mapped[int] = mapped_column(Integer, default=0)   # lo que cobra SERMAR (ingreso)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoTransaccion.PENDIENTE)
    observaciones: Mapped[str | None] = mapped_column(Text)
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"))  # instalación asociada
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    concretada_en: Mapped[datetime | None] = mapped_column(DateTime)

    equipo: Mapped["Equipo"] = relationship()  # noqa: F821
    vendedor: Mapped["Entidad"] = relationship(foreign_keys=[vendedor_id])  # noqa: F821
    comprador: Mapped["Entidad"] = relationship(foreign_keys=[comprador_id])  # noqa: F821


class Servicio(Base, Auditable):
    __tablename__ = "servicios"
    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120), unique=True)
    descripcion: Mapped[str | None] = mapped_column(Text)
    categoria: Mapped[str | None] = mapped_column(String(60))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    precios: Mapped[list[ServicioPrecio]] = relationship(back_populates="servicio",
                                                         order_by="ServicioPrecio.vigente_desde.desc()")


class ServicioPrecio(Base):
    """Tarifario con vigencia. Cambiar un precio cierra el anterior; las órdenes ya cargadas
    conservan el precio con que se cargaron."""
    __tablename__ = "servicio_precios"
    __table_args__ = (
        CheckConstraint("precio_centavos >= 0", name="precio_valido"),
        CheckConstraint("vigente_hasta IS NULL OR vigente_hasta >= vigente_desde", name="vigencia_coherente"),
        Index("uq_servicio_precios_vigente", "servicio_id", unique=True, sqlite_where=text("vigente_hasta IS NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    servicio_id: Mapped[int] = mapped_column(ForeignKey("servicios.id"), index=True)
    precio_centavos: Mapped[int] = mapped_column(Integer)
    vigente_desde: Mapped[date] = mapped_column(Date)
    vigente_hasta: Mapped[date | None] = mapped_column(Date)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    servicio: Mapped[Servicio] = relationship(back_populates="precios")


class Producto(Base, Auditable):
    __tablename__ = "productos"
    __table_args__ = (
        CheckConstraint("stock >= 0", name="stock_no_negativo"),
        CheckConstraint("stock_minimo >= 0 AND costo_centavos >= 0 AND precio_venta_centavos >= 0", name="valores_validos"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(160))
    categoria: Mapped[str | None] = mapped_column(String(60), index=True)
    costo_centavos: Mapped[int] = mapped_column(Integer, default=0)
    precio_venta_centavos: Mapped[int] = mapped_column(Integer, default=0)
    stock: Mapped[int] = mapped_column(Integer, default=0)       # solo cambia mediante movimientos
    stock_minimo: Mapped[int] = mapped_column(Integer, default=0)
    proveedor: Mapped[str | None] = mapped_column(String(120))
    ubicacion: Mapped[str | None] = mapped_column(String(80))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    observaciones: Mapped[str | None] = mapped_column(Text)


class MovimientoInventario(Base):
    """Libro de stock: el stock de un producto es siempre la suma de sus movimientos."""
    __tablename__ = "movimientos_inventario"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoMovimiento.TODOS), name="tipo_valido"),
        CheckConstraint("cantidad <> 0", name="cantidad_distinta_de_cero"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    producto_id: Mapped[int] = mapped_column(ForeignKey("productos.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(20))
    cantidad: Mapped[int] = mapped_column(Integer)                # con signo: + entra, - sale
    stock_resultante: Mapped[int] = mapped_column(Integer)
    costo_unitario_centavos: Mapped[int | None] = mapped_column(Integer)
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"), index=True)
    motivo: Mapped[str | None] = mapped_column(Text)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    fecha: Mapped[datetime] = mapped_column(DateTime, default=ahora, index=True)
    producto: Mapped[Producto] = relationship()


class OrdenTrabajo(Base, Auditable):
    __tablename__ = "ordenes_trabajo"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoOrden.ADMITIDOS), name="tipo_valido"),
        CheckConstraint(en_lista("estado", EstadoOrden.TODOS), name="estado_valido"),
        CheckConstraint("total_centavos >= 0", name="total_valido"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(20), unique=True)          # OT-AAAA-0001
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"), index=True)   # cliente
    licencia_id: Mapped[int | None] = mapped_column(ForeignKey("licencias.id"), index=True)
    vehiculo_id: Mapped[int | None] = mapped_column(ForeignKey("vehiculos.id"))
    equipo_id: Mapped[int | None] = mapped_column(ForeignKey("equipos.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(30))
    estado: Mapped[str] = mapped_column(String(25), default=EstadoOrden.INGRESADO, index=True)
    fecha_ingreso: Mapped[date] = mapped_column(Date, default=date.today)
    fecha_fin: Mapped[date | None] = mapped_column(Date)
    tecnico_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    diagnostico: Mapped[str | None] = mapped_column(Text)
    trabajo_realizado: Mapped[str | None] = mapped_column(Text)
    observaciones: Mapped[str | None] = mapped_column(Text)
    total_centavos: Mapped[int] = mapped_column(Integer, default=0)
    cerrada_en: Mapped[datetime | None] = mapped_column(DateTime)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))

    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
    licencia: Mapped["Licencia | None"] = relationship()  # noqa: F821
    vehiculo: Mapped["Vehiculo | None"] = relationship()  # noqa: F821
    equipo: Mapped["Equipo | None"] = relationship()  # noqa: F821
    tecnico: Mapped["Usuario | None"] = relationship(foreign_keys=[tecnico_id])  # noqa: F821
    items: Mapped[list[OrdenItem]] = relationship(back_populates="orden", order_by="OrdenItem.id")

    @property
    def tipo_legible(self) -> str:
        return TipoOrden.nombre(self.tipo)

    @property
    def estado_grupo(self) -> str:
        return EstadoOrden.grupo(self.estado)

    @property
    def estado_legible(self) -> str:
        return EstadoOrden.NOMBRES[self.estado_grupo]

    @property
    def estado_viejo(self) -> str | None:
        """Nombre del estado que tenía en una versión anterior, si ya no se usa (se muestra como dato)."""
        return EstadoOrden.NOMBRES_VIEJOS.get(self.estado)

    @property
    def cerrada(self) -> bool:
        return self.estado in EstadoOrden.CERRADOS


class _ItemMixin:
    tipo: Mapped[str] = mapped_column(String(12))
    servicio_id: Mapped[int | None] = mapped_column(ForeignKey("servicios.id"))
    producto_id: Mapped[int | None] = mapped_column(ForeignKey("productos.id"))
    descripcion: Mapped[str] = mapped_column(String(255))
    cantidad: Mapped[int] = mapped_column(Integer, default=1)
    # Instantáneas: no cambian aunque después cambie el tarifario o el costo del producto.
    precio_unitario_centavos: Mapped[int] = mapped_column(Integer)
    costo_unitario_centavos: Mapped[int] = mapped_column(Integer, default=0)

    @property
    def subtotal_centavos(self) -> int:
        return self.cantidad * self.precio_unitario_centavos


class OrdenItem(Base, _ItemMixin):
    __tablename__ = "orden_items"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoItem.TODOS), name="tipo_valido"),
        CheckConstraint("cantidad > 0 AND precio_unitario_centavos >= 0 AND costo_unitario_centavos >= 0", name="valores_validos"),
        CheckConstraint("tipo <> 'producto' OR producto_id IS NOT NULL", name="producto_requerido"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    orden_id: Mapped[int] = mapped_column(ForeignKey("ordenes_trabajo.id"), index=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    orden: Mapped[OrdenTrabajo] = relationship(back_populates="items")


class Presupuesto(Base, Auditable):
    __tablename__ = "presupuestos"
    __table_args__ = (
        CheckConstraint(en_lista("estado", EstadoPresupuesto.TODOS), name="estado_valido"),
        CheckConstraint(en_lista("modo_precio", ModoPrecio.TODOS), name="modo_valido"),
        CheckConstraint("alicuota_bp BETWEEN 0 AND 10000", name="alicuota_valida"),
        CheckConstraint("descuento_centavos >= 0 AND bonificacion_centavos >= 0", name="descuentos_validos"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(20), unique=True)          # PR-AAAA-0001
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"), index=True)
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"), index=True)
    fecha: Mapped[date] = mapped_column(Date, default=date.today)
    validez_hasta: Mapped[date | None] = mapped_column(Date)
    estado: Mapped[str] = mapped_column(String(12), default=EstadoPresupuesto.BORRADOR, index=True)
    modo_precio: Mapped[str] = mapped_column(String(20), default=ModoPrecio.FINAL)
    alicuota_bp: Mapped[int] = mapped_column(Integer, default=2100)
    descuento_centavos: Mapped[int] = mapped_column(Integer, default=0)
    bonificacion_centavos: Mapped[int] = mapped_column(Integer, default=0)
    forma_pago: Mapped[str | None] = mapped_column(String(60))
    observaciones: Mapped[str | None] = mapped_column(Text)
    # Totales calculados (se recalculan en cada cambio). neto/iva son NULL cuando no se discrimina IVA.
    subtotal_centavos: Mapped[int] = mapped_column(Integer, default=0)
    neto_centavos: Mapped[int | None] = mapped_column(Integer)
    iva_centavos: Mapped[int | None] = mapped_column(Integer)
    total_centavos: Mapped[int] = mapped_column(Integer, default=0)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))

    entidad: Mapped["Entidad"] = relationship()  # noqa: F821
    orden: Mapped[OrdenTrabajo | None] = relationship()
    items: Mapped[list[PresupuestoItem]] = relationship(back_populates="presupuesto", order_by="PresupuestoItem.id")


class PresupuestoItem(Base, _ItemMixin):
    __tablename__ = "presupuesto_items"
    __table_args__ = (
        CheckConstraint(en_lista("tipo", TipoItem.TODOS), name="tipo_valido"),
        CheckConstraint("cantidad > 0 AND precio_unitario_centavos >= 0 AND costo_unitario_centavos >= 0", name="valores_validos"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    presupuesto_id: Mapped[int] = mapped_column(ForeignKey("presupuestos.id"), index=True)
    presupuesto: Mapped[Presupuesto] = relationship(back_populates="items")


class Pago(Base):
    """Un cobro. Nunca se borra: si fue un error se ANULA con motivo (queda el rastro)."""
    __tablename__ = "pagos"
    __table_args__ = (
        CheckConstraint("monto_centavos > 0", name="monto_positivo"),
        CheckConstraint(en_lista("forma_pago", FormaPago.TODOS), name="forma_valida"),
        CheckConstraint(en_lista("tipo", TipoPago.TODOS), name="tipo_valido"),
        CheckConstraint("orden_id IS NOT NULL OR presupuesto_id IS NOT NULL", name="con_documento"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, default=date.today, index=True)
    monto_centavos: Mapped[int] = mapped_column(Integer)
    forma_pago: Mapped[str] = mapped_column(String(15), default=FormaPago.EFECTIVO)
    tipo: Mapped[str] = mapped_column(String(10), default=TipoPago.PARCIAL)
    entidad_id: Mapped[int] = mapped_column(ForeignKey("entidades.id"), index=True)
    orden_id: Mapped[int | None] = mapped_column(ForeignKey("ordenes_trabajo.id"), index=True)
    presupuesto_id: Mapped[int | None] = mapped_column(ForeignKey("presupuestos.id"), index=True)
    observaciones: Mapped[str | None] = mapped_column(Text)
    creado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    anulado: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    anulado_en: Mapped[datetime | None] = mapped_column(DateTime)
    anulado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="SET NULL"))
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
