"""Certificados de precintado. Rutas finas: la lógica está en app/services/certificados_precinto.py.
Todo exige sesión (incluido el PDF: tiene datos personales). Anular: solo administradores."""
from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.comun import flash, form_datos, intentar, o404, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.api.tarifadas import CAMPOS_VISIBLES
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.models import Asignacion, CertificadoPrecinto, Precinto, Usuario
from app.models.certificado_precinto import MotivoPrecintado
from app.services import asignaciones, licencias, precintos
from app.services import certificados_precinto as svc

router = APIRouter(prefix="/precintados", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]
PARAMETROS = ("licencia_numero", "unidad", "motivo", "reemplaza")


@router.get("")
def lista(request: Request, q: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return render(request, "precintados/lista.html", usuario, seccion="precintados", q=q,
                  certificados=svc.historial(db, q), motivos=MotivoPrecintado.NOMBRES)


@router.get("/nuevo")
def nuevo(request: Request, licencia_numero: str = "", unidad: str = "", motivo: str = "", reemplaza: str = "",
          equipo_id: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    """Paso a paso, sin JavaScript: licencia -> unidad -> motivo -> datos y confirmación. También: reemplazo de un
    certificado anulado (reemplaza=id) y entrada desde la ficha del taxímetro (equipo_id=id)."""
    ctx = {"licencia_numero": licencia_numero, "motivo": motivo if motivo in MotivoPrecintado.TODOS else "",
           "motivos": MotivoPrecintado.NOMBRES, "licencia": None, "unidades": [], "asig": None, "error": None,
           "parecidos": [], "anulado": None, "precinto": None, "vigente": None, "instalacion": None, "avisos": [],
           "datos": {}}
    if svc._id(equipo_id) and not unidad:                     # desde la ficha del taxímetro
        asig = db.scalar(select(Asignacion).where(Asignacion.equipo_id == svc._id(equipo_id),
                                                  Asignacion.fecha_fin.is_(None)))
        if asig:
            unidad, ctx["licencia_numero"] = str(asig.id), asig.licencia.numero
        else:
            ctx["error"] = "Ese taxímetro no está instalado en ninguna licencia: no se puede emitir el certificado."
    try:
        if svc._id(reemplaza):
            anulado = o404(db, CertificadoPrecinto, svc._id(reemplaza))
            ctx.update(anulado=anulado, motivo=anulado.motivo, precinto=svc.precinto_para_reemplazo(db, anulado))
            if ctx["precinto"] is None:
                raise ErrorValidacion(f"El certificado {anulado.numero} ya no se puede reemplazar.")
            ctx["asig"] = svc._unidad_del_equipo(db, anulado.licencia_id, anulado.equipo_id)
        elif ctx["licencia_numero"]:
            ctx["licencia"] = licencias.buscar_por_numero(db, ctx["licencia_numero"])
            if ctx["licencia"] is None:
                ctx["parecidos"] = licencias.numeros_parecidos(db, ctx["licencia_numero"])
                raise ErrorValidacion(f"No existe la licencia {ctx['licencia_numero']}.")
            ctx["unidades"] = [a for a in asignaciones.unidades_vigentes(db, ctx["licencia"].id) if a.equipo_id]
            if not ctx["unidades"]:
                raise ErrorValidacion("La licencia no tiene ningún taxímetro instalado.")
            if len(ctx["unidades"]) == 1 and not unidad:
                unidad = str(ctx["unidades"][0].id)
            if unidad:
                asig = svc.unidad(db, unidad)
                if asig.licencia_id != ctx["licencia"].id:
                    raise ErrorValidacion("Esa unidad no pertenece a la licencia indicada.")
                ctx["asig"] = asig
        if ctx["asig"]:
            asig = ctx["asig"]
            ctx["vigente"] = precintos.vigente(db, asig.equipo_id)
            ctx["instalacion"] = svc.precinto_de_instalacion(db, asig)
            if ctx["motivo"]:
                ctx["datos"] = svc.datos_de_unidad(db, asig, ctx["motivo"])
                if ctx["motivo"] == MotivoPrecintado.ROTURA and not ctx["anulado"]:
                    ctx["avisos"] = svc.aviso_tarifadas(db, asig.equipo_id)
    except ErrorValidacion as error:
        ctx["error"] = error.mensaje
    return render(request, "precintados/nuevo.html", usuario, seccion="precintados", **ctx)


@router.post("/nuevo", dependencies=CSRF)
def emitir(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    cert, error = intentar(db, lambda: svc.emitir(db, datos, usuario))
    if error:
        flash(request, error, "error")
        volver = {k: datos[k] for k in PARAMETROS if datos.get(k)}
        return RedirectResponse("/precintados/nuevo" + (f"?{urlencode(volver)}" if volver else ""), 303)
    flash(request, f"Certificado {cert.numero} emitido.", "ok")
    return RedirectResponse(f"/precintados/{cert.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    cert = o404(db, CertificadoPrecinto, id_)
    vigente = precintos.vigente(db, cert.equipo_id)
    return render(request, "precintados/detalle.html", usuario, seccion="precintados", cert=cert,
                  campos=CAMPOS_VISIBLES, reemplazo=svc.reemplazo_de(db, cert),
                  puede_reemplazar=svc.precinto_para_reemplazo(db, cert) is not None,
                  precinto_vigente=vigente is not None and vigente.id == cert.precinto_id,
                  correccion=db.get(Precinto, cert.precinto_correccion_id)
                  if cert.precinto_correccion_id else None,
                  avisos=svc.aviso_tarifadas(db, cert.equipo_id) if not cert.anulado and usuario.es_admin else [])


@router.get("/{id_}/pdf")
def pdf(id_: int, descargar: str = "", db: Session = Depends(get_db)):
    """Devuelve el PDF guardado al emitirlo (nunca se regenera)."""
    cert = o404(db, CertificadoPrecinto, id_)
    modo = "attachment" if descargar == "1" else "inline"
    return Response(cert.pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'{modo}; filename="{svc.nombre_archivo(cert)}"',
                             "Cache-Control": "private, no-store"})


@router.post("/{id_}/anular", dependencies=CSRF)
def anular(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(requiere_admin)):
    cert = o404(db, CertificadoPrecinto, id_)
    _, error = intentar(db, lambda: svc.anular(db, cert, datos, usuario))
    flash(request, error or f"Certificado {cert.numero} anulado. Queda en el historial.", "error" if error else "ok")
    return RedirectResponse(f"/precintados/{id_}", 303)
