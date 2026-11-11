from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, pagina_de, render
from app.api.deps import usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Producto, Usuario
from app.services import inventario as svc

router = APIRouter(prefix="/inventario", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


@router.get("")
def lista(request: Request, q: str = "", categoria: str = "", bajo: str = "", inactivos: str = "",
          db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, categoria or None, bajo == "1", inactivos != "1", pagina_de(request))
    plantilla = "inventario/_tabla.html" if es_htmx(request) else "inventario/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, categoria=categoria, bajo=bajo, inactivos=inactivos,
                  seccion="inventario", categorias=svc.categorias(db))


@router.get("/nuevo")
def nuevo(request: Request, usuario: Usuario = Depends(usuario_actual)):
    return render(request, "inventario/form.html", usuario, datos={}, error=None, seccion="inventario",
                  titulo="Nuevo producto", producto=None)


@router.post("/nuevo", dependencies=CSRF)
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    p, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        return render(request, "inventario/form.html", usuario, 422, datos=datos, error=error, seccion="inventario",
                      titulo="Nuevo producto", producto=None)
    flash(request, "Producto creado.")
    return RedirectResponse(f"/inventario/{p.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Producto, id_)
    return render(request, "inventario/detalle.html", usuario, p=p, seccion="inventario", movs=svc.movimientos(db, id_),
                  control=svc.stock_segun_movimientos(db, id_))


@router.get("/{id_}/editar")
def editar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Producto, id_)
    datos = {"codigo": p.codigo, "nombre": p.nombre, "categoria": p.categoria, "proveedor": p.proveedor,
             "ubicacion": p.ubicacion, "stock_minimo": p.stock_minimo, "observaciones": p.observaciones,
             "costo": f"{p.costo_centavos // 100},{p.costo_centavos % 100:02d}",
             "precio_venta": f"{p.precio_venta_centavos // 100},{p.precio_venta_centavos % 100:02d}",
             "activo": "1" if p.activo else ""}
    return render(request, "inventario/form.html", usuario, datos=datos, error=None, seccion="inventario",
                  titulo="Editar producto", producto=p)


@router.post("/{id_}/editar", dependencies=CSRF)
def guardar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
            usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Producto, id_)
    _, error = intentar(db, lambda: svc.actualizar(db, p, datos, usuario))
    if error:
        return render(request, "inventario/form.html", usuario, 422, datos=datos, error=error, seccion="inventario",
                      titulo="Editar producto", producto=p)
    flash(request, "Cambios guardados.")
    return RedirectResponse(f"/inventario/{id_}", 303)


@router.post("/{id_}/movimiento", dependencies=CSRF)
def movimiento(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
               usuario: Usuario = Depends(usuario_actual)):
    p = o404(db, Producto, id_)
    r, *_ = ejecutar(request, db, lambda: svc.registrar_movimiento(db, p, datos, usuario), "Movimiento registrado.", f"/inventario/{id_}")
    return r
