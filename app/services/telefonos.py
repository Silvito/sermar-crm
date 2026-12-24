"""Teléfonos argentinos para WhatsApp: interpretación y carga en la ficha del cliente."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.models import Entidad, Usuario
from app.services import auditoria


def normalizar_telefono(valor: str | None) -> str | None:
    """Número argentino -> 10 cifras (código de área + número, sin 0 ni 15). None si no se puede interpretar.
    Acepta: «297 499-0001», «0297 15 499 0001», «+54 9 297 499 0001», «5492974990001» (ejemplos ficticios)."""
    cifras = re.sub(r"\D", "", valor or "")
    if cifras.startswith("00"):
        cifras = cifras[2:]
    if cifras.startswith("54") and len(cifras) >= 12:
        cifras = cifras[2:]
        if cifras.startswith("9"):
            cifras = cifras[1:]
    if cifras.startswith("0"):
        cifras = cifras[1:]
    if len(cifras) == 12:                      # área (2 a 4 cifras) + 15 + número
        for area in (2, 3, 4):
            if cifras[area:area + 2] == "15":
                cifras = cifras[:area] + cifras[area + 2:]
                break
    if len(cifras) != 10 or cifras[0] not in "123":
        return None
    return cifras


def telefono_de(entidad: Entidad) -> str | None:
    """Teléfono utilizable para WhatsApp: primero el campo WhatsApp de la ficha; si falta, el de Teléfono."""
    return normalizar_telefono(entidad.whatsapp) or normalizar_telefono(entidad.telefono)


def guardar_telefono(db: Session, entidad: Entidad, valor: str | None, actor: Usuario) -> str:
    numero = normalizar_telefono(valor)
    if not numero:
        raise ErrorValidacion("El teléfono no es válido. Escriba el código de área y el número, por ejemplo "
                              "297 4990001 (sin 0 ni 15).")
    if entidad.es_propia:
        raise ErrorValidacion("No se puede cargar el teléfono del taller como teléfono de un cliente")
    anterior = entidad.whatsapp
    if anterior != numero:
        entidad.whatsapp = numero
        db.flush()
        auditoria.registrar(db, accion="entidad.editar", usuario=actor, entidad_tipo="entidad", entidad_id=entidad.id,
                            detalle={"whatsapp": [anterior, numero], "origen": "recepcion"})
    return numero
