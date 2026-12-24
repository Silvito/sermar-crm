"""Panel interno de Recepciones (exige sesión). Rutas finas: la lógica está en app/services/recepciones.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.models import Recepcion, Usuario
from app.models.constantes import EstadoRecepcion, TipoOrden
from app.services import qr, recepciones as svc, servicio_recepcion, tailscale
from app.services.telefonos import telefono_de

router = APIRouter(prefix="/recepciones", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    estado = estado if estado in EstadoRecepcion.TODOS else ""
    pagina = svc.listar(db, q, estado or None, pagina=pagina_de(request))
    plantilla = "recepciones/_tabla.html" if es_htmx(request) else "recepciones/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, seccion="recepciones",
                  estados=EstadoRecepcion.ETIQUETAS, abiertas=svc.contar_abiertas(db),
                  habilitada=servicio_recepcion.habilitada(db))


# ---------------------------------------------------------------- habilitación y estado del servicio

def _pagina_servicio(request: Request, db: Session, usuario: Usuario, verificacion: dict | None = None):
    return render(request, "recepciones/servicio.html", usuario, seccion="recepciones",
                  habilitada=servicio_recepcion.habilitada(db), cambio=servicio_recepcion.ultimo_cambio(db),
                  procesos=servicio_recepcion.estado_procesos(), tailscale_instalado=tailscale.instalado(),
                  verificacion=verificacion)


@router.get("/servicio")
def servicio(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    """Dos controles independientes: la habilitación (acá, administradores) y los procesos (archivos .bat). No
    ejecuta Tailscale: muestra lo que verificó el supervisor."""
    return _pagina_servicio(request, db, usuario)


@router.post("/direccion", dependencies=CSRF)
def verificar_direccion(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                        usuario: Usuario = Depends(requiere_admin)):
    """Consulta a Tailscale el nombre de esta PC. Un cambio de identidad se muestra y se confirma aparte."""
    try:
        # El servicio guarda el nombre y confirma su registro; si algo falla, vuelve al nombre anterior.
        r = servicio_recepcion.verificar_direccion(db, usuario, reemplazar=datos.get("reemplazar") or None)
    except ErrorValidacion as error:
        db.rollback()
        flash(request, error.mensaje, "error")
        return RedirectResponse("/recepciones/servicio", 303)
    except SQLAlchemyError:
        db.rollback()
        flash(request, "No se pudo registrar el cambio (la base está ocupada o dio un error). Vuelva a intentar.",
              "error")
        return RedirectResponse("/recepciones/servicio", 303)
    if r["resultado"] == "cambio":
        return _pagina_servicio(request, db, usuario, verificacion=r)
    textos = {"coincide": "Verificado: la dirección guardada corresponde a esta PC en Tailscale.",
              "guardada": "Dirección pública verificada con Tailscale y guardada.",
              "reemplazada": "Dirección pública reemplazada por la nueva identidad de Tailscale. El QR impreso "
                             "anterior deja de funcionar: imprima el nuevo."}
    flash(request, textos[r["resultado"]])
    return RedirectResponse("/recepciones/servicio", 303)


@router.post("/servicio", dependencies=CSRF)
def cambiar_servicio(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                     usuario: Usuario = Depends(requiere_admin)):
    habilitar = datos.get("habilitar") == "1"
    texto = ("Recepción digital HABILITADA: si el servicio está abierto, se pueden enviar recepciones." if habilitar
             else "Recepción digital DESHABILITADA: el formulario dejó de aceptar envíos. Las recepciones ya "
                  "registradas no cambiaron.")
    # El cambio y su registro de actividad van en UNA transacción: si falla cualquiera de los dos (o el commit), se
    # revierte todo y la habilitación queda como estaba. No se sigue de largo ante ningún error.
    try:
        servicio_recepcion.cambiar_habilitacion(db, usuario, habilitar)
        db.commit()
        flash(request, texto)
    except ErrorValidacion as error:
        db.rollback()
        flash(request, error.mensaje, "error")
    except SQLAlchemyError:
        db.rollback()
        flash(request, "No se pudo guardar el cambio (la base está ocupada o dio un error). La recepción digital "
                       "quedó como estaba. Vuelva a intentar.", "error")
    return RedirectResponse("/recepciones/servicio", 303)


# ---------------------------------------------------------------- QR (antes de /{id_})

@router.get("/qr")
def pagina_qr(request: Request, usuario: Usuario = Depends(usuario_actual)):
    procesos = servicio_recepcion.estado_procesos()
    return render(request, "recepciones/qr.html", usuario, seccion="recepciones", url=qr.url_publica(),
                  direccion=procesos["direccion"], procesos=procesos, aviso_version=svc.AVISO_VERSION)


def _url_valida() -> str:
    url = qr.url_publica()
    if not url:
        raise HTTPException(409, "Primero verifique la dirección pública con Tailscale (Recepciones → Recepción "
                                 "digital)")
    return url


@router.get("/qr.svg")
def qr_svg(descargar: str = ""):
    cabeceras = {"Cache-Control": "no-store"}
    if descargar == "1":
        cabeceras["Content-Disposition"] = 'attachment; filename="sermar_recepcion_qr.svg"'
    return Response(qr.svg(_url_valida()), media_type="image/svg+xml", headers=cabeceras)


@router.get("/qr.png")
def qr_png(descargar: str = ""):
    cabeceras = {"Cache-Control": "no-store"}
    if descargar == "1":
        cabeceras["Content-Disposition"] = 'attachment; filename="sermar_recepcion_qr.png"'
    return Response(qr.png(_url_valida()), media_type="image/png", headers=cabeceras)


@router.get("/cartel")
def cartel(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "recepciones/cartel.html", usuario, seccion="recepciones", url=_url_valida())


# ---------------------------------------------------------------- una recepción

@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    r = o404(db, Recepcion, id_)
    unidades, seleccion = svc.unidades_para_ot(db, r)
    titular = r.entidad
    return render(request, "recepciones/detalle.html", usuario, seccion="recepciones", r=r,
                  situacion=svc.situacion_actual(db, r), eventos=svc.historial(db, r.id),
                  transiciones=svc.transiciones_posibles(r, usuario), etiquetas=EstadoRecepcion.ETIQUETAS,
                  unidades=unidades, seleccion=seleccion, tipos=TipoOrden.NOMBRES, tipo_defecto=svc.TIPO_OT_DEFECTO,
                  telefono_ficha=telefono_de(titular) if titular else None,
                  duplicado=db.get(Recepcion, r.posible_duplicado_de_id) if r.posible_duplicado_de_id else None)


def _accion(request: Request, db: Session, id_: int, funcion, ok: str):
    r = o404(db, Recepcion, id_)
    respuesta, _, _ = ejecutar(request, db, lambda: funcion(r), ok, f"/recepciones/{id_}")
    return respuesta


@router.post("/{id_}/estado", dependencies=CSRF)
def estado(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    nuevo = datos.get("estado") or ""
    return _accion(request, db, id_, lambda r: svc.cambiar_estado(db, r, nuevo, datos.get("motivo"), usuario),
                   f"Estado actualizado: {EstadoRecepcion.ETIQUETAS.get(nuevo, nuevo)}.")


@router.post("/{id_}/vincular", dependencies=CSRF)
def vincular(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    return _accion(request, db, id_, lambda r: svc.vincular_licencia(db, r, datos.get("licencia_numero"), usuario),
                   "Recepción vinculada a la licencia.")


@router.post("/{id_}/contacto", dependencies=CSRF)
def contacto(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    return _accion(request, db, id_,
                   lambda r: svc.corregir_contacto(db, r, datos.get("telefono"), datos.get("motivo"), usuario),
                   "Teléfono de contacto corregido. Lo informado por la persona queda como constancia.")


@router.post("/{id_}/observaciones", dependencies=CSRF)
def observaciones(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                  usuario: Usuario = Depends(usuario_actual)):
    return _accion(request, db, id_, lambda r: svc.guardar_observaciones(db, r, datos.get("observaciones"), usuario),
                   "Observaciones guardadas.")


@router.post("/{id_}/telefono-ficha", dependencies=CSRF)
def telefono_ficha(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    return _accion(request, db, id_, lambda r: svc.telefono_a_ficha(db, r, usuario),
                   "Teléfono incorporado a la ficha del titular.")


@router.post("/{id_}/generar-ot", dependencies=CSRF)
def generar_ot(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
               usuario: Usuario = Depends(usuario_actual)):
    r = o404(db, Recepcion, id_)
    orden, error = intentar(db, lambda: svc.generar_ot(db, r, datos, usuario))
    if error:
        flash(request, error, "error")
        return RedirectResponse(f"/recepciones/{id_}", 303)
    flash(request, f"Orden {orden.numero} creada desde la recepción N.º {id_}.")
    return RedirectResponse(f"/ordenes/{orden.id}", 303)
