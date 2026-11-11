"""Inventario con libro de movimientos: el stock solo cambia mediante movimientos, y nunca es negativo."""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.dinero import pesos_a_centavos
from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_texto
from app.models import MovimientoInventario, Producto, Usuario
from app.models.constantes import TipoMovimiento
from app.services import auditoria
from app.services.comun import Pagina, aplicar_cambios, contiene, limpiar, paginar, texto_libre


def _centavos(valor, nombre) -> int:
    if valor in (None, ""):
        return 0
    c = pesos_a_centavos(valor)
    if c < 0:
        raise ErrorValidacion(f"{nombre} no puede ser negativo")
    return c


def _entero(valor, nombre, minimo=0) -> int:
    try:
        n = int(str(valor or 0).strip() or 0)
    except ValueError as exc:
        raise ErrorValidacion(f"{nombre} debe ser un número entero") from exc
    if n < minimo:
        raise ErrorValidacion(f"{nombre} no puede ser menor que {minimo}")
    return n


def _campos(db: Session, datos: dict, actual: Producto | None) -> dict:
    codigo = (limpiar(datos.get("codigo")) or "").upper()
    nombre = limpiar(datos.get("nombre"))
    if not codigo or not nombre:
        raise ErrorValidacion("El código y el nombre son obligatorios")
    otro = db.scalar(select(Producto).where(Producto.codigo == codigo))
    if otro and (actual is None or otro.id != actual.id):
        raise ErrorValidacion(f"Ya existe un producto con el código {codigo}")
    return {"codigo": codigo, "nombre": nombre, "categoria": limpiar(datos.get("categoria")),
            "costo_centavos": _centavos(datos.get("costo"), "El costo"),
            "precio_venta_centavos": _centavos(datos.get("precio_venta"), "El precio de venta"),
            "stock_minimo": _entero(datos.get("stock_minimo"), "El stock mínimo"),
            "proveedor": limpiar(datos.get("proveedor")), "ubicacion": limpiar(datos.get("ubicacion")),
            "observaciones": texto_libre(datos.get("observaciones"))}


def mover(db: Session, producto_id: int, tipo: str, cantidad: int, actor: Usuario | None, *, motivo: str | None = None,
          orden_id: int | None = None, costo_unitario_centavos: int | None = None) -> MovimientoInventario:
    """Aplica un movimiento de forma atómica. `cantidad` es positiva; el signo lo da el tipo."""
    if tipo not in TipoMovimiento.TODOS:
        raise ErrorValidacion("Tipo de movimiento inválido")
    if cantidad <= 0:
        raise ErrorValidacion("La cantidad debe ser mayor que cero")
    delta = cantidad if tipo in TipoMovimiento.SUMAN else -cantidad
    p = db.get(Producto, producto_id)
    if p is None:
        raise ErrorValidacion("El producto no existe")
    # UPDATE condicional: si dos usuarios consumen a la vez, el stock no queda negativo.
    res = db.execute(update(Producto).where(Producto.id == producto_id, Producto.stock + delta >= 0)
                     .values(stock=Producto.stock + delta))
    if res.rowcount == 0:
        raise ErrorValidacion(f"Stock insuficiente de «{p.nombre}»: hay {p.stock} y se piden {cantidad}")
    db.refresh(p)
    mov = MovimientoInventario(producto_id=producto_id, tipo=tipo, cantidad=delta, stock_resultante=p.stock,
                               costo_unitario_centavos=costo_unitario_centavos, orden_id=orden_id,
                               motivo=texto_libre(motivo), usuario_id=actor.id if actor else None)
    db.add(mov)
    db.flush()
    return mov


def crear(db: Session, datos: dict, actor: Usuario) -> Producto:
    p = Producto(**_campos(db, datos, None))
    db.add(p)
    db.flush()
    inicial = _entero(datos.get("stock_inicial"), "El stock inicial")
    if inicial:
        mover(db, p.id, TipoMovimiento.ENTRADA, inicial, actor, motivo="Stock inicial",
              costo_unitario_centavos=p.costo_centavos)
    auditoria.registrar(db, accion="producto.crear", usuario=actor, entidad_tipo="producto", entidad_id=p.id,
                        detalle={"codigo": p.codigo})
    return p


def actualizar(db: Session, p: Producto, datos: dict, actor: Usuario) -> Producto:
    nuevos = _campos(db, datos, p)
    nuevos["activo"] = datos.get("activo") in ("1", "on", True)
    diff = aplicar_cambios(p, nuevos)       # el stock NO se edita acá: solo con movimientos
    if diff:
        auditoria.registrar(db, accion="producto.editar", usuario=actor, entidad_tipo="producto", entidad_id=p.id, detalle=diff)
    return p


def registrar_movimiento(db: Session, p: Producto, datos: dict, actor: Usuario) -> MovimientoInventario:
    """Entradas y ajustes manuales (el consumo en órdenes se hace desde la orden)."""
    tipo = datos.get("tipo")
    if tipo not in (TipoMovimiento.ENTRADA, TipoMovimiento.AJUSTE_POSITIVO, TipoMovimiento.AJUSTE_NEGATIVO):
        raise ErrorValidacion("Elija el tipo de movimiento")
    cantidad = _entero(datos.get("cantidad"), "La cantidad", 1)
    motivo = limpiar(datos.get("motivo"))
    if tipo != TipoMovimiento.ENTRADA and not motivo:
        raise ErrorValidacion("Un ajuste de stock necesita un motivo")
    costo = None
    if tipo == TipoMovimiento.ENTRADA and limpiar(datos.get("costo")):
        costo = _centavos(datos.get("costo"), "El costo")
    mov = mover(db, p.id, tipo, cantidad, actor, motivo=motivo or "Compra / ingreso de mercadería",
                costo_unitario_centavos=costo)
    if costo is not None:
        p.costo_centavos = costo        # último costo de compra
    auditoria.registrar(db, accion="inventario.movimiento", usuario=actor, entidad_tipo="producto", entidad_id=p.id,
                        detalle={"tipo": tipo, "cantidad": mov.cantidad, "stock": mov.stock_resultante})
    return mov


def listar(db: Session, q: str | None = None, categoria: str | None = None, bajo_stock: bool = False,
           solo_activos: bool = True, pagina: int = 1) -> Pagina:
    stmt = select(Producto).order_by(Producto.nombre)
    if q and q.strip():
        t = normalizar_texto(q)
        stmt = stmt.where(Producto.codigo.like(f"%{q.strip().upper()}%") | Producto.nombre.like(f"%{q.strip()}%")
                          | Producto.proveedor.like(f"%{q.strip()}%"))
    if categoria:
        stmt = stmt.where(Producto.categoria == categoria)
    if bajo_stock:
        stmt = stmt.where(Producto.stock <= Producto.stock_minimo)
    if solo_activos:
        stmt = stmt.where(Producto.activo.is_(True))
    return paginar(db, stmt, pagina)


def categorias(db: Session) -> list[str]:
    return [c for c in db.scalars(select(Producto.categoria).where(Producto.categoria.is_not(None)).distinct()
                                  .order_by(Producto.categoria))]


def movimientos(db: Session, producto_id: int, limite: int = 100) -> list[MovimientoInventario]:
    return list(db.scalars(select(MovimientoInventario).where(MovimientoInventario.producto_id == producto_id)
                           .order_by(MovimientoInventario.id.desc()).limit(limite)))


def cuantos_bajo_minimo(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Producto)
                     .where(Producto.activo.is_(True), Producto.stock <= Producto.stock_minimo)) or 0


def stock_segun_movimientos(db: Session, producto_id: int) -> int:
    """Control de integridad: debe coincidir siempre con producto.stock."""
    return db.scalar(select(func.coalesce(func.sum(MovimientoInventario.cantidad), 0))
                     .where(MovimientoInventario.producto_id == producto_id)) or 0
