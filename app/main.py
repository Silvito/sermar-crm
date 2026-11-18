from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.api import (auth, backups, buscar, clientes, cobranzas, compraventas, equipos, importar, inventario,
                     licencias, ordenes, presupuestos, revision, servicios, tarifadas, vehiculos)
from app.api.deps import NoAutenticado
from app.core.config import APP_NOMBRE, APP_VERSION, BASE_DIR, cargar_settings, obtener_secret_key
from app.core.web import templates
from app.services.backup_auto import BackupAutomatico
from app.services.inicializacion import inicializar_sistema

log = logging.getLogger("sermar")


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

    @app.middleware("http")
    async def cabeceras_seguridad(request: Request, call_next):
        respuesta = await call_next(request)
        respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
        respuesta.headers.setdefault("X-Frame-Options", "DENY")
        respuesta.headers.setdefault("Referrer-Policy", "same-origin")
        respuesta.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        return respuesta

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
                   inventario, servicios, compraventas, cobranzas, tarifadas):
        app.include_router(modulo.router)
    return app
