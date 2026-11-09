from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.comun import flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import requiere_admin, verificar_csrf
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.models import ImportFila, ImportLote, Usuario
from app.models.importacion import EstadoFila, EstadoLote
from app.services import importacion as svc
from app.services.comun import paginar

router = APIRouter(prefix="/importar", dependencies=[Depends(requiere_admin)])
ETIQUETAS_ESTADO = {"ok": "Lista", "advertencia": "Con avisos", "retenida": "Retenida", "existente": "Ya existe",
                    "vacia": "Vacía", "importada": "Importada"}


@router.get("")
def inicio(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(requiere_admin)):
    lotes = list(db.scalars(select(ImportLote).order_by(ImportLote.id.desc()).limit(20)))
    return render(request, "importar/inicio.html", usuario, lotes=lotes, seccion="importar")


@router.post("/subir", dependencies=[Depends(verificar_csrf)])
async def subir(request: Request, archivo: UploadFile = File(...), db: Session = Depends(get_db),
                usuario: Usuario = Depends(requiere_admin)):
    contenido = await archivo.read()
    lote, error = intentar(db, lambda: svc.guardar_archivo(db, archivo.filename or "", contenido, usuario))
    if error:
        flash(request, error, "error")
        return RedirectResponse("/importar", 303)
    return RedirectResponse(f"/importar/{lote.id}", 303)


@router.get("/{id_}")
def mapeo(id_: int, request: Request, hoja: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(requiere_admin)):
    lote = o404(db, ImportLote, id_)
    if lote.estado == EstadoLote.ANALIZADO:
        return RedirectResponse(f"/importar/{id_}/revision", 303)
    if lote.estado == EstadoLote.IMPORTADO:
        return RedirectResponse(f"/importar/{id_}/informe", 303)
    try:
        hojas = svc.listar_hojas(lote)
        hoja = hoja if hoja in hojas else (lote.hoja if lote.hoja in hojas else ("verdaderos" if "verdaderos" in hojas else hojas[0]))
        encabezados, muestra, total, sugerido = svc.vista_previa(lote, hoja)
    except ErrorValidacion as exc:
        flash(request, exc.mensaje, "error")
        return RedirectResponse("/importar", 303)
    return render(request, "importar/mapeo.html", usuario, lote=lote, hojas=hojas, hoja=hoja,
                  encabezados=encabezados, muestra=muestra, total=total, sugerido=lote.mapeo or sugerido,
                  campos=svc.CAMPOS, etiquetas=svc.ETIQUETAS, obligatorios=svc.OBLIGATORIOS, seccion="importar")


@router.post("/{id_}/analizar", dependencies=[Depends(verificar_csrf)])
def analizar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(requiere_admin)):
    lote = o404(db, ImportLote, id_)
    mapa = {c: datos.get(f"col_{c}", "") for c in svc.CAMPOS}
    _, error = intentar(db, lambda: svc.analizar(db, lote, datos.get("hoja"), mapa, usuario))
    if error:
        flash(request, error, "error")
        return RedirectResponse(f"/importar/{id_}?hoja={datos.get('hoja', '')}", 303)
    return RedirectResponse(f"/importar/{id_}/revision", 303)


@router.get("/{id_}/revision")
def revision(id_: int, request: Request, estado: str = "", db: Session = Depends(get_db),
             usuario: Usuario = Depends(requiere_admin)):
    lote = o404(db, ImportLote, id_)
    if lote.estado == EstadoLote.CARGADO:
        return RedirectResponse(f"/importar/{id_}", 303)
    stmt = select(ImportFila).where(ImportFila.lote_id == id_).order_by(ImportFila.numero_fila)
    stmt = stmt.where(ImportFila.estado == estado) if estado else stmt.where(ImportFila.estado != EstadoFila.VACIA)
    return render(request, "importar/revision.html", usuario, lote=lote, pagina=paginar(db, stmt, pagina_de(request), 40),
                  estado=estado, rotulos=ETIQUETAS_ESTADO, campos=svc.CAMPOS, etiquetas=svc.ETIQUETAS, seccion="importar")


@router.post("/{id_}/rehacer", dependencies=[Depends(verificar_csrf)])
def rehacer(id_: int, db: Session = Depends(get_db)):
    lote = o404(db, ImportLote, id_)
    if lote.estado == EstadoLote.ANALIZADO:
        lote.estado = EstadoLote.CARGADO
        db.commit()
    return RedirectResponse(f"/importar/{id_}", 303)


@router.post("/{id_}/confirmar", dependencies=[Depends(verificar_csrf)])
def confirmar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
              usuario: Usuario = Depends(requiere_admin)):
    lote = o404(db, ImportLote, id_)
    if datos.get("entiendo") != "1":
        flash(request, "Marque la casilla para confirmar la importación.", "error")
        return RedirectResponse(f"/importar/{id_}/revision", 303)
    try:
        svc.confirmar(db, lote, usuario)
    except ErrorValidacion as exc:
        db.rollback()
        flash(request, exc.mensaje, "error")
        return RedirectResponse(f"/importar/{id_}/revision", 303)
    except Exception:
        db.rollback()
        flash(request, "La importación falló y no se guardó nada. Los datos están como antes.", "error")
        return RedirectResponse(f"/importar/{id_}/revision", 303)
    return RedirectResponse(f"/importar/{id_}/informe", 303)


@router.get("/{id_}/informe")
def informe(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(requiere_admin)):
    lote = o404(db, ImportLote, id_)
    retenidas = svc.filas_para_informe(db, id_, (EstadoFila.RETENIDA,))
    return render(request, "importar/informe.html", usuario, lote=lote, retenidas=retenidas, campos=svc.CAMPOS,
                  etiquetas=svc.ETIQUETAS, seccion="importar")


@router.get("/{id_}/informe.csv")
def informe_csv(id_: int, db: Session = Depends(get_db)):
    lote = o404(db, ImportLote, id_)
    return Response(svc.informe_csv(db, lote), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="informe_importacion_{id_}.csv"'})
