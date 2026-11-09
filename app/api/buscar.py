from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.comun import render
from app.api.deps import usuario_actual
from app.core.db import get_db
from app.models import Usuario
from app.services import busqueda

router = APIRouter(prefix="/buscar", dependencies=[Depends(usuario_actual)])


@router.get("")
def completa(request: Request, q: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "buscar/resultados.html", usuario, r=busqueda.buscar(db, q, limite=50), q=q, seccion="")


@router.get("/rapida")
def rapida(request: Request, q: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "buscar/_rapida.html", usuario, r=busqueda.buscar(db, q, limite=5), q=q)
