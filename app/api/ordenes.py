from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.comun import ejecutar, es_htmx, flash, form_datos, intentar, o404, opciones, pagina_de, render
from app.api.deps import requiere_admin, usuario_actual, verificar_csrf
from app.core.db import get_db
from app.models import Equipo, OrdenTrabajo, Presupuesto, Usuario
from app.models.constantes import EstadoOrden, EstadoPresupuesto, FormaPago, TipoOrden, TipoPago
from app.services import adjuntos, asignaciones, certificado_orden, certificado_pdf, licencias as svc_licencias, ordenes as svc, pagos, propiedad

router = APIRouter(prefix="/ordenes", dependencies=[Depends(usuario_actual)])
CSRF = [Depends(verificar_csrf)]


@router.get("")
def lista(request: Request, q: str = "", estado: str = "", tipo: str = "", abiertas: str = "",
          db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    pagina = svc.listar(db, q, estado or None, tipo or None, abiertas == "1", pagina=pagina_de(request))
    plantilla = "ordenes/_tabla.html" if es_htmx(request) else "ordenes/lista.html"
    return render(request, plantilla, usuario, pagina=pagina, q=q, estado=estado, tipo=tipo, abiertas=abiertas,
                  seccion="ordenes", estados=EstadoOrden.NOMBRES, tipos=svc.tipos_para_filtrar(db))


def _contexto_unidades(db, entidad_id, seleccion: str = ""):
    """Lo que el cliente ya tiene vinculado, para ofrecerlo como opciones (y preseleccionar si es único)."""
    from app.services import entidades
    if not entidad_id:
        return {"unidades_cliente": [], "licencias_sin_unidad": [], "seleccion_unidad": ""}
    o = entidades.opciones_de_trabajo(db, entidad_id)
    todas = [str(a.id) for _, a in o["unidades"]] + [f"lic-{l.id}" for l in o["licencias_sin_unidad"]]
    if not seleccion and len(todas) == 1:
        seleccion = todas[0]
    return {"unidades_cliente": o["unidades"], "licencias_sin_unidad": o["licencias_sin_unidad"], "seleccion_unidad": seleccion}


def _contexto_licencia(db, numero: str, seleccion: str = "") -> dict:
    """Lo que trae un número de licencia: su titular y sus vehículos/taxímetros (preselecciona si hay una sola unidad)."""
    numero = (numero or "").strip()
    ctx = {"lic_numero": numero, "lic": None, "lic_titular": None, "lic_unidades": [], "lic_parecidas": [], "lic_seleccion": ""}
    if not numero:
        return ctx
    lic = svc_licencias.buscar_por_numero(db, numero)
    if lic is None:
        ctx["lic_parecidas"] = svc_licencias.numeros_parecidos(db, numero)
        return ctx
    unidades_lic = asignaciones.unidades_vigentes(db, lic.id)
    if not seleccion and len(unidades_lic) == 1:
        seleccion = str(unidades_lic[0].id)
    ctx.update(lic=lic, lic_titular=propiedad.titular_de(db, lic.id), lic_unidades=unidades_lic, lic_seleccion=seleccion)
    return ctx


@router.get("/por-licencia")
def por_licencia(request: Request, licencia_numero: str = "", seleccion: str = "", db: Session = Depends(get_db),
                 usuario: Usuario = Depends(usuario_actual)):
    """Parte de la pantalla que se recarga al escribir el número de licencia."""
    return render(request, "ordenes/_por_licencia.html", usuario, **_contexto_licencia(db, licencia_numero, seleccion))


@router.get("/unidades")
def unidades(request: Request, entidad_id: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    """Parte de la pantalla que se recarga al elegir otro cliente."""
    return render(request, "ordenes/_unidades.html", usuario,
                  **_contexto_unidades(db, int(entidad_id) if entidad_id.isdigit() else None))


@router.get("/nueva")
def nueva(request: Request, entidad_id: str = "", licencia_id: str = "", equipo_id: str = "", asignacion_id: str = "",
          tipo: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    from app.models import Asignacion, Licencia
    from app.services import entidades
    seleccion = ""
    if asignacion_id.isdigit() and (a := db.get(Asignacion, int(asignacion_id))) and a.fecha_fin is None:
        seleccion, licencia_id = str(a.id), str(a.licencia_id)
    if not licencia_id.isdigit() and entidad_id.isdigit():            # viene de un cliente: su única licencia, si la tiene
        lics = entidades.licencias_vigentes_de(db, int(entidad_id))
        if len(lics) == 1:
            licencia_id = str(lics[0].id)
    lic = db.get(Licencia, int(licencia_id)) if licencia_id.isdigit() else None
    datos = {"licencia_numero": lic.numero if lic else "", "equipo_id": equipo_id, "tecnico_id": usuario.id,
             "entidad_id": "" if lic else entidad_id, "tipo": tipo if tipo in TipoOrden.TODOS else TipoOrden.DEFECTO}
    ctx_cliente = _contexto_unidades(db, int(entidad_id) if entidad_id.isdigit() and not lic else None)
    return render(request, "ordenes/form.html", usuario, datos=datos, error=None, seccion="ordenes",
                  tipos=TipoOrden.NOMBRES, **opciones(db), **ctx_cliente,
                  **_contexto_licencia(db, datos["licencia_numero"], seleccion))


@router.post("/nueva", dependencies=CSRF)
def crear(request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
          usuario: Usuario = Depends(usuario_actual)):
    orden, error = intentar(db, lambda: svc.crear(db, datos, usuario))
    if error:
        eid = datos.get("entidad_id", "")
        return render(request, "ordenes/form.html", usuario, 422, datos=datos, error=error, seccion="ordenes",
                      tipos=TipoOrden.NOMBRES, **opciones(db),
                      **_contexto_unidades(db, int(eid) if eid.isdigit() else None, datos.get("unidad", "")),
                      **_contexto_licencia(db, datos.get("licencia_numero", ""), datos.get("unidad", "")))
    flash(request, f"Orden {orden.numero} creada.")
    return RedirectResponse(f"/ordenes/{orden.id}", 303)


@router.get("/{id_}")
def detalle(id_: int, request: Request, mas: str = "", db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    from app.services import recepciones
    presup = list(db.scalars(select(Presupuesto).where(Presupuesto.entidad_id == o.entidad_id)
                             .order_by(Presupuesto.id.desc())))
    return render(request, "ordenes/detalle.html", usuario, o=o, seccion="ordenes", saldo=pagos.saldo_orden(db, o), mas_abierto=mas == "1",
                  pagos=pagos.pagos_de_orden(db, id_), avisos=[] if o.cerrada else svc.avisos_para_entregar(db, o),
                  presupuestos_vinculados=[p for p in presup if p.orden_id == id_],
                  # se pueden cargar los aprobados, estén o no ya vinculados a esta orden, mientras la orden no tenga renglones
                  presupuestos_aprobados=([p for p in presup if p.estado == EstadoPresupuesto.APROBADO
                                           and (not p.orden_id or p.orden_id == id_)] if not o.items and not o.cerrada else []),
                  adjuntos=adjuntos.listar(db, "orden", id_),
                  estados={e: EstadoOrden.NOMBRES[e] for e in EstadoOrden.ELEGIBLES}, formas=FormaPago.TODOS,
                  tipos_pago=TipoPago.TODOS, ultimo_precinto=_precinto(db, o), **opciones(db),
                  **_contexto_unidades(db, o.entidad_id, _unidad_actual(db, o)),
                  **_contexto_licencia(db, o.licencia.numero if o.licencia else "", _unidad_actual(db, o)),
                  unidades=asignaciones.unidades_vigentes(db, o.licencia_id) if o.licencia_id else [],
                  recepcion=recepciones.de_orden(db, id_))


def _unidad_actual(db, o) -> str:
    """Qué unidad del cliente corresponde a la orden hoy (para preseleccionarla al editar)."""
    for u in (asignaciones.unidades_vigentes(db, o.licencia_id) if o.licencia_id else []):
        if (o.equipo_id and u.equipo_id == o.equipo_id) or (not o.equipo_id and o.vehiculo_id and u.vehiculo_id == o.vehiculo_id):
            return str(u.id)
    return ""


def _precinto(db, o):
    from app.services import precintos
    return precintos.ultimo(db, o.equipo_id) if o.equipo_id else None


@router.get("/{id_}/imprimir")
def imprimir(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    return render(request, "ordenes/imprimir.html", usuario, o=o, saldo=pagos.saldo_orden(db, o),
                  precinto=_precinto(db, o))


@router.get("/{id_}/certificado")
def certificado(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    return render(request, "ordenes/certificado.html", usuario, o=o, seccion="ordenes", campos=certificado_orden.CAMPOS,
                  datos=certificado_orden.datos_iniciales(db, o), faltan_taller=certificado_pdf.faltantes_taller(),
                  aviso_titular=certificado_orden.aviso_titular(db, o))


@router.post("/{id_}/certificado", dependencies=CSRF)
def generar_certificado(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                        usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    pdf, error = intentar(db, lambda: certificado_orden.generar(db, o, datos, usuario, datos.get("guardar_copia") == "1"))
    if error:
        flash(request, error, "error")
        return RedirectResponse(f"/ordenes/{id_}/certificado", 303)
    modo = "attachment" if datos.get("accion") == "descargar" else "inline"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'{modo}; filename="{certificado_orden.nombre_archivo(o)}"',
                             "Cache-Control": "private, no-store"})


@router.post("/{id_}/editar", dependencies=CSRF)
def editar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.actualizar(db, o, datos, usuario), "Datos guardados.", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/vinculos", dependencies=CSRF)
def vinculos(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.vincular(db, o, datos, usuario),
                     "Datos de la orden actualizados (cliente, licencia, vehículo y taxímetro).", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/estado", dependencies=CSRF)
def estado(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, _, error = ejecutar(request, db, lambda: svc.cambiar_estado(db, o, datos.get("estado", ""), usuario),
                           "Estado actualizado.", f"/ordenes/{id_}")
    if not error and o.estado == EstadoOrden.ENTREGADO:
        for aviso in svc.avisos_para_entregar(db, o):
            flash(request, aviso, "aviso")
    return r


@router.post("/{id_}/items", dependencies=CSRF)
def agregar_item(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
                 usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.agregar_item(db, o, datos, usuario), "Renglón agregado.", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/items/{item_id}/quitar", dependencies=CSRF)
def quitar_item(id_: int, item_id: int, request: Request, db: Session = Depends(get_db),
                usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.quitar_item(db, o, item_id, usuario), "Renglón quitado.", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/precinto", dependencies=CSRF)
def precinto(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    r, *_ = ejecutar(request, db, lambda: svc.registrar_cambio_precinto(db, o, datos.get("numero"), usuario,
                                                                       datos.get("fecha")),
                     "Precinto guardado.", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/asignacion", dependencies=CSRF)
def asignacion(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
               usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)
    unidad = datos.get("asignacion_id") or ""
    r, *_ = ejecutar(request, db, lambda: svc.registrar_cambio_asignacion(
        db, o, vehiculo_id=datos.get("vehiculo_id"), equipo_id=datos.get("equipo_id"), fecha=datos.get("fecha"),
        actor=usuario, precinto_numero=datos.get("precinto"), motivo_excepcion=datos.get("motivo_excepcion"),
        asignacion_id=None if unidad == "nueva" else unidad, agregar=unidad == "nueva"),
        "Cambio registrado en la licencia.", f"/ordenes/{id_}")
    return r


@router.post("/{id_}/copiar-presupuesto", dependencies=CSRF)
def copiar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
           usuario: Usuario = Depends(usuario_actual)):
    o = o404(db, OrdenTrabajo, id_)

    def accion():
        p = db.get(Presupuesto, int(datos.get("presupuesto_id") or 0))
        if p is None:
            from app.core.errores import ErrorValidacion
            raise ErrorValidacion("Elija un presupuesto")
        return svc.copiar_desde_presupuesto(db, o, p, usuario)

    r, *_ = ejecutar(request, db, accion, "Renglones del presupuesto cargados.", f"/ordenes/{id_}")
    return r


@router.get("/{id_}/eliminar")
def eliminar_confirmar(id_: int, request: Request, db: Session = Depends(get_db), usuario: Usuario = Depends(requiere_admin)):
    o = o404(db, OrdenTrabajo, id_)
    return render(request, "ordenes/eliminar.html", usuario, o=o, r=svc.resumen_eliminacion(db, o), seccion="ordenes")


@router.post("/{id_}/eliminar", dependencies=CSRF)
def eliminar(id_: int, request: Request, datos: dict = Depends(form_datos), db: Session = Depends(get_db),
             usuario: Usuario = Depends(requiere_admin)):
    o = o404(db, OrdenTrabajo, id_)
    numero = o.numero
    archivos, error = intentar(db, lambda: svc.eliminar(db, o, usuario, devolver_stock=datos.get("devolver_stock") == "1"))
    if error:
        flash(request, error, "error")
        return RedirectResponse(f"/ordenes/{id_}/eliminar", 303)
    adjuntos.borrar_archivos(archivos)           # los archivos se borran recién con la base ya confirmada
    flash(request, f"La orden {numero} se eliminó definitivamente.")
    return RedirectResponse("/ordenes", 303)
