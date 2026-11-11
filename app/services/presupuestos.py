"""Presupuestos: renglones, descuentos, bonificaciones e IVA (precio final o neto + IVA, configurable)."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import cargar_settings
from app.core.dinero import calcular_iva_desde_neto, desglosar_iva_desde_total, pesos_a_centavos, porcentaje_a_bp
from app.core.errores import ErrorValidacion
from app.models import Entidad, OrdenTrabajo, Pago, Presupuesto, PresupuestoItem, Usuario
from app.models.constantes import EstadoPresupuesto, ModoPrecio
from app.services import adjuntos, auditoria, items as svc_items
from app.services.comun import Pagina, fecha_o_none, limpiar, paginar, texto_libre
from app.services.secuencias import siguiente_numero_presupuesto


def calcular_totales(subtotal: int, modo: str, alicuota_bp: int, descuento: int, bonificacion: int,
                     estricto: bool = True) -> dict:
    """Función pura. Descuentos y bonificaciones se restan antes de calcular el IVA.
      final              -> total = base; sin desglose de IVA (neto/iva = None)
      final_discriminado -> total = base; se informa el IVA contenido
      neto_mas_iva       -> neto = base; total = neto + IVA"""
    base = subtotal - descuento - bonificacion
    if base < 0:
        if estricto:
            raise ErrorValidacion("Los descuentos y bonificaciones superan el subtotal")
        base = 0        # borrador en edición (p. ej. aún sin renglones): se valida al enviar o aprobar
    if modo == ModoPrecio.NETO_MAS_IVA:
        d = calcular_iva_desde_neto(base, alicuota_bp)
        return {"subtotal": subtotal, "neto": d.neto, "iva": d.iva, "total": d.total}
    if modo == ModoPrecio.FINAL_DISCRIMINADO:
        d = desglosar_iva_desde_total(base, alicuota_bp)
        return {"subtotal": subtotal, "neto": d.neto, "iva": d.iva, "total": d.total}
    return {"subtotal": subtotal, "neto": None, "iva": None, "total": base}


def recalcular(db: Session, p: Presupuesto) -> Presupuesto:
    db.flush()
    db.refresh(p)
    subtotal = sum(i.subtotal_centavos for i in p.items)
    t = calcular_totales(subtotal, p.modo_precio, p.alicuota_bp, p.descuento_centavos, p.bonificacion_centavos,
                         estricto=False)
    p.subtotal_centavos, p.neto_centavos, p.iva_centavos, p.total_centavos = t["subtotal"], t["neto"], t["iva"], t["total"]
    db.flush()
    return p


def _centavos(valor, nombre) -> int:
    if valor in (None, ""):
        return 0
    c = pesos_a_centavos(valor)
    if c < 0:
        raise ErrorValidacion(f"{nombre} no puede ser negativo")
    return c


def _cabecera(datos: dict, actual: Presupuesto | None) -> dict:
    cfg = cargar_settings()
    modo = datos.get("modo_precio") or (actual.modo_precio if actual else cfg["iva_modo_defecto"])
    if modo not in ModoPrecio.TODOS:
        raise ErrorValidacion("Modo de precio inválido")
    bruto = datos.get("alicuota")
    if limpiar(bruto):
        alicuota = porcentaje_a_bp(bruto)
    else:
        alicuota = actual.alicuota_bp if actual else int(cfg["iva_alicuota_bp_defecto"])
    forma = limpiar(datos.get("forma_pago"))
    return {"modo_precio": modo, "alicuota_bp": alicuota,
            "descuento_centavos": _centavos(datos.get("descuento"), "El descuento"),
            "bonificacion_centavos": _centavos(datos.get("bonificacion"), "La bonificación"),
            "forma_pago": forma, "observaciones": texto_libre(datos.get("observaciones")),
            "validez_hasta": fecha_o_none(datos.get("validez_hasta"))}


def crear(db: Session, datos: dict, actor: Usuario) -> Presupuesto:
    entidad = db.get(Entidad, int(datos.get("entidad_id") or 0))
    if entidad is None:
        raise ErrorValidacion("Elija el cliente")
    campos = _cabecera(datos, None)
    if campos["validez_hasta"] is None:
        campos["validez_hasta"] = date.today() + timedelta(days=15)
    p = Presupuesto(numero=siguiente_numero_presupuesto(db), entidad_id=entidad.id, creado_por_id=actor.id, **campos)
    if datos.get("orden_id"):
        _vincular(db, p, int(datos["orden_id"]))
    db.add(p)
    db.flush()
    recalcular(db, p)
    auditoria.registrar(db, accion="presupuesto.crear", usuario=actor, entidad_tipo="presupuesto", entidad_id=p.id,
                        detalle={"numero": p.numero})
    return p


def _vincular(db: Session, p: Presupuesto, orden_id: int) -> None:
    orden = db.get(OrdenTrabajo, orden_id)
    if orden is None:
        raise ErrorValidacion("La orden no existe")
    if orden.entidad_id != p.entidad_id:
        raise ErrorValidacion("La orden pertenece a otro cliente")
    p.orden_id = orden.id


def _editable(p: Presupuesto) -> None:
    if p.estado not in EstadoPresupuesto.EDITABLES:
        raise ErrorValidacion(f"El presupuesto está {p.estado}: ya no se puede modificar")


def actualizar(db: Session, p: Presupuesto, datos: dict, actor: Usuario) -> Presupuesto:
    _editable(p)
    for k, v in _cabecera(datos, p).items():
        setattr(p, k, v)
    recalcular(db, p)
    auditoria.registrar(db, accion="presupuesto.editar", usuario=actor, entidad_tipo="presupuesto", entidad_id=p.id)
    return p


def agregar_item(db: Session, p: Presupuesto, datos: dict, actor: Usuario) -> PresupuestoItem:
    _editable(p)
    item = PresupuestoItem(presupuesto_id=p.id, **svc_items.resolver(db, datos))
    db.add(item)
    recalcular(db, p)
    return item


def quitar_item(db: Session, p: Presupuesto, item_id: int, actor: Usuario) -> None:
    _editable(p)
    item = db.get(PresupuestoItem, item_id)
    if item is None or item.presupuesto_id != p.id:
        raise ErrorValidacion("El renglón no existe")
    db.delete(item)
    recalcular(db, p)


_TRANSICIONES = {
    EstadoPresupuesto.BORRADOR: (EstadoPresupuesto.ENVIADO, EstadoPresupuesto.APROBADO, EstadoPresupuesto.RECHAZADO),
    EstadoPresupuesto.ENVIADO: (EstadoPresupuesto.BORRADOR, EstadoPresupuesto.APROBADO, EstadoPresupuesto.RECHAZADO),
}


def cambiar_estado(db: Session, p: Presupuesto, nuevo: str, actor: Usuario) -> Presupuesto:
    if nuevo not in EstadoPresupuesto.TODOS:
        raise ErrorValidacion("Estado inválido")
    if nuevo == p.estado:
        raise ErrorValidacion("El presupuesto ya está en ese estado")
    if p.estado in (EstadoPresupuesto.APROBADO, EstadoPresupuesto.RECHAZADO):
        if not actor.es_admin or nuevo != EstadoPresupuesto.BORRADOR:
            raise ErrorValidacion("Un presupuesto aprobado o rechazado solo puede reabrirse un administrador (a borrador)")
    elif nuevo not in _TRANSICIONES[p.estado]:
        raise ErrorValidacion("Cambio de estado no permitido")
    if nuevo in (EstadoPresupuesto.ENVIADO, EstadoPresupuesto.APROBADO):
        if not p.items:
            raise ErrorValidacion("El presupuesto no tiene renglones")
        if p.descuento_centavos + p.bonificacion_centavos > p.subtotal_centavos:
            raise ErrorValidacion("Los descuentos y bonificaciones superan el subtotal: corríjalos antes de continuar")
    anterior, p.estado = p.estado, nuevo
    auditoria.registrar(db, accion="presupuesto.estado", usuario=actor, entidad_tipo="presupuesto", entidad_id=p.id,
                        detalle={"antes": anterior, "despues": nuevo})
    return p


def vincular_a_orden(db: Session, p: Presupuesto, orden_id: int, actor: Usuario) -> Presupuesto:
    _vincular(db, p, orden_id)
    auditoria.registrar(db, accion="presupuesto.vincular", usuario=actor, entidad_tipo="presupuesto", entidad_id=p.id,
                        detalle={"orden_id": orden_id})
    return p


def listar(db: Session, q: str | None = None, estado: str | None = None, entidad_id: int | None = None,
           pagina: int = 1) -> Pagina:
    stmt = select(Presupuesto).join(Entidad, Entidad.id == Presupuesto.entidad_id).order_by(Presupuesto.id.desc())
    if q and q.strip():
        from app.core.texto import normalizar_texto
        from app.services.comun import filtro_palabras
        f = filtro_palabras(Entidad.nombre_normalizado, q)
        stmt = stmt.where(Presupuesto.numero.like(f"%{q.strip().upper()}%") | (f if f is not None else False))
    if estado:
        stmt = stmt.where(Presupuesto.estado == estado)
    if entidad_id:
        stmt = stmt.where(Presupuesto.entidad_id == entidad_id)
    return paginar(db, stmt, pagina)


def resumen_eliminacion(db: Session, p: Presupuesto) -> dict:
    activos = list(db.scalars(select(Pago).where(Pago.presupuesto_id == p.id, Pago.anulado.is_(False))))
    r = {"renglones": len(p.items), "total": p.total_centavos, "estado": p.estado,
         "orden": p.orden.numero if p.orden else None, "pagos_vigentes": len(activos),
         "monto_vigente": sum(x.monto_centavos for x in activos),
         "pagos_anulados": db.scalar(select(func.count()).select_from(Pago)
                                     .where(Pago.presupuesto_id == p.id, Pago.anulado.is_(True))) or 0,
         "adjuntos": len(adjuntos.listar(db, "presupuesto", p.id)), "bloqueos": []}
    if activos:
        from app.core.dinero import formatear_pesos
        r["bloqueos"].append(f"El presupuesto tiene {len(activos)} seña(s)/pago(s) vigente(s) por "
                             f"{formatear_pesos(r['monto_vigente'])}. Eliminarlo borraría plata cobrada: primero anúlelos.")
    return r


def eliminar(db: Session, p: Presupuesto, actor: Usuario) -> list:
    """Elimina DEFINITIVAMENTE un presupuesto (solo administradores). Los renglones ya cargados en una orden
    no se tocan. Devuelve los archivos a borrar del disco una vez confirmada la transacción."""
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede eliminar presupuestos")
    resumen = resumen_eliminacion(db, p)
    if resumen["bloqueos"]:
        raise ErrorValidacion(" ".join(resumen["bloqueos"]))
    pid = p.id
    copia = {"numero": p.numero, "estado": p.estado, "cliente": p.entidad.nombre_completo, "total_centavos": p.total_centavos,
             "modo_precio": p.modo_precio, "orden": resumen["orden"],
             "renglones": [{"descripcion": i.descripcion, "cantidad": i.cantidad, "precio_centavos": i.precio_unitario_centavos}
                           for i in p.items], "resumen": {k: v for k, v in resumen.items() if k != "bloqueos"}}
    db.execute(delete(Pago).where(Pago.presupuesto_id == pid, Pago.anulado.is_(True)))
    archivos = adjuntos.eliminar_todos(db, "presupuesto", pid)
    db.execute(delete(PresupuestoItem).where(PresupuestoItem.presupuesto_id == pid))
    db.expire(p)
    db.delete(p)
    db.flush()
    auditoria.registrar(db, accion="presupuesto.eliminar", usuario=actor, entidad_tipo="presupuesto", entidad_id=pid, detalle=copia)
    return archivos
