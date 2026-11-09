from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import flash, form_datos, intentar, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Usuario
from app.models.constantes import EstadoAlerta
from app.services import alertas as svc

router = APIRouter(prefix="/revision", dependencies=[Depends(usuario_actual)])


@router.get("")
def lista(request: Request, estado: str = EstadoAlerta.ABIERTA, tipo: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, estado or None, tipo or None, pagina_de(request))
    return render(request, "revision/lista.html", usuario, pagina=pagina, estado=estado, tipo=tipo,
                  rotulos=svc.ROTULOS, seccion="revision", estados=EstadoAlerta.TODOS)


@router.post("/{id_}", dependencies=[Depends(verificar_csrf)])
def resolver(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    _, error = intentar(db, lambda: svc.resolver(db, id_, estado=datos.get("estado", ""),
                                                 nota=datos.get("nota"), actor=usuario))
    flash(request, error or "Alerta cerrada.", "error" if error else "ok")
    return RedirectResponse(request.headers.get("referer") or "/revision", 303)
