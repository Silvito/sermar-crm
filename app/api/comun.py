"""Piezas comunes de las rutas: formularios, mensajes, errores, render."""
from __future__ import annotations

from fastapi import HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.web import templates
from app.models import Usuario


async def form_datos(request: Request) -> dict:
    """Campos de texto del formulario como diccionario. Si un nombre viene repetido, se usa el primer valor no vacío
    (p. ej. dos selectores de «unidad» en la misma pantalla: vale el que se eligió)."""
    datos: dict = {}
    for k, v in (await request.form()).multi_items():
        if isinstance(v, str) and (k not in datos or datos[k] == ""):
            datos[k] = v
    return datos


def flash(request: Request, texto: str, nivel: str = "ok") -> None:
    # Se REASIGNA la lista completa: una modificación "por dentro" de la sesión puede no persistirse.
    request.session["flash"] = [*request.session.get("flash", []), [nivel, texto]]


def o404(db: Session, modelo, id_: int):
    obj = db.get(modelo, id_)
    if obj is None:
        raise HTTPException(404, "No se encontró el registro pedido")
    return obj


def intentar(db: Session, accion):
    """Ejecuta accion() y confirma. -> (resultado, mensaje_de_error)."""
    try:
        resultado = accion()
        db.commit()
        return resultado, None
    except ErrorValidacion as exc:
        db.rollback()
        return None, exc.mensaje
    except IntegrityError:
        db.rollback()
        return None, "No se pudo guardar: el dato choca con otro registro existente."
    except Exception:
        db.rollback()                # deshace también los archivos adjuntos que se hayan escrito
        raise


def render(request: Request, plantilla: str, usuario: Usuario, status_code: int = 200, **contexto):
    return templates.TemplateResponse(request, plantilla, {"usuario": usuario, **contexto},
                                      status_code=status_code)


def pagina_de(request: Request) -> int:
    try:
        return max(1, int(request.query_params.get("pagina", 1)))
    except ValueError:
        return 1


def es_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true" and not request.headers.get("HX-Boosted")


def ejecutar(request: Request, db: Session, accion, ok: str, destino: str, nivel_ok: str = "ok"):
    """Corre la acción, avisa con un mensaje y redirige. -> (respuesta, resultado, error)."""
    from fastapi.responses import RedirectResponse
    resultado, error = intentar(db, accion)
    flash(request, error or ok, "error" if error else nivel_ok)
    return RedirectResponse(destino, 303), resultado, error


def opciones(db: Session) -> dict:
    """Listas para los desplegables de los formularios."""
    from sqlalchemy import select
    from app.models import Entidad, Equipo, Licencia, Producto, Servicio, Usuario, Vehiculo
    return {
        "clientes": list(db.scalars(select(Entidad).where(Entidad.es_propia.is_(False), Entidad.estado == "activo")
                                    .order_by(Entidad.nombre_normalizado))),
        "licencias": list(db.scalars(select(Licencia).order_by(Licencia.numero))),
        "equipos_op": list(db.scalars(select(Equipo).order_by(Equipo.id_reloj_normalizado))),
        "vehiculos_op": list(db.scalars(select(Vehiculo).order_by(Vehiculo.patente_normalizada))),
        "usuarios": list(db.scalars(select(Usuario).where(Usuario.activo.is_(True)).order_by(Usuario.nombre_completo))),
        "servicios_op": list(db.scalars(select(Servicio).where(Servicio.activo.is_(True)).order_by(Servicio.nombre))),
        "productos_op": list(db.scalars(select(Producto).where(Producto.activo.is_(True)).order_by(Producto.nombre))),
    }
