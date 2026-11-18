"""Tarifadas y certificados. Rutas finas: la lógica está en app/services/tarifadas.py.
Todo exige sesión (incluido el PDF: los certificados tienen datos personales)."""
from __future__ import annotations

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.models import CampanaItem, CampanaTarifa, Certificado, Entidad, OrdenTrabajo, Usuario
from app.services import tarifadas as svc

router = APIRouter(prefix="/tarifadas", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


def _id(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


@router.get("")
def inicio(request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    lista = svc.campanas(db)
    if lista:
        return RedirectResponse(f"/tarifadas/campanas/{lista[0].id}", 303)
    return render(request, "tarifadas/inicio.html", usuario, seccion="tarifadas", campanas=[])


@router.get("/campanas/nueva")
def nueva_campana(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "tarifadas/campana_form.html", usuario, seccion="tarifadas", datos={}, error=None)


@router.post("/campanas/nueva", dependencies=CSRF)
def crear_campana(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                  usuario: Usuario = Depends(usuario_actual)):
    campana, error = intentar(db, lambda: svc.crear_campana(db, datos, usuario))
    if error:
        return render(request, "tarifadas/campana_form.html", usuario, 422, seccion="tarifadas", datos=datos, error=error)
    flash(request, "Campaña creada. Ahora incorpore los taxímetros.")
    return RedirectResponse(f"/tarifadas/campanas/{campana.id}/incorporar", 303)


@router.get("/campanas/{id_}")
def panel(id_: int, request: Request, q: str = "", situacion: str = "", db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    campana = o404(db, CampanaTarifa, id_)
    todas = svc.filas(db, campana.id)
    pagina = svc.paginar_lista(svc.filtrar(todas, q, situacion or None), pagina_de(request))
    contexto = dict(campana=campana, pagina=pagina, q=q, situacion=situacion, situaciones=svc.SITUACIONES,
                    etiquetas_estado=svc.ETIQUETA_ESTADO, seccion="tarifadas", filtros=svc.opciones_de_filtro(),
                    indicadores=svc.INDICADORES, alertas=svc.INDICADORES_ALERTA)
    if es_htmx(request):
        return render(request, "tarifadas/_tabla.html", usuario, **contexto)
    return render(request, "tarifadas/panel.html", usuario, campanas=svc.campanas(db), ind=svc.resumen(todas),
                  **contexto)


@router.get("/campanas/{id_}/incorporar")
def incorporar_form(id_: int, request: Request, q: str = "", db: Session = Depends(get_db),
                    usuario: Usuario = Depends(usuario_actual)):
    campana = o404(db, CampanaTarifa, id_)
    return render(request, "tarifadas/incorporar.html", usuario, seccion="tarifadas", campana=campana, q=q,
                  candidatos=svc.candidatos(db, campana, q or None), total=len(svc.candidatos(db, campana)))


@router.post("/campanas/{id_}/incorporar", dependencies=CSRF)
def incorporar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
               usuario: Usuario = Depends(usuario_actual)):
    campana = o404(db, CampanaTarifa, id_)
    if datos.get("todas") == "1":
        resultado, error = intentar(db, lambda: svc.incorporar_todas(db, campana, usuario))
        if error:
            flash(request, error, "error")
        else:
            cantidad, avisos = resultado
            flash(request, f"Se incorporaron {cantidad} taxímetros a la campaña.")
            if avisos:
                flash(request, "No se incluyeron (falta el titular): " + "; ".join(avisos), "aviso")
        return RedirectResponse(f"/tarifadas/campanas/{id_}", 303)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.incorporar(db, campana, _id(datos.get("asignacion_id")) or 0,
                                                                    usuario),
                               "Incorporado a la campaña.", f"/tarifadas/campanas/{id_}/incorporar?q={quote(datos.get('q', ''))}")
    return respuesta


@router.get("/items/{id_}")
def item(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    it = o404(db, CampanaItem, id_)
    cert = svc.certificado_vigente(db, it.id)
    titular = db.get(Entidad, it.entidad_id)
    telefono, origen_telefono = svc.contacto_de(db, it, it.entidad_id)
    from app.services.recepciones import de_orden
    recepcion = de_orden(db, it.orden_id) if origen_telefono == svc.ORIGEN_RECEPCION else None
    sirven, en_curso = svc.ordenes_para(db, it) if it.estado == "pendiente" else ([], [])
    return render(request, "tarifadas/item.html", usuario, seccion="tarifadas", it=it, cert=cert, titular=titular,
                  ordenes_sirven=sirven, ordenes_en_curso=en_curso,
                  precinto_orden=svc.precinto_de_orden(db, it.orden_id, it.equipo_id),
                  precinto_distinto=svc.precinto_distinto(db, it),
                  telefono=telefono, origen_telefono=origen_telefono, recepcion=recepcion, telefono_ficha=svc.telefono_de(titular), situacion=svc.situacion_de(it, cert, telefono), situaciones=svc.SITUACIONES,
                  datos=svc.datos_actuales(db, it) if it.estado == "tarifada" and cert is None else {},
                  dominio=svc.dominio_actual(db, it), versiones=svc.versiones(db, it.id),
                  eventos=svc.historial(db, it.id), etiquetas=svc.ETIQUETA_ESTADO, hoy=date.today().isoformat())


@router.post("/items/{id_}/tarifada", dependencies=CSRF)
def tarifada(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    it = o404(db, CampanaItem, id_)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.registrar_tarifada(
        db, it, orden_id=datos.get("orden_id"), actor=usuario),
        "Tarifada registrada con la orden de trabajo. Revise los datos y genere el certificado.", f"/tarifadas/items/{id_}")
    return respuesta


@router.post("/items/{id_}/telefono", dependencies=CSRF)
def telefono(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    it = o404(db, CampanaItem, id_)
    titular = db.get(Entidad, it.entidad_id)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.guardar_telefono(db, titular, datos.get("telefono"), usuario, it),
                               "Teléfono guardado en la ficha del cliente.", f"/tarifadas/items/{id_}")
    return respuesta


@router.post("/items/{id_}/certificado", dependencies=CSRF)
def emitir(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    it = o404(db, CampanaItem, id_)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.emitir(db, it, datos, usuario),
                                  "Certificado generado.", f"/tarifadas/items/{id_}")
    return respuesta


@router.post("/items/{id_}/excluir", dependencies=CSRF)
def excluir(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    it = o404(db, CampanaItem, id_)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.excluir(db, it, datos.get("motivo"), usuario),
                               "Quitado de la campaña (queda registrado el motivo).", f"/tarifadas/items/{id_}")
    return respuesta


@router.get("/certificados/{id_}")
def certificado(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    cert = o404(db, Certificado, id_)
    orden_id = cert.datos.get("orden_id")
    return render(request, "tarifadas/certificado.html", usuario, seccion="tarifadas", cert=cert,
                  orden=db.get(OrdenTrabajo, orden_id) if orden_id else None,
                  colocado=date.fromisoformat(cert.datos["precinto_fecha_colocacion"])
                  if cert.datos.get("precinto_fecha_colocacion") else None,
                  etiquetas=svc.ETIQUETA_ESTADO, campos=CAMPOS_VISIBLES)


CAMPOS_VISIBLES = (("fecha", "Fecha"), ("vehiculo_marca", "Marca del vehículo"), ("dominio", "Dominio"),
                   ("reloj_numero", "N.º de reloj"), ("reloj_marca", "Marca del taxímetro"),
                   ("titular", "Titular de la licencia"), ("licencia", "N.º de licencia"), ("precinto", "Precinto"),
                   ("observaciones", "Observaciones"))


@router.get("/certificados/{id_}/pdf")
def pdf(id_: int, descargar: str = "", db: Session = Depends(get_db)):
    """Devuelve el PDF guardado al emitirlo (nunca se regenera)."""
    cert = o404(db, Certificado, id_)
    modo = "attachment" if descargar == "1" else "inline"
    return Response(cert.pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'{modo}; filename="{svc.nombre_archivo(cert)}"',
                             "Cache-Control": "private, no-store"})


@router.get("/certificados/{id_}/whatsapp")
def whatsapp(id_: int, db: Session = Depends(get_db)):
    """Abre WhatsApp con el mensaje preparado. NO registra el envío: eso lo confirma el operador después."""
    cert = o404(db, Certificado, id_)
    try:
        enlace = svc.enlace_whatsapp(db, cert)
    except ErrorValidacion as error:                    # p. ej., faltan los datos del taller (configuración local)
        raise HTTPException(409, error.mensaje) from None
    if not enlace:
        raise HTTPException(404, "El cliente no tiene un teléfono válido cargado")
    return RedirectResponse(enlace, 303)


@router.post("/certificados/{id_}/estado", dependencies=CSRF)
def estado(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    cert = o404(db, Certificado, id_)
    accion = datos.get("accion") or ""
    textos = {"enviado": "Envío registrado.", "presentado": "Registrado: el cliente presentó el certificado impreso.",
              "firmado": "Registrado: certificado firmado y sellado.", "entregado": "Registrada la entrega al cliente."}
    respuesta, _, _ = ejecutar(request, db, lambda: svc.avanzar(db, cert, accion, usuario, datos.get("nota")),
                               textos.get(accion, "Listo."), f"/tarifadas/items/{cert.item_id}")
    return respuesta


@router.post("/certificados/{id_}/corregir", dependencies=CSRF)
def corregir(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    cert = o404(db, Certificado, id_)
    respuesta, _, _ = ejecutar(request, db, lambda: svc.corregir(db, cert, datos, datos.get("motivo"), usuario),
                               "Se generó una nueva versión del certificado. La anterior se conserva.",
                               f"/tarifadas/items/{cert.item_id}")
    return respuesta
