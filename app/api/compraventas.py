from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, flash, form_datos, intentar, o404, opciones, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import TransaccionEquipo, Usuario
from app.models.constantes import EstadoTransaccion, FormaPago, TipoTransaccion
from app.services import adjuntos, propiedad, transacciones as svc

router = APIRouter(prefix="/compraventas", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]
ROTULOS = {"venta_sermar": "Venta de SERMAR a un cliente", "compra_sermar": "Compra de SERMAR a un cliente",
           "entre_taxistas": "Venta entre dos taxistas", "intermediacion": "Intermediación de SERMAR (con comisión)"}


def _form(db):
    # SERMAR se ofrece como parte (comprador/vendedor); los clientes, además.
    return dict(**opciones(db), sermar=propiedad.entidad_propia(db), tipos=ROTULOS, formas=FormaPago.TODOS)


@router.get("")
def lista(request: Request, estado: str = "", tipo: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    return render(request, "compraventas/lista.html", usuario, pagina=svc.listar(db, estado or None, tipo or None, None, pagina_de(request)),
                  estado=estado, tipo=tipo, seccion="compraventas", estados=EstadoTransaccion.TODOS, rotulos=ROTULOS)


@router.get("/nueva")
def nueva(request: Request, equipo_id: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    datos = {"equipo_id": equipo_id}
    if equipo_id.isdigit():
        d = propiedad.vigente(db, int(equipo_id))
        if d:
            datos["vendedor_id"] = d.entidad_id
    return render(request, "compraventas/form.html", usuario, datos=datos, error=None, seccion="compraventas", **_form(db))


@router.post("/nueva", dependencies=CSRF)
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    tx, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "compraventas/form.html", usuario, 422, datos=datos, error=error, seccion="compraventas", **_form(db))
    flash(request, "Operación registrada." + (" Propiedad actualizada." if tx.estado == "concretada" else " Queda pendiente de concretar."))
    return RedirectResponse(f"/compraventas/{tx.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    tx = o404(db, TransaccionEquipo, id_)
    return render(request, "compraventas/detalle.html", usuario, tx=tx, seccion="compraventas", rotulos=ROTULOS,
                  adjuntos=adjuntos.listar(db, "transaccion", id_))


@router.post("/{id_}/concretar", dependencies=CSRF)
def concretar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    tx = o404(db, TransaccionEquipo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.concretar(db, tx, usuario), "Operación concretada: la propiedad del taxímetro cambió.", f"/compraventas/{id_}")
    return r


@router.post("/{id_}/anular", dependencies=CSRF)
def anular(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    tx = o404(db, TransaccionEquipo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.anular(db, tx, usuario), "Operación anulada.", f"/compraventas/{id_}")
    return r
