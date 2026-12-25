from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, flash, form_datos, o404, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.models import Adjunto, Pago, Usuario
from app.services import adjuntos, pagos

router = APIRouter(dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


@router.get("/cobranzas")
def cobranzas(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "cobranzas.html", usuario, filas=pagos.pendientes(db), clientes=pagos.deuda_por_cliente(db),
                  seccion="cobranzas")


@router.post("/pagos", dependencies=CSRF)
def registrar(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
              usuario: Usuario = Depends(usuario_actual)):
    orden_id, pres_id = datos.get("orden_id") or None, datos.get("presupuesto_id") or None
    destino = f"/ordenes/{orden_id}" if orden_id else f"/presupuestos/{pres_id}" if pres_id else "/cobranzas"
    r, *_ = ejecutar(request, db, lambda: pagos.registrar(
        db, orden_id=int(orden_id) if orden_id else None, presupuesto_id=int(pres_id) if pres_id else None,
        monto=datos.get("monto"), fecha=datos.get("fecha"), forma_pago=datos.get("forma_pago"), tipo=datos.get("tipo") or None,
        observaciones=datos.get("observaciones"), actor=usuario), "Pago registrado.", destino)
    return r


@router.post("/pagos/{id_}/anular", dependencies=CSRF)
def anular(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(requiere_admin)):
    pago = o404(db, Pago, id_)
    destino = f"/ordenes/{pago.orden_id}" if pago.orden_id else f"/presupuestos/{pago.presupuesto_id}"
    r, *_ = ejecutar(request, db, lambda: pagos.anular(db, pago, datos.get("motivo"), usuario), "Pago anulado.", destino)
    return r


# ---------------------------------------------------------------- adjuntos (fotos y documentos)
_VOLVER = {"orden": "/ordenes/", "equipo": "/equipos/", "vehiculo": "/vehiculos/", "transaccion": "/compraventas/",
           "cliente": "/clientes/", "presupuesto": "/presupuestos/"}


def _volver(tipo: str, id_: int) -> str:
    # en la orden, los archivos están dentro de «Más opciones»: se vuelve con ese bloque abierto
    return _VOLVER.get(tipo, "/") + str(id_) + ("?mas=1" if tipo == "orden" else "")


@router.post("/adjuntos/nuevo/{tipo}/{id_}", dependencies=CSRF)
async def subir(tipo: str, id_: int, request: Request, db: Session = Depends(get_db),
                usuario: Usuario = Depends(usuario_actual)):
    form = await request.form()
    archivo, destino = form.get("archivo"), _volver(tipo, id_)
    if archivo is None or not hasattr(archivo, "read"):
        flash(request, "Elija un archivo.", "error")
        return RedirectResponse(destino, 303)
    contenido = await archivo.read()
    r, *_ = ejecutar(request, db, lambda: adjuntos.guardar(db, tipo, id_, archivo.filename or "", contenido, usuario,
                                                           form.get("categoria"), form.get("descripcion")),
                     "Archivo adjuntado.", destino)
    return r


@router.get("/adjuntos/{id_}/archivo")
def archivo(id_: int, db: Session = Depends(get_db)):
    adj = o404(db, Adjunto, id_)
    ruta = adjuntos.ruta_absoluta(adj)
    if not ruta.is_file():
        from fastapi import HTTPException
        raise HTTPException(404, "El archivo ya no está en el disco")
    return FileResponse(ruta, media_type=adj.mime_type or "application/octet-stream", filename=adj.nombre_original,
                        content_disposition_type="inline")


@router.post("/adjuntos/{id_}/eliminar", dependencies=CSRF)
def eliminar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    adj = o404(db, Adjunto, id_)
    destino = _volver(adj.entidad_tipo, adj.entidad_id)
    r, *_ = ejecutar(request, db, lambda: adjuntos.eliminar(db, adj, usuario), "Archivo eliminado.", destino)
    return r
