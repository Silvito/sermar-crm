"""Certificado rápido de una orden de trabajo.

Se prellena con lo que haya en las fichas, todo se puede editar y se genera el PDF en el momento. No valida ni exige
datos, no tiene estados, versiones ni numeración propia (lleva el número de la orden) y no modifica ninguna ficha.
Opcionalmente guarda una copia del PDF como adjunto de la orden."""
from __future__ import annotations

import hashlib
from datetime import date

from sqlalchemy.orm import Session

from app.models import OrdenTrabajo, Usuario
from app.models.constantes import CategoriaAdjunto
from app.services import adjuntos, certificado_pdf, precintos, propiedad

# campo del formulario -> etiqueta (además: fecha y observaciones)
CAMPOS = {"titular": "Titular de la licencia", "licencia": "N.º de licencia", "dominio": "Dominio (patente)",
          "vehiculo_marca": "Marca del vehículo", "reloj_numero": "N.º de reloj", "reloj_marca": "Marca del taxímetro",
          "precinto": "Precinto"}


def datos_iniciales(db: Session, orden: OrdenTrabajo) -> dict:
    """Lo que se sabe hoy, para prellenar el formulario. Lo que falta queda vacío."""
    titular = propiedad.titular_de(db, orden.licencia_id) if orden.licencia_id else None
    precinto = precintos.ultimo(db, orden.equipo_id) if orden.equipo_id else None
    v, e = orden.vehiculo, orden.equipo
    datos = {"titular": (titular.entidad if titular else orden.entidad).nombre_completo,
             "licencia": orden.licencia.numero if orden.licencia else "",
             "dominio": v.patente if v else "", "vehiculo_marca": v.marca if v else "",
             "reloj_numero": e.id_reloj if e else "", "reloj_marca": e.marca if e else "",
             "precinto": precinto.numero if precinto else "", "observaciones": orden.tipo_legible}
    return {"fecha": date.today().isoformat(), **{k: valor or "" for k, valor in datos.items()}}


def _fecha_impresa(valor: str | None) -> str:
    """AAAA-MM-DD (lo que manda el navegador) -> dd/mm/aaaa. Cualquier otro texto se imprime como vino."""
    valor = (valor or "").strip()
    try:
        return f"{date.fromisoformat(valor):%d/%m/%Y}"
    except ValueError:
        return valor


def nombre_archivo(orden: OrdenTrabajo) -> str:
    return f"certificado_{orden.numero}.pdf"


def generar(db: Session, orden: OrdenTrabajo, form: dict, actor: Usuario, guardar_copia: bool = False) -> bytes:
    """El PDF con lo que se escribió en el formulario. Con guardar_copia queda como adjunto de la orden (si ya hay una
    copia idéntica, p. ej. por apretar «Ver» y después «Descargar», no se repite)."""
    datos = {k: form.get(k) for k in (*CAMPOS, "observaciones")}
    pdf = certificado_pdf.generar({**datos, "numero": orden.numero, "fecha": _fecha_impresa(form.get("fecha"))})
    if guardar_copia:
        huella = hashlib.sha256(pdf).hexdigest()
        if all(a.sha256 != huella for a in adjuntos.listar(db, "orden", orden.id)):
            adjuntos.guardar(db, "orden", orden.id, nombre_archivo(orden), pdf, actor,
                             categoria=CategoriaAdjunto.CERTIFICADO, descripcion="Certificado generado desde la orden")
    return pdf
