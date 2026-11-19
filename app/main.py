from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.api import (auth, backups, buscar, certificados_precinto, clientes, cobranzas, compraventas, equipos, importar,
                     inventario, licencias, ordenes, presupuestos, recepcion_publica, recepciones, revision, servicios,
                     tarifadas, vehiculos)
from app.api.deps import NoAutenticado
from app.core.config import (APP_NOMBRE, APP_VERSION, BASE_DIR, cargar_settings, clave_derivada, get_rutas,
                             obtener_secret_key)
from app.core.web import templates
from app.services.backup_auto import BackupAutomatico
from app.services.inicializacion import inicializar_sistema

log = logging.getLogger("sermar")

CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"


def _poner_cabeceras(respuesta):
    respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
    respuesta.headers.setdefault("X-Frame-Options", "DENY")
    respuesta.headers.setdefault("Referrer-Policy", "same-origin")
    respuesta.headers.setdefault("Content-Security-Policy", CSP)
    return respuesta


def _agregar_cabeceras(app: FastAPI, atrapar_errores: bool = False) -> None:
    """Middleware de cabeceras de seguridad. Tiene que ser el ÚLTIMO que se agrega (el más externo) para que pasen
    por él todas las respuestas, también las que cortan otros middlewares (p. ej. el 413 por tamaño). Con
    atrapar_errores, un error inesperado se responde como 500 genérico CON cabeceras y sin detalles."""
    @app.middleware("http")
    async def cabeceras_seguridad(request: Request, call_next):
        try:
            respuesta = await call_next(request)
        except Exception:
            if not atrapar_errores:
                raise
            log.exception("Error inesperado en el formulario público")
            respuesta = JSONResponse({"detail": "Error interno"}, status_code=500)
        return _poner_cabeceras(respuesta)


def crear_app(iniciar_scheduler: bool = True) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ajustes = cargar_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        inicializar_sistema()
        programador = BackupAutomatico() if iniciar_scheduler else None
        if programador:
            programador.iniciar()
        log.info("%s %s listo", APP_NOMBRE, APP_VERSION)
        yield
        if programador:
            programador.detener()

    app = FastAPI(title=APP_NOMBRE, version=APP_VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    app.add_middleware(
        SessionMiddleware, secret_key=obtener_secret_key(), session_cookie="sermar_sesion",
        max_age=int(ajustes["sesion_horas"]) * 3600, same_site="lax", https_only=bool(ajustes["cookie_https"]),
    )

    _agregar_cabeceras(app)

    @app.exception_handler(NoAutenticado)
    async def _no_autenticado(request: Request, _exc: NoAutenticado):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "No autenticado"}, status_code=401)
        destino = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(destino, safe='')}", status_code=303)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        if request.url.path.startswith("/api/") or request.method != "GET":
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        return templates.TemplateResponse(request, "error.html",
                                          {"codigo": exc.status_code, "detalle": exc.detail},
                                          status_code=exc.status_code)

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
    app.include_router(auth.router)
    app.include_router(backups.router)
    for modulo in (clientes, licencias, vehiculos, equipos, revision, buscar, importar, ordenes, presupuestos,
                   inventario, servicios, compraventas, cobranzas, tarifadas, certificados_precinto, recepciones):
        app.include_router(modulo.router)
    # El formulario público NO se sirve acá: solo en crear_app_publica (run_recepcion.bat). SERMAR funciona igual
    # con la recepción digital cerrada.
    return app


TAMANIO_MAXIMO_PUBLICO = 32 * 1024     # bytes: el formulario ocupa mucho menos


def crear_app_publica() -> FastAPI:
    """Aplicación PÚBLICA separada: sirve SOLO el formulario de recepción (y sus estilos).

    Pensada para publicarse en Internet (con HTTPS, a través de un túnel que se conecta a esta PC) sin exponer el
    sistema interno: no tiene login, ni panel, ni ninguna otra ruta. Comparte la base de datos con la aplicación
    interna, pero no migra ni hace backups: si la base no está actualizada, no arranca.
    Se inicia con run_recepcion.bat (puerto 8001, solo en esta PC)."""
    from app.core.migraciones import hay_pendientes
    from app.services.limite import ProteccionFormulario
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if not get_rutas().db_file.exists() or hay_pendientes():
            raise RuntimeError("La base de datos no está creada o no está actualizada. Inicie primero SERMAR "
                               "(run.bat) para que se actualice y después el formulario de recepción.")
        log.info("%s %s: formulario público de recepción listo", APP_NOMBRE, APP_VERSION)
        yield

    app = FastAPI(title=f"{APP_NOMBRE} recepción", version=APP_VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.proteccion_recepcion = ProteccionFormulario()
    # Clave de sesión PROPIA (derivada): una cookie del formulario no sirve en SERMAR ni al revés. «Secure» solo lo
    # decide el supervisor, que es quien sabe cómo se sirve: SERMAR_RECEPCION_HTTPS=1 con Tailscale Funnel (HTTPS) y
    # =0 con --sin-tunel (HTTP en esta PC). Ningún ajuste de settings.json (que puede venir de un backup) lo cambia.
    segura = os.environ.get("SERMAR_RECEPCION_HTTPS") == "1"
    app.add_middleware(
        SessionMiddleware, secret_key=clave_derivada("recepcion-sesion"), session_cookie="sermar_recepcion",
        max_age=2 * 3600, same_site="lax", https_only=segura,
    )

    @app.middleware("http")
    async def limitar_tamanio(request: Request, call_next):
        largo = request.headers.get("content-length")
        if request.method == "POST" and (largo is None or not largo.isdigit() or int(largo) > TAMANIO_MAXIMO_PUBLICO):
            return JSONResponse({"detail": "Solicitud demasiado grande"}, status_code=413)
        return await call_next(request)

    _agregar_cabeceras(app, atrapar_errores=True)          # el último agregado = el más externo (ver docstring)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        texto = "La página no existe." if exc.status_code == 404 else "No se pudo procesar la solicitud."
        return templates.TemplateResponse(request, "recepcion_publica/mensaje.html",
                                          {"titulo": "No disponible", "mensaje": texto}, status_code=exc.status_code)

    @app.get("/", include_in_schema=False)
    async def _inicio():
        return RedirectResponse("/recepcion", 303)

    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")
    app.include_router(recepcion_publica.router)
    return app
