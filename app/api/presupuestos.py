from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, opciones, pagina_de, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.core.config import cargar_settings
from app.core.db import get_db
from app.models import OrdenTrabajo, Presupuesto, Usuario
from app.models.constantes import EstadoPresupuesto, FormaPago, ModoPrecio, TipoPago
from app.services import adjuntos, pagos, presupuestos as svc

router = APIRouter(prefix="/presupuestos", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]
ROTULOS_MODO = {"final": "Precio final (sin desglosar IVA)", "final_discriminado": "Precio final con IVA discriminado",
                "neto_mas_iva": "Precio neto + IVA"}


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, pagina=pagina_de(request))
    plantilla = "presupuestos/_tabla.html" if es_htmx(request) else "presupuestos/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, seccion="presupuestos",
                  estados=EstadoPresupuesto.TODOS)


@router.get("/nuevo")
def nuevo(request: Request, entidad_id: str = "", orden_id: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    cfg = cargar_settings()
    datos = {"entidad_id": entidad_id, "orden_id": orden_id, "modo_precio": cfg["iva_modo_defecto"],
             "alicuota": f"{cfg['iva_alicuota_bp_defecto'] / 100:g}".replace(".", ",")}
    return render(request, "presupuestos/form.html", usuario, datos=datos, error=None, seccion="presupuestos",
                  modos=ROTULOS_MODO, **opciones(db))


@router.post("/nuevo", dependencies=CSRF)
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    p, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "presupuestos/form.html", usuario, 422, datos=datos, error=error,
                      seccion="presupuestos", modos=ROTULOS_MODO, **opciones(db))
    flash(request, f"Presupuesto {p.numero} creado. Agregue los renglones.")
    return RedirectResponse(f"/presupuestos/{p.id}", 303)


def _contexto(db, p):
    return dict(p=p, seccion="presupuestos", saldo=pagos.saldo_presupuesto(db, p), pagos=pagos.pagos_de_presupuesto(db, p.id),
                modos=ROTULOS_MODO, formas=FormaPago.TODOS, tipos_pago=TipoPago.TODOS, estados=EstadoPresupuesto.TODOS,
                adjuntos=adjuntos.listar(db, "presupuesto", p.id), alicuota_texto=f"{p.alicuota_bp / 100:g}".replace(".", ","),
                ordenes=list(db.scalars(select(OrdenTrabajo).where(OrdenTrabajo.entidad_id == p.entidad_id)
                                        .order_by(OrdenTrabajo.id.desc()))))


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    return render(request, "presupuestos/detalle.html", usuario, **_contexto(db, p), **opciones(db))


@router.get("/{id_}/imprimir")
def imprimir(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    return render(request, "presupuestos/imprimir.html", usuario, **_contexto(db, p))


@router.post("/{id_}/editar", dependencies=CSRF)
def editar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.actualizar(db, p, datos, usuario), "Presupuesto actualizado.", f"/presupuestos/{id_}")
    return r


@router.post("/{id_}/estado", dependencies=CSRF)
def estado(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.cambiar_estado(db, p, datos.get("estado", ""), usuario),
                     "Estado actualizado.", f"/presupuestos/{id_}")
    return r


@router.post("/{id_}/items", dependencies=CSRF)
def agregar_item(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                 usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.agregar_item(db, p, datos, usuario), "Renglón agregado.", f"/presupuestos/{id_}")
    return r


@router.post("/{id_}/items/{item_id}/quitar", dependencies=CSRF)
def quitar_item(id_: int, item_id: int, request: Request, db: Session = Depends(get_db),
                usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.quitar_item(db, p, item_id, usuario), "Renglón quitado.", f"/presupuestos/{id_}")
    return r


@router.post("/{id_}/vincular", dependencies=CSRF)
def vincular(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Presupuesto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.vincular_a_orden(db, p, int(datos.get("orden_id") or 0), usuario),
                     "Presupuesto vinculado a la orden.", f"/presupuestos/{id_}")
    return r


@router.get("/{id_}/eliminar")
def eliminar_confirmar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(requiere_admin)):
    p = o404(db, Presupuesto, id_)
    return render(request, "presupuestos/eliminar.html", usuario, p=p, r=svc.resumen_eliminacion(db, p), seccion="presupuestos")


@router.post("/{id_}/eliminar", dependencies=CSRF)
def eliminar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(requiere_admin)):
    p = o404(db, Presupuesto, id_)
    numero = p.numero
    archivos, error = intentar(db, lambda: svc.eliminar(db, p, usuario))
    if error:
        flash(request, error, "error")
        return RedirectResponse(f"/presupuestos/{id_}/eliminar", 303)
    adjuntos.borrar_archivos(archivos)
    flash(request, f"El presupuesto {numero} se eliminó definitivamente.")
    return RedirectResponse("/presupuestos", 303)
