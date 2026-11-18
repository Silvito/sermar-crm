"""Tarifadas y certificados técnicos.

Flujo: campaña -> se incorporan taxímetros en servicio -> se registra la tarifada eligiendo la ORDEN DE TRABAJO de
cambio de tarifa que la respalda (la orden es la única fuente del precinto: acá no se carga otro) -> se emite el certificado PDF (copia congelada de los datos) -> el operador lo envía por WhatsApp a mano y CONFIRMA
el envío -> el cliente trae el impreso -> firma y sello -> entrega.

Reglas:
  - Se reutilizan los datos existentes (licencia, titular, vehículo, taxímetro, precinto). No se duplican.
  - La tarifada apunta a una orden de cambio de tarifa del mismo taxímetro y licencia, lista para entregar o entregada,
    con el precinto registrado desde el inicio de la campaña. Una orden respalda un solo renglón.
  - El precinto del certificado sale siempre de esa orden: no se escribe en el formulario.
  - El teléfono se guarda en la ficha del cliente (entidades.whatsapp). Excepción (0.6.0): si la orden que respalda
    la tarifada salió de una recepción digital, el certificado se envía al WhatsApp de esa recepción (contacto de la
    operación, informado por quien dejó el reloj), sin modificar la ficha. Ver contacto_de.
  - Abrir WhatsApp NO cambia ningún estado. Cada estado es un hecho confirmado por una persona, en orden.
  - Un certificado emitido no cambia nunca (triggers en la base). Corregir = versión nueva con motivo.
  - Numeración «AAAA-0001» transaccional (tabla secuencias), sin duplicados.
  - Los servicios no hacen commit (lo hace la ruta).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import (Asignacion, CampanaItem, CampanaTarifa, Certificado, Entidad, Equipo, Licencia,
                        LicenciaTitular, OrdenTrabajo, Precinto, Recepcion, TarifadaEvento, Usuario)
from app.models.base import ahora
from app.models.constantes import (EstadoCertificado as EC, EstadoItemTarifada as EI, EstadoOrden, EventoTarifada as EV,
                                   Origen, TipoOrden)
from app.services import auditoria, certificado_pdf, precintos
from app.services.comun import Pagina, fecha_o_none, limpiar, texto_libre
from app.services.secuencias import siguiente_numero

CLAVE_CERTIFICADO = "certificado"
ORDEN_ESTADOS = list(EC.TODOS)
ACCIONES = {  # acción -> (estado requerido, estado nuevo, columna de fecha, evento)
    EC.ENVIADO: ((EC.GENERADO,), EC.ENVIADO, "enviado_en", EV.ENVIADO),
    # El cliente puede traer el impreso aunque el envío no se haya registrado (p. ej. lo recibió por otro medio).
    EC.PRESENTADO: ((EC.GENERADO, EC.ENVIADO), EC.PRESENTADO, "presentado_en", EV.PRESENTADO),
    EC.FIRMADO: ((EC.PRESENTADO,), EC.FIRMADO, "firmado_en", EV.FIRMADO),
    EC.ENTREGADO: ((EC.FIRMADO,), EC.ENTREGADO, "entregado_en", EV.ENTREGADO),
}
ESTADOS_ORDEN_VALIDOS = (EstadoOrden.LISTO, EstadoOrden.ENTREGADO)   # estados en que la orden respalda la tarifada
CAMPOS_CERTIFICADO = ("fecha", "vehiculo_marca", "dominio", "reloj_numero", "reloj_marca", "titular", "licencia",
                      "precinto", "observaciones")
NOMBRES_CAMPOS = {"fecha": "Fecha", "vehiculo_marca": "Marca del vehículo", "dominio": "Dominio",
                  "reloj_numero": "N.º de reloj", "reloj_marca": "Marca del taxímetro", "titular": "Titular",
                  "licencia": "N.º de licencia", "precinto": "Precinto", "observaciones": "Observaciones"}


# ---------------------------------------------------------------- teléfonos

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


ORIGEN_RECEPCION = "recepcion"
ORIGEN_FICHA = "ficha"


def _telefono_recepcion(db: Session, orden_id: int | None) -> str | None:
    if not orden_id:
        return None
    return normalizar_telefono(db.scalar(select(Recepcion.telefono_contacto).where(Recepcion.orden_id == orden_id)))


def contacto_de(db: Session, item: CampanaItem, entidad_id: int | None = None) -> tuple[str | None, str]:
    """WhatsApp al que se envía el certificado de esta tarifada -> (número o None, origen).
    Si la orden que respalda la tarifada salió de una recepción digital, el de la recepción (contacto de esa
    operación); si no, el de la ficha del titular, como siempre. No modifica nada."""
    numero = _telefono_recepcion(db, item.orden_id)
    if numero:
        return numero, ORIGEN_RECEPCION
    entidad = db.get(Entidad, entidad_id or item.entidad_id)
    return (telefono_de(entidad) if entidad else None), ORIGEN_FICHA


def guardar_telefono(db: Session, entidad: Entidad, valor: str | None, actor: Usuario,
                     item: CampanaItem | None = None) -> str:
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
                            detalle={"whatsapp": [anterior, numero], "origen": "tarifadas"})
        if item is not None:
            _evento(db, item, EV.TELEFONO, actor, detalle=f"WhatsApp cargado en la ficha del cliente: {numero}")
    return numero


def enlace_whatsapp(db: Session, cert: Certificado) -> str | None:
    """Enlace wa.me con el mensaje preparado. No registra nada: abrirlo NO significa que se envió."""
    numero, _ = contacto_de(db, db.get(CampanaItem, cert.item_id), cert.entidad_id)
    if not numero:
        return None
    d = cert.datos
    taller = certificado_pdf.datos_taller()               # ErrorValidacion clara si falta la configuración local
    mensaje = (f"Hola, le escribimos de {taller.nombre}. Le enviamos el certificado técnico {cert.identificador} del reloj "
               f"taxímetro de la licencia {d.get('licencia') or ''}"
               + (f" (dominio {d['dominio']})" if d.get("dominio") else "") +
               f". Por favor imprímalo y tráigalo al taller ({taller.direccion.title()}) para la firma y el "
               "sello. Gracias.")
    return f"https://wa.me/549{numero}?text={quote(mensaje)}"


# ---------------------------------------------------------------- historial

def _evento(db: Session, item: CampanaItem, tipo: str, actor: Usuario | None, *, cert: Certificado | None = None,
            anterior: str | None = None, nuevo: str | None = None, detalle: str | None = None) -> None:
    momento = ahora()
    db.add(TarifadaEvento(item_id=item.id, certificado_id=cert.id if cert else None, tipo=tipo,
                          estado_anterior=anterior, estado_nuevo=nuevo, detalle=detalle, fecha=momento,
                          usuario_id=actor.id if actor else None,
                          usuario_nombre=actor.username if actor else "sistema"))
    item.ultima_accion_en = momento
    db.flush()


def historial(db: Session, item_id: int) -> list[TarifadaEvento]:
    return list(db.scalars(select(TarifadaEvento).where(TarifadaEvento.item_id == item_id)
                           .order_by(TarifadaEvento.fecha.desc(), TarifadaEvento.id.desc())))


# ---------------------------------------------------------------- campañas

def crear_campana(db: Session, datos: dict, actor: Usuario) -> CampanaTarifa:
    nombre = limpiar(datos.get("nombre"))
    if not nombre:
        raise ErrorValidacion("Escriba un nombre para la campaña, por ejemplo «Tarifada diciembre 2026»")
    clave = normalizar_texto(nombre)
    if db.scalar(select(CampanaTarifa).where(CampanaTarifa.nombre_normalizado == clave)):
        raise ErrorValidacion("Ya existe una campaña con ese nombre")
    fecha = fecha_o_none(datos.get("fecha_inicio")) or date.today()
    if fecha > date.today():
        # Una campaña futura no sirve hasta esa fecha: ninguna orden podría respaldar la tarifada, porque el precinto
        # tiene que haberse colocado desde el inicio de la campaña y no se registran precintos con fecha futura.
        raise ErrorValidacion("La fecha de inicio no puede ser futura. Cree la campaña el día que empieza el trabajo "
                              "(o deje la fecha vacía para usar la de hoy).")
    campana = CampanaTarifa(nombre=nombre, nombre_normalizado=clave, fecha_inicio=fecha,
                            observaciones=texto_libre(datos.get("observaciones")), creado_por_id=actor.id)
    db.add(campana)
    db.flush()
    auditoria.registrar(db, accion="campana_tarifa.crear", usuario=actor, entidad_tipo="campana_tarifa",
                        entidad_id=campana.id, detalle={"nombre": nombre})
    return campana


def campanas(db: Session) -> list[CampanaTarifa]:
    return list(db.scalars(select(CampanaTarifa).order_by(CampanaTarifa.fecha_inicio.desc(), CampanaTarifa.id.desc())))


def _titular_vigente(db: Session, licencia_id: int) -> Entidad | None:
    return db.scalar(select(Entidad).join(LicenciaTitular, LicenciaTitular.entidad_id == Entidad.id)
                     .where(LicenciaTitular.licencia_id == licencia_id, LicenciaTitular.fecha_fin.is_(None)))


def candidatos(db: Session, campana: CampanaTarifa, q: str | None = None) -> list[tuple]:
    """Unidades en servicio con taxímetro que todavía no están en la campaña. Filas: (Asignacion, Entidad | None)."""
    ya = select(CampanaItem.equipo_id).where(CampanaItem.campana_id == campana.id)
    stmt = (select(Asignacion, Entidad).join(Licencia, Licencia.id == Asignacion.licencia_id)
            .outerjoin(LicenciaTitular, (LicenciaTitular.licencia_id == Licencia.id) & LicenciaTitular.fecha_fin.is_(None))
            .outerjoin(Entidad, Entidad.id == LicenciaTitular.entidad_id)
            .where(Asignacion.fecha_fin.is_(None), Asignacion.equipo_id.is_not(None), Asignacion.equipo_id.not_in(ya))
            .order_by(Licencia.numero, Asignacion.id))
    filas = [tuple(f) for f in db.execute(stmt)]
    if q:
        palabras = normalizar_texto(q).split()
        filas = [f for f in filas if all(p in _texto_busqueda(f[0], f[1]) for p in palabras)]
    return filas


def _texto_busqueda(asig: Asignacion, titular: Entidad | None) -> str:
    partes = [asig.licencia.numero, titular.nombre_completo if titular else "",
              asig.vehiculo.patente if asig.vehiculo else "", asig.equipo.id_reloj if asig.equipo else ""]
    return normalizar_texto(" ".join(p or "" for p in partes))


def incorporar(db: Session, campana: CampanaTarifa, asignacion_id: int, actor: Usuario) -> CampanaItem:
    asig = db.get(Asignacion, asignacion_id)
    if asig is None or asig.fecha_fin is not None or asig.equipo_id is None:
        raise ErrorValidacion("La unidad elegida no está en servicio o no tiene taxímetro")
    if db.scalar(select(CampanaItem).where(CampanaItem.campana_id == campana.id,
                                           CampanaItem.equipo_id == asig.equipo_id)):
        raise ErrorValidacion("Ese taxímetro ya está incluido en la campaña")
    titular = _titular_vigente(db, asig.licencia_id)
    if titular is None:
        raise ErrorValidacion(f"La licencia {asig.licencia.numero} no tiene titular cargado: cárguelo antes de "
                              "incluirla en la campaña")
    item = CampanaItem(campana_id=campana.id, licencia_id=asig.licencia_id, equipo_id=asig.equipo_id,
                       asignacion_id=asig.id, entidad_id=titular.id, estado=EI.PENDIENTE)
    db.add(item)
    db.flush()
    _evento(db, item, EV.INCORPORADO, actor, nuevo=EI.PENDIENTE, detalle=f"Incluido en «{campana.nombre}»")
    auditoria.registrar(db, accion="campana_tarifa.incorporar", usuario=actor, entidad_tipo="campana_item",
                        entidad_id=item.id, detalle={"campana_id": campana.id, "licencia_id": asig.licencia_id,
                                                     "equipo_id": asig.equipo_id})
    return item


def incorporar_todas(db: Session, campana: CampanaTarifa, actor: Usuario) -> tuple[int, list[str]]:
    """Incorpora todas las unidades con taxímetro. -> (cantidad, avisos de las que no se pudieron incluir)."""
    cantidad, avisos = 0, []
    for asig, titular in candidatos(db, campana):
        if titular is None:
            avisos.append(f"Licencia {asig.licencia.numero}: sin titular cargado")
            continue
        incorporar(db, campana, asig.id, actor)
        cantidad += 1
    return cantidad, avisos


def excluir(db: Session, item: CampanaItem, motivo: str | None, actor: Usuario) -> None:
    motivo = texto_libre(motivo)
    if not motivo:
        raise ErrorValidacion("Indique el motivo para quitarlo de la campaña")
    if item.estado == EI.EXCLUIDO:
        raise ErrorValidacion("Ya estaba quitado de la campaña")
    if certificado_vigente(db, item.id):
        raise ErrorValidacion("Ya tiene un certificado emitido: no se puede quitar de la campaña")
    anterior = item.estado
    item.estado, item.motivo_exclusion = EI.EXCLUIDO, motivo
    _evento(db, item, EV.EXCLUIDO, actor, anterior=anterior, nuevo=EI.EXCLUIDO, detalle=motivo)
    auditoria.registrar(db, accion="campana_tarifa.excluir", usuario=actor, entidad_tipo="campana_item",
                        entidad_id=item.id, detalle={"motivo": motivo})


# ---------------------------------------------------------------- tarifada

def _verificar_unidad(db: Session, item: CampanaItem) -> Asignacion:
    """El taxímetro tiene que seguir instalado en la misma licencia (evita certificar el equipo de otro cliente)."""
    asig = db.scalar(select(Asignacion).where(Asignacion.licencia_id == item.licencia_id,
                                              Asignacion.equipo_id == item.equipo_id, Asignacion.fecha_fin.is_(None)))
    if asig is None:
        raise ErrorValidacion("Ese taxímetro ya no figura instalado en la licencia. Revise la licencia antes de "
                              "seguir (o quítelo de la campaña con un motivo).")
    return asig


def precinto_de_orden(db: Session, orden_id: int | None, equipo_id: int) -> Precinto | None:
    """Precinto que la orden registró para ese taxímetro. Si la orden lo corrigió (registró otro), el último."""
    if not orden_id:
        return None
    return db.scalar(select(Precinto).where(Precinto.orden_id == orden_id, Precinto.equipo_id == equipo_id)
                     .order_by(Precinto.id.desc()).limit(1))


def precinto_distinto(db: Session, item: CampanaItem) -> dict | None:
    """El precinto instalado hoy en el taxímetro no es el que registró la orden de la tarifada (p. ej. lo cambió una
    reparación posterior). Mientras sea así no se emite el certificado (ver `_precinto_instalado`).
    -> {"historico", "vigente", "procedencia"} o None si coinciden (o no hay orden)."""
    historico = precinto_de_orden(db, item.orden_id, item.equipo_id)
    if historico is None:
        return None
    vigente = precintos.vigente(db, item.equipo_id)
    if vigente is not None and vigente.id == historico.id:
        return None
    procedencia = []
    if vigente is not None:
        if vigente.orden_id:
            orden = db.get(OrdenTrabajo, vigente.orden_id)
            procedencia.append(f"orden {orden.numero}")
        if vigente.motivo:
            procedencia.append(vigente.motivo)
        if vigente.origen == Origen.IMPORTADO:
            procedencia.append("importado del Excel")
        procedencia.append(f"colocado el {vigente.fecha_colocacion:%d/%m/%Y}" if vigente.fecha_colocacion
                           else "fecha de colocación desconocida")
    return {"historico": historico, "vigente": vigente, "procedencia": " · ".join(procedencia)}


def _texto_diferencia(db: Session, item: CampanaItem, d: dict) -> str:
    orden = db.get(OrdenTrabajo, item.orden_id)
    instalado = (f"el taxímetro tiene colocado hoy el {d['vigente'].numero} ({d['procedencia']})" if d["vigente"]
                 else "el taxímetro no tiene ningún precinto vigente")
    return f"el precinto registrado en la orden {orden.numero} es el {d['historico'].numero}, pero {instalado}"


def _precinto_instalado(db: Session, item: CampanaItem) -> None:
    """Para emitir, el precinto de la orden tiene que seguir colocado en el taxímetro. No se reemplaza solo."""
    d = precinto_distinto(db, item)
    if d:
        raise ErrorValidacion(f"No se puede emitir el certificado: {_texto_diferencia(db, item, d)}. Si el precinto de "
                              "la orden está mal registrado, corríjalo desde la orden de trabajo.")


def _estado_legible(estado: str) -> str:
    return estado.replace("_", " ")


def problema_de_orden(db: Session, item: CampanaItem, orden: OrdenTrabajo, *, revisar_uso: bool = True,
                      revisar_titular: bool = True) -> str | None:
    """Motivo por el que la orden no puede respaldar la tarifada del renglón (None = sirve).
    El titular se controla al vincular (revisar_titular): si la licencia cambia de titular después, el certificado se
    emite a nombre del titular vigente y la orden sigue siendo la del trabajo realizado."""
    campana = db.get(CampanaTarifa, item.campana_id)
    if orden.tipo != TipoOrden.CAMBIO_TARIFA:
        return f"La orden {orden.numero} no es de cambio de tarifa."
    if orden.equipo_id != item.equipo_id:
        return f"La orden {orden.numero} es de otro taxímetro."
    if orden.licencia_id != item.licencia_id:
        return f"La orden {orden.numero} es de otra licencia."
    if revisar_titular:
        titular = _titular_vigente(db, item.licencia_id)
        if titular is None or orden.entidad_id != titular.id:
            return (f"La orden {orden.numero} está a nombre de otro cliente ({orden.entidad.nombre_completo}), no del "
                    f"titular de la licencia ({titular.nombre_completo if titular else 'sin titular'}). "
                    "Corrija el cliente en la orden.")
    if orden.estado == EstadoOrden.CANCELADO:
        return f"La orden {orden.numero} está cancelada."
    if orden.estado not in ESTADOS_ORDEN_VALIDOS:
        return (f"La orden {orden.numero} todavía está «{_estado_legible(orden.estado)}». Cuando el trabajo esté hecho, "
                "pásela a «listo para entregar».")
    precinto = precinto_de_orden(db, orden.id, item.equipo_id)
    if precinto is None:
        return f"La orden {orden.numero} no tiene registrado el precinto colocado. Regístrelo en la orden."
    if precinto.fecha_colocacion is None or precinto.fecha_colocacion < campana.fecha_inicio:
        return (f"El precinto {precinto.numero} de la orden {orden.numero} se colocó antes del inicio de la campaña "
                f"({campana.fecha_inicio:%d/%m/%Y}).")
    if revisar_uso:
        otro = db.scalar(select(CampanaItem).where(CampanaItem.orden_id == orden.id, CampanaItem.id != item.id))
        if otro is not None:
            return f"La orden {orden.numero} ya respalda otra tarifada ({otro.campana.nombre})."
    return None


def ordenes_para(db: Session, item: CampanaItem) -> tuple[list[OrdenTrabajo], list[tuple[OrdenTrabajo, str]]]:
    """-> (órdenes que sirven para la tarifada, órdenes en curso del mismo taxímetro con el motivo por el que todavía no)."""
    usadas = select(CampanaItem.orden_id).where(CampanaItem.orden_id.is_not(None), CampanaItem.id != item.id)
    lista = db.scalars(select(OrdenTrabajo).where(OrdenTrabajo.tipo == TipoOrden.CAMBIO_TARIFA,
                                                  OrdenTrabajo.equipo_id == item.equipo_id,
                                                  OrdenTrabajo.id.not_in(usadas))      # las de otra tarifada, no
                       .order_by(OrdenTrabajo.id.desc()))
    sirven, en_curso = [], []
    for orden in lista:
        problema = problema_de_orden(db, item, orden)
        if problema is None:
            sirven.append(orden)
        elif orden.estado in EstadoOrden.ABIERTOS:
            en_curso.append((orden, problema))
    return sirven, en_curso


def registrar_tarifada(db: Session, item: CampanaItem, *, orden_id, actor: Usuario) -> Precinto:
    """La tarifada se respalda en la orden de cambio de tarifa: toma su precinto (no registra otro) y la fecha de
    colocación de ese precinto."""
    if item.estado != EI.PENDIENTE:
        raise ErrorValidacion("La tarifada ya estaba registrada" if item.estado == EI.TARIFADA
                              else "Este taxímetro fue quitado de la campaña")
    _verificar_unidad(db, item)
    try:
        orden = db.get(OrdenTrabajo, int(orden_id)) if str(orden_id or "").strip() else None
    except ValueError:
        orden = None
    if orden is None:
        raise ErrorValidacion("Elija la orden de trabajo de cambio de tarifa que respalda esta tarifada")
    problema = problema_de_orden(db, item, orden)
    if problema:
        raise ErrorValidacion(problema)
    precinto = precinto_de_orden(db, orden.id, item.equipo_id)
    try:
        hecho = db.execute(update(CampanaItem).where(CampanaItem.id == item.id, CampanaItem.estado == EI.PENDIENTE)
                           .values(estado=EI.TARIFADA, tarifada_fecha=precinto.fecha_colocacion,
                                   tarifada_por_id=actor.id, orden_id=orden.id, precinto_id=precinto.id)).rowcount
    except IntegrityError as exc:                # otra persona usó la misma orden al mismo tiempo
        raise ErrorValidacion(f"La orden {orden.numero} ya respalda otra tarifada.") from exc
    if hecho != 1:
        raise ErrorValidacion("Otra persona registró esta tarifada al mismo tiempo. Recargue la página.")
    db.refresh(item)
    _evento(db, item, EV.TARIFADA, actor, anterior=EI.PENDIENTE, nuevo=EI.TARIFADA,
            detalle=f"Orden {orden.numero} · precinto {precinto.numero} colocado el {precinto.fecha_colocacion:%d/%m/%Y}")
    auditoria.registrar(db, accion="tarifada.registrar", usuario=actor, entidad_tipo="campana_item",
                        entidad_id=item.id, detalle={"orden_id": orden.id, "orden": orden.numero,
                                                     "precinto_id": precinto.id, "precinto": precinto.numero,
                                                     "fecha": precinto.fecha_colocacion.isoformat()})
    return precinto


# ---------------------------------------------------------------- certificados

def certificado_vigente(db: Session, item_id: int) -> Certificado | None:
    return db.scalar(select(Certificado).where(Certificado.item_id == item_id, Certificado.reemplazado_en.is_(None)))


def versiones(db: Session, item_id: int) -> list[Certificado]:
    return list(db.scalars(select(Certificado).options(defer(Certificado.pdf)).where(Certificado.item_id == item_id)
                           .order_by(Certificado.numero, Certificado.version.desc())))


def certificados_de_cliente(db: Session, entidad_id: int) -> list[Certificado]:
    return list(db.scalars(select(Certificado).options(defer(Certificado.pdf)).where(Certificado.entidad_id == entidad_id)
                           .order_by(Certificado.fecha_emision.desc(), Certificado.numero.desc(),
                                     Certificado.version.desc())))


def _precinto_del_item(db: Session, item: CampanaItem) -> Precinto | None:
    """El precinto sale de la orden que respalda la tarifada (si la orden lo corrigió, el corregido)."""
    return precinto_de_orden(db, item.orden_id, item.equipo_id) if item.orden_id else None


def _sincronizar_precinto(db: Session, item: CampanaItem, precinto: Precinto, actor: Usuario) -> None:
    if item.precinto_id != precinto.id:
        anterior = db.get(Precinto, item.precinto_id) if item.precinto_id else None
        item.precinto_id = precinto.id
        _evento(db, item, EV.DATOS, actor, detalle=f"Precinto tomado de la orden: {precinto.numero}"
                + (f" (antes {anterior.numero})" if anterior else ""))


def _respaldo(db: Session, item: CampanaItem, precinto: Precinto) -> dict:
    """Origen que se congela con cada versión (no se imprime; se ve en la pantalla del certificado)."""
    orden = db.get(OrdenTrabajo, item.orden_id)
    return {"orden_id": orden.id, "orden_numero": orden.numero, "precinto_id": precinto.id,
            "precinto_fecha_colocacion": precinto.fecha_colocacion.isoformat() if precinto.fecha_colocacion else None}


def _orden_habilitada(db: Session, item: CampanaItem) -> None:
    """Para emitir o generar una versión nueva, la orden vinculada tiene que estar «listo para entregar» o «entregado»
    (p. ej. después de que un administrador la reabrió para corregir el precinto)."""
    problema = problema_de_orden(db, item, db.get(OrdenTrabajo, item.orden_id), revisar_uso=False,
                                 revisar_titular=False)
    if problema:
        raise ErrorValidacion(problema)


def _sin_precinto(form: dict) -> dict:
    """El precinto no se toma nunca del formulario: viene de la orden."""
    return {k: v for k, v in form.items() if k != "precinto"}


def datos_actuales(db: Session, item: CampanaItem) -> dict:
    """Datos que hoy tiene el sistema, para precargar el certificado."""
    licencia = db.get(Licencia, item.licencia_id)
    equipo = db.get(Equipo, item.equipo_id)
    titular = _titular_vigente(db, item.licencia_id)
    asig = db.scalar(select(Asignacion).where(Asignacion.licencia_id == item.licencia_id,
                                              Asignacion.equipo_id == item.equipo_id, Asignacion.fecha_fin.is_(None)))
    vehiculo = asig.vehiculo if asig else None
    precinto = _precinto_del_item(db, item)
    return {
        "fecha": date.today().isoformat(),
        "vehiculo_marca": " ".join(p for p in ((vehiculo.marca if vehiculo else None),
                                               (vehiculo.modelo if vehiculo else None)) if p) or "",
        "dominio": (vehiculo.patente if vehiculo else None) or "",
        "reloj_numero": equipo.id_reloj or "",
        "reloj_marca": equipo.marca or "",
        "titular": titular.nombre_completo if titular else "",
        "licencia": licencia.numero,
        "precinto": precinto.numero if precinto else "",
        "observaciones": certificado_pdf.OBSERVACIONES_DEFECTO,
    }


def _limpiar_datos(form: dict, base: dict) -> dict:
    """Valores del formulario (lo que el operador completó o corrigió); si un campo no vino, se usa el de base."""
    datos = {}
    for campo in CAMPOS_CERTIFICADO:
        valor = form.get(campo, base.get(campo))
        if campo == "observaciones":
            valor = certificado_pdf.preparar(texto_libre(valor))       # mismo texto que se imprime (saltos incluidos)
        datos[campo] = (texto_libre(valor) if campo == "observaciones" else limpiar(valor)) or ""
        malos = certificado_pdf.caracteres_no_imprimibles(datos[campo])
        if malos:                                    # no se reemplazan en silencio: se pide corregirlos
            raise ErrorValidacion(f"«{NOMBRES_CAMPOS[campo]}» tiene caracteres que el certificado no puede imprimir: "
                                  f"{' '.join(malos)}. Quítelos o reemplácelos.")
    fecha = fecha_o_none(datos["fecha"]) or date.today()
    if fecha > date.today():
        raise ErrorValidacion("La fecha del certificado no puede ser futura")
    datos["fecha"] = fecha.isoformat()
    if len(datos["observaciones"]) > 400:
        raise ErrorValidacion("Las observaciones son demasiado largas (máximo 400 caracteres)")
    for campo, nombre in (("titular", "el titular"), ("licencia", "el número de licencia"),
                          ("reloj_numero", "el número de reloj"), ("precinto", "el precinto")):
        if not datos[campo]:
            raise ErrorValidacion(f"Falta {nombre}: complételo antes de generar el certificado")
    return datos


def _completar_fichas(db: Session, item: CampanaItem, datos: dict, actor: Usuario) -> list[str]:
    """Si la ficha no tenía la marca del vehículo o del taxímetro y el operador la completó, se guarda en la ficha.
    Lo demás (dominio, reloj, titular…) se corrige desde su ficha: acá solo queda en el certificado."""
    hechos = []
    equipo = db.get(Equipo, item.equipo_id)
    if not equipo.marca and datos["reloj_marca"]:
        equipo.marca = datos["reloj_marca"]
        hechos.append(f"marca del taxímetro: {equipo.marca}")
        auditoria.registrar(db, accion="equipo.editar", usuario=actor, entidad_tipo="equipo", entidad_id=equipo.id,
                            detalle={"marca": [None, equipo.marca], "origen": "tarifadas"})
    asig = db.scalar(select(Asignacion).where(Asignacion.licencia_id == item.licencia_id,
                                              Asignacion.equipo_id == item.equipo_id, Asignacion.fecha_fin.is_(None)))
    if asig and asig.vehiculo and not asig.vehiculo.marca and datos["vehiculo_marca"]:
        asig.vehiculo.marca = datos["vehiculo_marca"]
        hechos.append(f"marca del vehículo: {asig.vehiculo.marca}")
        auditoria.registrar(db, accion="vehiculo.editar", usuario=actor, entidad_tipo="vehiculo",
                            entidad_id=asig.vehiculo.id, detalle={"marca": [None, asig.vehiculo.marca],
                                                                   "origen": "tarifadas"})
    db.flush()
    return hechos


def _diferencias(datos: dict, origen: dict) -> list[str]:
    return [c for c in CAMPOS_CERTIFICADO if c not in ("fecha", "observaciones")
            and normalizar_codigo(datos.get(c)) != normalizar_codigo(origen.get(c))]


def _crear_version(db: Session, item: CampanaItem, entidad_id: int, numero: str, version: int, datos: dict,
                   origen: dict, actor: Usuario, respaldo: dict, reemplaza: Certificado | None = None,
                   motivo: str | None = None) -> Certificado:
    fecha = date.fromisoformat(datos["fecha"])
    impreso = {**datos, "numero": numero, "version": version, "fecha": f"{fecha:%d/%m/%Y}",
               "reemplaza": f"{reemplaza.fecha_emision:%d/%m/%Y} ({reemplaza.identificador})" if reemplaza else None}
    pdf = certificado_pdf.generar(impreso)
    copia = {**datos, **respaldo, "datos_del_sistema": origen, "corregidos_a_mano": _diferencias(datos, origen)}
    cert = Certificado(numero=numero, version=version, item_id=item.id, entidad_id=entidad_id,
                       licencia_id=item.licencia_id, equipo_id=item.equipo_id, fecha_emision=fecha, datos=copia,
                       pdf=pdf, sha256=hashlib.sha256(pdf).hexdigest(), estado=EC.GENERADO, emitido_por_id=actor.id,
                       reemplaza_id=reemplaza.id if reemplaza else None, motivo_correccion=motivo)
    db.add(cert)
    db.flush()
    return cert


def emitir(db: Session, item: CampanaItem, form: dict, actor: Usuario) -> Certificado:
    """Genera la versión 1 del certificado. Sin teléfono se genera igual (queda pendiente de contacto)."""
    if item.estado != EI.TARIFADA:
        raise ErrorValidacion("Primero registre la tarifada (eligiendo la orden de cambio de tarifa)")
    if certificado_vigente(db, item.id):
        raise ErrorValidacion("Este taxímetro ya tiene un certificado en esta campaña. Para cambiarlo use «Corregir».")
    _verificar_unidad(db, item)
    titular = _titular_vigente(db, item.licencia_id)
    if titular is None:
        raise ErrorValidacion("La licencia no tiene titular cargado")
    precinto = _precinto_del_item(db, item)
    if precinto is None:
        raise ErrorValidacion("La tarifada no tiene una orden de trabajo con precinto: no se puede emitir")
    _orden_habilitada(db, item)
    _precinto_instalado(db, item)
    _sincronizar_precinto(db, item, precinto, actor)
    origen = datos_actuales(db, item)
    datos = _limpiar_datos(_sin_precinto(form), origen)
    if limpiar(form.get("telefono")):
        guardar_telefono(db, titular, form.get("telefono"), actor, item)
    if item.entidad_id != titular.id:          # la licencia cambió de titular desde que se incorporó
        _evento(db, item, EV.DATOS, actor, detalle=f"Titular actualizado: {titular.nombre_completo}")
        item.entidad_id = titular.id
    completados = _completar_fichas(db, item, datos, actor)
    if completados:
        _evento(db, item, EV.DATOS, actor, detalle="Se completó en la ficha: " + "; ".join(completados))
    anio = date.fromisoformat(datos["fecha"]).year
    numero = f"{anio}-{siguiente_numero(db, CLAVE_CERTIFICADO, anio):04d}"
    cert = _crear_version(db, item, titular.id, numero, 1, datos, origen, actor, _respaldo(db, item, precinto))
    detalle = f"Certificado {cert.identificador}"
    if not contacto_de(db, item, titular.id)[0]:
        detalle += " — sin teléfono: pendiente de contacto"
    _evento(db, item, EV.CERTIFICADO, actor, cert=cert, nuevo=EC.GENERADO, detalle=detalle)
    auditoria.registrar(db, accion="certificado.emitir", usuario=actor, entidad_tipo="certificado", entidad_id=cert.id,
                        detalle={"numero": numero, "item_id": item.id, "sha256": cert.sha256})
    return cert


def corregir(db: Session, cert: Certificado, form: dict, motivo: str | None, actor: Usuario) -> Certificado:
    """Nueva versión con el mismo número. La anterior queda tal cual, marcada como reemplazada.
    Una vez firmado y sellado (o entregado), solo un administrador puede corregirlo."""
    motivo = texto_libre(motivo)
    if not motivo:
        raise ErrorValidacion("Indique el motivo de la corrección")
    if not cert.vigente:
        raise ErrorValidacion("Esa versión ya fue reemplazada: corrija la versión vigente")
    if cert.estado in (EC.FIRMADO, EC.ENTREGADO) and not actor.es_admin:
        raise ErrorValidacion("El certificado ya fue firmado y sellado: solo un administrador puede corregirlo")
    item = db.get(CampanaItem, cert.item_id)
    precinto = _precinto_del_item(db, item)
    if precinto is None:
        raise ErrorValidacion("La tarifada no tiene una orden de trabajo con precinto")
    _orden_habilitada(db, item)                        # la orden tiene que estar otra vez lista o entregada
    if precinto.id != cert.datos.get("precinto_id"):
        # La orden cambió el precinto. Vale si sigue colocado o si es una corrección de un número mal registrado
        # (aunque una reparación posterior haya puesto otro). No vale un precinto que la orden colocó de verdad y que
        # después se retiró: el certificado imprimiría un precinto que ya no está en el taxímetro.
        d = precinto_distinto(db, item)
        if d and not precintos.es_correccion_historica(precinto):
            raise ErrorValidacion(f"No se puede generar la versión nueva: {_texto_diferencia(db, item, d)}. El "
                                  f"precinto {precinto.numero} lo colocó la orden y ya fue retirado.")
    anterior = {c: cert.datos.get(c, "") for c in CAMPOS_CERTIFICADO}
    base = {**anterior, "precinto": precinto.numero}
    datos = _limpiar_datos(_sin_precinto(form), base)
    if all(datos[c] == anterior[c] for c in CAMPOS_CERTIFICADO):
        raise ErrorValidacion("No cambió ningún dato: no hace falta una nueva versión. Si el error está en el "
                              "precinto, corríjalo primero en la orden de trabajo.")
    momento = ahora()
    hecho = db.execute(update(Certificado).where(Certificado.id == cert.id, Certificado.reemplazado_en.is_(None))
                       .values(reemplazado_en=momento)).rowcount
    if hecho != 1:
        raise ErrorValidacion("Otra persona corrigió este certificado al mismo tiempo. Recargue la página.")
    db.refresh(cert)
    _sincronizar_precinto(db, item, precinto, actor)
    origen = {**(cert.datos.get("datos_del_sistema") or anterior), "precinto": precinto.numero}
    nuevo = _crear_version(db, item, cert.entidad_id, cert.numero, cert.version + 1, datos, origen, actor,
                           _respaldo(db, item, precinto), reemplaza=cert, motivo=motivo)
    _evento(db, item, EV.CORREGIDO, actor, cert=nuevo, anterior=cert.estado, nuevo=EC.GENERADO,
            detalle=f"{cert.identificador} reemplazado por {nuevo.identificador}. Motivo: {motivo}")
    auditoria.registrar(db, accion="certificado.corregir", usuario=actor, entidad_tipo="certificado",
                        entidad_id=nuevo.id, detalle={"reemplaza_id": cert.id, "motivo": motivo})
    return nuevo


def avanzar(db: Session, cert: Certificado, accion: str, actor: Usuario, nota: str | None = None) -> Certificado:
    """Registra un hecho confirmado por el operador (enviado, presentado, firmado, entregado), en orden."""
    if accion not in ACCIONES:
        raise ErrorValidacion("Acción desconocida")
    if not cert.vigente:
        raise ErrorValidacion("Esa versión del certificado fue reemplazada: use la versión vigente")
    requeridos, nuevo, columna, tipo = ACCIONES[accion]
    item = db.get(CampanaItem, cert.item_id)
    if accion == EC.ENVIADO and cert.estado == EC.ENVIADO:      # reenvío: queda en el historial, sin cambio de estado
        _evento(db, item, EV.REENVIADO, actor, cert=cert, detalle=texto_libre(nota) or "Reenviado por WhatsApp")
        return cert
    if cert.estado not in requeridos:
        raise ErrorValidacion(_mensaje_orden(cert.estado, accion))
    if accion == EC.ENVIADO and not contacto_de(db, item, cert.entidad_id)[0]:
        raise ErrorValidacion("El cliente no tiene un teléfono válido: cárguelo antes de registrar el envío")
    anterior = cert.estado
    hecho = db.execute(update(Certificado).where(Certificado.id == cert.id, Certificado.estado == anterior,
                                                 Certificado.reemplazado_en.is_(None))
                       .values(estado=nuevo, **{columna: ahora()})).rowcount
    if hecho != 1:
        raise ErrorValidacion("El certificado cambió mientras tanto (otra persona lo actualizó). Recargue la página.")
    db.refresh(cert)
    detalle = texto_libre(nota)
    if accion == EC.PRESENTADO and anterior == EC.GENERADO:
        detalle = ((detalle + " — ") if detalle else "") + "sin envío por WhatsApp registrado"
    _evento(db, item, tipo, actor, cert=cert, anterior=anterior, nuevo=nuevo, detalle=detalle)
    auditoria.registrar(db, accion=f"certificado.{accion}", usuario=actor, entidad_tipo="certificado",
                        entidad_id=cert.id, detalle={"anterior": anterior})
    return cert


def _mensaje_orden(actual: str, accion: str) -> str:
    if ORDEN_ESTADOS.index(actual) >= ORDEN_ESTADOS.index(accion):
        return f"Ese paso ya estaba registrado (el certificado está «{ETIQUETA_ESTADO[actual]}»)"
    faltante = {EC.FIRMADO: "registre primero que el cliente presentó el certificado impreso",
                EC.ENTREGADO: "registre primero la firma y el sello"}.get(accion, "falta un paso anterior")
    return f"No se puede todavía: {faltante}."


# ---------------------------------------------------------------- seguimiento

ETIQUETA_ESTADO = {EC.GENERADO: "certificado generado", EC.ENVIADO: "enviado por WhatsApp",
                   EC.PRESENTADO: "presentado impreso", EC.FIRMADO: "firmado y sellado", EC.ENTREGADO: "entregado"}

# situación -> (texto de la próxima acción, orden en pantalla)
SITUACIONES = {
    "pendiente_tarifada": "Registrar la tarifada (elegir la orden)",
    "sin_certificado": "Generar el certificado",
    "pendiente_contacto": "Cargar el teléfono (pendiente de contacto)",
    "pendiente_envio": "Enviar por WhatsApp",
    "pendiente_presentacion": "Esperar que traiga el impreso",
    "presentado": "Firmar y sellar",
    "firmado": "Entregar al cliente",
    "entregado": "Completo",
    "excluido": "Quitado de la campaña",
}


@dataclass
class Fila:
    item: CampanaItem
    titular: Entidad
    certificado: Certificado | None
    telefono: str | None
    situacion: str

    @property
    def proxima_accion(self) -> str:
        return SITUACIONES[self.situacion]

    @property
    def requiere_accion(self) -> bool:
        return self.situacion not in ("pendiente_presentacion", "entregado", "excluido")


def situacion_de(item: CampanaItem, cert: Certificado | None, telefono: str | None) -> str:
    if item.estado == EI.EXCLUIDO:
        return "excluido"
    if item.estado == EI.PENDIENTE:
        return "pendiente_tarifada"
    if cert is None:
        return "sin_certificado"
    if cert.estado == EC.GENERADO:
        return "pendiente_envio" if telefono else "pendiente_contacto"
    return {EC.ENVIADO: "pendiente_presentacion", EC.PRESENTADO: "presentado", EC.FIRMADO: "firmado",
            EC.ENTREGADO: "entregado"}[cert.estado]


def filas(db: Session, campana_id: int | None = None, entidad_id: int | None = None) -> list[Fila]:
    stmt = select(CampanaItem, Entidad).join(Entidad, Entidad.id == CampanaItem.entidad_id)
    if campana_id:
        stmt = stmt.where(CampanaItem.campana_id == campana_id)
    if entidad_id:
        stmt = stmt.where(CampanaItem.entidad_id == entidad_id)
    vigentes = select(Certificado).options(defer(Certificado.pdf)).where(Certificado.reemplazado_en.is_(None))
    if campana_id:
        vigentes = vigentes.where(Certificado.item_id.in_(select(CampanaItem.id).where(CampanaItem.campana_id == campana_id)))
    certs = {c.item_id: c for c in db.scalars(vigentes)}
    # contacto de la operación (recepción digital), en una sola consulta: misma regla que contacto_de
    de_recepcion = {o: normalizar_telefono(t) for o, t in db.execute(
        select(Recepcion.orden_id, Recepcion.telefono_contacto).where(Recepcion.orden_id.is_not(None)))}
    resultado = []
    for item, titular in db.execute(stmt.order_by(CampanaItem.ultima_accion_en.desc(), CampanaItem.id.desc())):
        tel = (de_recepcion.get(item.orden_id) if item.orden_id else None) or telefono_de(titular)
        cert = certs.get(item.id)
        resultado.append(Fila(item, titular, cert, tel, situacion_de(item, cert, tel)))
    return resultado


def _activa(f: Fila) -> bool:
    return f.situacion != "excluido"


def _cert(f: Fila) -> Certificado | None:
    return f.certificado if _activa(f) else None


# Indicadores del panel. Cada uno es a la vez el contador y el filtro de su enlace: la cantidad mostrada es siempre
# la cantidad de renglones que lista el filtro (misma condición).
INDICADORES = {
    "incluidos": ("Taxímetros incluidos", _activa),
    "pendiente_tarifada": ("Pendientes de tarifada", lambda f: f.situacion == "pendiente_tarifada"),
    "tarifadas": ("Tarifadas realizadas", lambda f: _activa(f) and f.item.estado == EI.TARIFADA),
    "sin_certificado": ("Tarifadas sin certificado", lambda f: f.situacion == "sin_certificado"),
    "con_certificado": ("Certificados generados", lambda f: _cert(f) is not None),
    "pendiente_envio": ("Pendientes de envío", lambda f: f.situacion == "pendiente_envio"),
    "sin_telefono": ("Sin teléfono (pendientes de contacto)", lambda f: _activa(f) and not f.telefono),
    "enviados": ("Enviados por WhatsApp", lambda f: _cert(f) is not None and f.certificado.enviado_en is not None),
    "pendiente_presentacion": ("Enviados, sin presentar impreso", lambda f: f.situacion == "pendiente_presentacion"),
    "firmados": ("Firmados y sellados", lambda f: _cert(f) is not None and f.certificado.firmado_en is not None),
    "entregado": ("Entregados", lambda f: f.situacion == "entregado"),
}
INDICADORES_ALERTA = ("pendiente_envio", "sin_telefono")


def opciones_de_filtro() -> dict[str, str]:
    """Opciones del selector del panel: acción pendiente, cada indicador y cada situación (sin repetir)."""
    opciones = {"requiere_accion": "Requieren una acción del taller"}
    opciones.update({clave: texto for clave, (texto, _) in INDICADORES.items()})
    opciones.update({clave: texto for clave, texto in SITUACIONES.items() if clave not in opciones})
    return opciones


def resumen(lista: list[Fila]) -> dict:
    cuenta = {clave: sum(1 for f in lista if condicion(f)) for clave, (_, condicion) in INDICADORES.items()}
    cuenta["clientes"] = len({f.titular.id for f in lista if _activa(f)})
    cuenta["excluidos"] = sum(1 for f in lista if not _activa(f))
    return cuenta


def filtrar(lista: list[Fila], q: str | None = None, situacion: str | None = None) -> list[Fila]:
    if situacion == "requiere_accion":
        lista = [f for f in lista if f.requiere_accion]
    elif situacion in INDICADORES:
        condicion = INDICADORES[situacion][1]
        lista = [f for f in lista if condicion(f)]
    elif situacion:
        lista = [f for f in lista if f.situacion == situacion]
    palabras = normalizar_texto(q).split() if q else []
    if palabras:
        def texto(f: Fila) -> str:
            d = f.certificado.datos if f.certificado else {}
            return normalizar_texto(" ".join(str(x or "") for x in (
                f.titular.nombre_completo, f.item.licencia.numero, f.item.equipo.id_reloj,
                d.get("dominio"), f.certificado.numero if f.certificado else "", f.telefono)))
        lista = [f for f in lista if all(p in texto(f) for p in palabras)]
    return lista


def paginar_lista(lista: list, pagina: int, por_pagina: int = 25) -> Pagina:
    total = len(lista)
    paginas = max(1, -(-total // por_pagina))
    pagina = max(1, min(pagina, paginas))
    return Pagina(lista[(pagina - 1) * por_pagina: pagina * por_pagina], total, pagina, por_pagina)


def dominio_actual(db: Session, item: CampanaItem) -> str | None:
    asig = db.scalar(select(Asignacion).where(Asignacion.licencia_id == item.licencia_id,
                                              Asignacion.equipo_id == item.equipo_id, Asignacion.fecha_fin.is_(None)))
    return asig.vehiculo.patente if asig and asig.vehiculo else None


def nombre_archivo(cert: Certificado) -> str:
    sufijo = f"-v{cert.version}" if cert.version > 1 else ""
    return f"Certificado_{cert.numero}{sufijo}.pdf"


def momento_legible(valor: datetime | None) -> str:
    return valor.strftime("%d/%m/%Y %H:%M") if valor else ""
