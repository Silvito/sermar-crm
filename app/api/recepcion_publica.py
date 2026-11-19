"""Formulario PÚBLICO de recepción (QR del taller). Sin login.

Solo permite cargar una recepción nueva: no consulta, no lista y no modifica recepciones, y nunca muestra datos del
sistema (la respuesta es la misma exista o no la licencia). Dos pasos: cargar -> revisar -> confirmar. Hasta
confirmar no se guarda nada: los datos viajan firmados en un comprobante que vence y que solo sirve en la misma
sesión del navegador que hizo la revisión.

Controles, de más fuerte a más débil:
  - Habilitación administrativa (desde SERMAR, en la base): se mira en cada solicitud y, al confirmar, otra vez con
    el bloqueo de escritura tomado (una deshabilitación ya confirmada nunca deja pasar una recepción).
  - Validación completa en el servidor; CSRF; comprobante firmado, atado a la sesión, de uso único (lo garantiza la
    base al confirmar: un error no lo consume y dos envíos simultáneos no duplican).
  - Límites de solicitudes por IP (solo la que informa Tailscale Funnel, ver _ip) y globales.
  - Campo trampa y tiempo mínimo de llenado: solo frenan robots muy simples. NO son controles de seguridad fuertes:
    cualquiera que lea la página los evita. Están para reducir basura, no para proteger nada.
Se sirve SOLO en la aplicación pública separada (app.main.crear_app_publica, run_recepcion.bat).
"""
from __future__ import annotations

import hashlib
import logging
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.comun import form_datos
from app.core.config import clave_derivada
from app.core.db import get_db
from app.core.errores import ErrorValidacion
from app.core.seguridad import tokens_iguales
from app.core.web import templates
from app.models import Recepcion
from app.models.constantes import RelacionRecepcion
from app.services import recepciones as svc, servicio_recepcion
from app.services.limite import ProteccionFormulario

log = logging.getLogger("sermar")
router = APIRouter(prefix="/recepcion")

TIEMPO_MINIMO = 3          # segundos (control débil, ver arriba)
VIGENCIA = 1800            # segundos para confirmar después de revisar
CAMPO_TRAMPA = "sitio_web"  # invisible para las personas (control débil, ver arriba)
VENCIDA = "La página venció o se abrió en otra pestaña. Volvé a cargar los datos, por favor."
NO_SE_GUARDO = "No pudimos guardar tus datos en este momento. Probá de nuevo en unos segundos."


def _serializador() -> URLSafeTimedSerializer:
    """Clave propia del formulario público (derivada; distinta de la del sistema interno)."""
    return URLSafeTimedSerializer(clave_derivada("recepcion-comprobantes"), salt="sermar-recepcion-publica")


def _proteccion(request: Request) -> ProteccionFormulario:
    estado = request.app.state
    if not hasattr(estado, "proteccion_recepcion"):
        estado.proteccion_recepcion = ProteccionFormulario()
    return estado.proteccion_recepcion


CABECERA_FUNNEL = "Tailscale-Funnel-Request"    # la pone Tailscale («?1») en lo que llega por Funnel
CABECERA_IP = "X-Forwarded-For"
_avisado_sin_ip = False


def _unica(request: Request, nombre: str) -> str | None:
    valores = request.headers.getlist(nombre)
    return valores[0] if len(valores) == 1 else None


def _ip(request: Request) -> str | None:
    """IP del visitante para el límite por IP. None = no hay una IP confiable: se aplica solo el límite global.

    El servidor escucha solo en 127.0.0.1 y Uvicorn corre con --no-proxy-headers. Lo que llega por Tailscale Funnel
    viene de tailscaled (en esta PC), que en cada solicitud BORRA la cabecera Tailscale-Funnel-Request que mande el
    visitante y pone la suya («?1»), y REEMPLAZA X-Forwarded-For por la IP de origen (no la agrega a la del
    visitante). Por eso se acepta X-Forwarded-For solo si:
      - la conexión viene de esta PC (127.0.0.1 / ::1);
      - hay exactamente una Tailscale-Funnel-Request y vale «?1»;
      - hay exactamente una X-Forwarded-For y es UNA IP válida (sin listas).
    Cualquier otra cosa (CF-Connecting-IP, X-Real-IP, listas, valores raros) no se usa: falla cerrada."""
    global _avisado_sin_ip
    directa = request.client.host if request.client else None
    if directa not in ("127.0.0.1", "::1"):
        return directa
    ip = None
    if _unica(request, CABECERA_FUNNEL) == "?1":
        valor = _unica(request, CABECERA_IP)
        ip = servicio_recepcion.ip_valida(valor) if valor and "," not in valor else None
    if ip is None and not _avisado_sin_ip:
        _avisado_sin_ip = True
        log.warning("Recepción digital: llegan solicitudes sin una IP de origen confiable de Tailscale Funnel; se "
                    "aplica solo el límite global.")
    return ip


def _pagina(request: Request, plantilla: str, status_code: int = 200, **contexto):
    respuesta = templates.TemplateResponse(request, plantilla, {"relaciones": RelacionRecepcion.ETIQUETAS,
                                                                "aviso_whatsapp": svc.AVISO_WHATSAPP, **contexto},
                                           status_code=status_code)
    respuesta.headers["Cache-Control"] = "no-store"            # hay datos personales en pantalla
    respuesta.headers["X-Robots-Tag"] = "noindex, nofollow"
    return respuesta


def _aviso() -> str | None:
    try:
        return svc.texto_aviso()
    except ErrorValidacion:
        log.warning("Recepción digital: faltan los datos del taller (data/config/taller.json); formulario cerrado")
        return None


def _no_disponible(request: Request):
    return _pagina(request, "recepcion_publica/mensaje.html", 503, titulo="Formulario no disponible",
                   mensaje="En este momento no se puede usar el formulario. Por favor, avisá en el taller.")


def _cerrada(request: Request):
    return _pagina(request, "recepcion_publica/mensaje.html", 503, titulo="Recepción no disponible",
                   mensaje="En este momento el taller no está recibiendo taxímetros por este medio. Consultá en el "
                           "taller, por favor.", sin_volver=True)


def _demasiados(request: Request):
    return _pagina(request, "recepcion_publica/mensaje.html", 429, titulo="Demasiados intentos",
                   mensaje="Hubo demasiados intentos desde esta conexión. Esperá unos minutos y volvé a probar, o "
                           "avisá en el taller.")


def _listo(request: Request):
    request.session["recepcion_ok"] = True
    return RedirectResponse("/recepcion/listo", 303)


def _formulario(request: Request, datos: dict | None = None, errores: dict | None = None, error: str | None = None,
                status_code: int = 200, inicio: float | None = None):
    return _pagina(request, "recepcion_publica/formulario.html", status_code, datos=datos or {},
                   errores=errores or {}, error=error, campo_trampa=CAMPO_TRAMPA,
                   inicio=_serializador().dumps({"t": time.time() if inicio is None else inicio}))


def _csrf_ok(request: Request, datos: dict) -> bool:
    return tokens_iguales(request.session.get("csrf"), datos.get("csrf_token"))


def _huella_sesion(request: Request) -> str:
    """Ata el comprobante a la sesión que revisó los datos (por su token CSRF, que es aleatorio y de esa sesión)."""
    return hashlib.sha256(("comprobante:" + (request.session.get("csrf") or "")).encode()).hexdigest()[:32]


def _comprobante(request: Request, limpio: dict, aviso: str) -> str:
    return _serializador().dumps({"d": limpio, "v": svc.AVISO_VERSION, "s": _huella_sesion(request),
                                  "h": hashlib.sha256(aviso.encode("utf-8")).hexdigest()})


def _leer_comprobante(request: Request, valor: str | None) -> dict | None:
    try:
        contenido = _serializador().loads(valor or "", max_age=VIGENCIA)
    except BadSignature:
        return None
    if not isinstance(contenido, dict) or not isinstance(contenido.get("d"), dict):
        return None
    if not tokens_iguales(contenido.get("s"), _huella_sesion(request)):       # de otra sesión: no vale
        return None
    return contenido


def _revision(request: Request, limpio: dict, aviso: str, error: str | None = None, status_code: int = 200):
    return _pagina(request, "recepcion_publica/revisar.html", status_code, d=limpio, aviso=aviso, error=error,
                   comprobante=_comprobante(request, limpio, aviso), texto_revision=svc.TEXTO_REVISION,
                   texto_aceptacion=svc.TEXTO_ACEPTACION)


@router.get("/salud")
def salud():
    """Para que SERMAR sepa si este proceso está funcionando. No muestra ningún dato."""
    return JSONResponse({"servicio": servicio_recepcion.IDENTIFICACION}, headers={"Cache-Control": "no-store"})


@router.get("")
def formulario(request: Request, db: Session = Depends(get_db)):
    if not servicio_recepcion.habilitada(db):
        return _cerrada(request)
    if not _proteccion(request).vistas.permitir(_ip(request)):
        return _demasiados(request)
    if _aviso() is None:
        return _no_disponible(request)
    return _formulario(request)


@router.post("/revisar")
def revisar(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db)):
    """Paso 2: valida y muestra los datos para revisar. NO guarda nada."""
    if not servicio_recepcion.habilitada(db):
        return _cerrada(request)
    if not _csrf_ok(request, datos):
        return _formulario(request, error=VENCIDA, status_code=400)
    if not _proteccion(request).revisiones.permitir(_ip(request)):
        return _demasiados(request)
    aviso = _aviso()
    if aviso is None:
        return _no_disponible(request)
    entrada = {c: datos.get(c, "") for c in svc.CAMPOS}
    try:
        inicio = float(_serializador().loads(datos.get("inicio", ""), max_age=VIGENCIA * 2)["t"])
    except (BadSignature, KeyError, TypeError, ValueError):
        return _formulario(request, entrada, error=VENCIDA, status_code=400)
    if datos.get(CAMPO_TRAMPA) or time.time() - inicio < TIEMPO_MINIMO:
        return _formulario(request, entrada, error="No pudimos procesar el envío. Revisá los datos y volvé a "
                                                   "intentar en unos segundos.", status_code=400, inicio=inicio)
    limpio, errores = svc.validar_formulario(entrada)
    if errores:
        return _formulario(request, entrada, errores, status_code=422, inicio=inicio)
    return _revision(request, limpio, aviso)


@router.post("/corregir")
def corregir(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db)):
    """«Volver y corregir»: vuelve al formulario con los datos cargados. NO guarda nada."""
    if not servicio_recepcion.habilitada(db):
        return _cerrada(request)
    if not _csrf_ok(request, datos):
        return _formulario(request, error=VENCIDA, status_code=400)
    contenido = _leer_comprobante(request, datos.get("comprobante"))
    if contenido is None:
        return _formulario(request, error=VENCIDA, status_code=400)
    return _formulario(request, contenido["d"], inicio=time.time() - TIEMPO_MINIMO)


@router.post("/confirmar")
def confirmar(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db)):
    """Paso final: recién acá se guarda la recepción.

    La habilitación se mira al entrar y OTRA VEZ dentro de la transacción, con el bloqueo de escritura tomado
    (recepciones.registrar_publica). El comprobante se consume solo si la transacción se confirma: ante un error se
    revierte todo y se puede reintentar con el mismo comprobante mientras esté vigente."""
    if not servicio_recepcion.habilitada(db):
        return _cerrada(request)
    if not _csrf_ok(request, datos):
        return _formulario(request, error=VENCIDA, status_code=400)
    comprobante = datos.get("comprobante") or ""
    contenido = _leer_comprobante(request, comprobante)
    if contenido is None:
        return _formulario(request, error=VENCIDA, status_code=400)
    aviso = _aviso()
    if aviso is None:
        return _no_disponible(request)
    limpio = contenido["d"]
    if contenido.get("v") != svc.AVISO_VERSION or contenido.get("h") != hashlib.sha256(aviso.encode("utf-8")).hexdigest():
        return _revision(request, limpio, aviso, "El aviso de privacidad se actualizó: leelo de nuevo antes de "
                                                 "confirmar.", 409)
    if datos.get("acepto") != "1":
        return _revision(request, limpio, aviso, "Para enviar tenés que marcar que leíste y aceptás el aviso de "
                                                 "privacidad.", 422)
    huella = hashlib.sha256(comprobante.encode("utf-8")).hexdigest()
    if db.scalar(select(Recepcion.id).where(Recepcion.comprobante_sha256 == huella)) is not None:
        db.rollback()
        return _listo(request)                                   # doble toque: ya se registró
    if not _proteccion(request).envios.permitir(_ip(request)):
        return _demasiados(request)
    try:
        r = svc.registrar_publica(db, limpio, aviso, huella)
        db.commit()
    except servicio_recepcion.RecepcionDeshabilitada:
        db.rollback()
        return _cerrada(request)
    except svc.ComprobanteYaUsado:
        db.rollback()
        return _listo(request)
    except ErrorValidacion as exc:
        db.rollback()
        return _formulario(request, {c: limpio.get(c, "") for c in svc.CAMPOS}, error=exc.mensaje, status_code=422,
                           inicio=time.time() - TIEMPO_MINIMO)
    except IntegrityError:
        db.rollback()
        if db.scalar(select(Recepcion.id).where(Recepcion.comprobante_sha256 == huella)) is not None:
            return _listo(request)                               # otro envío simultáneo del mismo comprobante ganó
        log.error("Recepción digital: no se pudo guardar (conflicto en la base)")
        return _revision(request, limpio, aviso, NO_SE_GUARDO, 503)
    except Exception as exc:                                     # base ocupada, disco, etc.: nada quedó guardado
        db.rollback()
        log.error("Recepción digital: no se pudo guardar (%s); se puede reintentar", type(exc).__name__)
        return _revision(request, limpio, aviso, NO_SE_GUARDO, 503)
    log.info("Recepción digital registrada (N.º %s)", r.id)    # sin datos personales
    return _listo(request)


@router.get("/listo")
def listo(request: Request):
    if not request.session.pop("recepcion_ok", None):
        return RedirectResponse("/recepcion", 303)
    return _pagina(request, "recepcion_publica/listo.html")
