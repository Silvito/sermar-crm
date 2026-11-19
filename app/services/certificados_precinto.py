"""Certificados de precintado (CP-AAAA-0001). Módulo independiente de las tarifadas y de las órdenes de trabajo.

Reglas:
  - Sin precinto nuevo no hay certificado.
      * Rotura de precinto: se coloca un precinto nuevo en el momento (precintos.cambiar_precinto: retira el vigente,
        que queda en el historial, y controla que el número no se haya usado antes).
      * Nueva instalación: se certifica el precinto que ya registró la instalación de la unidad actual (vigente,
        motivo «Instalación», colocado el mismo día en que empezó la unidad y sin otro certificado activo). No se pide
        otro número ni se repite la instalación.
  - El taxímetro tiene que estar en una unidad vigente de una licencia con titular.
  - El certificado guarda una copia de los datos impresos y el PDF tal como se emitió (no se recalcula nunca).
  - Se reutiliza tal cual lo de las tarifadas: validación de los datos impresos y generador del PDF (mismo formato).
  - Un certificado emitido no se modifica ni se borra (triggers de la migración 0007). Solo un administrador lo anula,
    con motivo. Al anular se indica qué pasa con el precinto:
      * «correcto»: el precinto no se toca y queda disponible para UN certificado de reemplazo;
      * «numero_mal»: se registra el número correcto con la misma fecha (precintos.cambiar_precinto); el número mal
        cargado queda retirado en el historial (no se borra) y el correcto queda disponible para el reemplazo.
    Nunca se vuelve a dejar vigente un precinto anterior (en una rotura está roto) ni se reescribe el historial.
  - Los servicios no hacen commit (lo hace la ruta).
"""
from __future__ import annotations

import hashlib
from datetime import date

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, defer

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo
from app.models import (Asignacion, CampanaItem, CertificadoPrecinto, Equipo, Licencia, Precinto, Usuario)
from app.models.base import ahora
from app.models.certificado_precinto import MotivoPrecintado as MP
from app.models.constantes import EstadoItemTarifada
from app.services import auditoria, certificado_pdf, precintos, tarifadas
from app.services.comun import fecha_o_none, limpiar, texto_libre
from app.services.secuencias import siguiente_numero

CLAVE_SECUENCIA = "certificado_precinto"
PREFIJO = "CP"
MOTIVO_INSTALACION = "Instalación"        # motivo que registra asignaciones.cambiar al instalar (no se modifica)
MOTIVO_ROTURA = "Rotura de precinto"
MOTIVO_CORRECCION = "Corrección de número de precinto"
PRECINTO_CORRECTO = "correcto"
PRECINTO_NUMERO_MAL = "numero_mal"


# ---------------------------------------------------------------- unidad y datos

def _id(valor) -> int | None:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def unidad(db: Session, asignacion_id) -> Asignacion:
    """Unidad vigente con taxímetro, de una licencia con titular. Si no, ErrorValidacion."""
    asig = db.get(Asignacion, _id(asignacion_id)) if _id(asignacion_id) else None
    if asig is None:
        raise ErrorValidacion("Elija la unidad (vehículo y taxímetro) de la licencia")
    if asig.fecha_fin is not None:
        raise ErrorValidacion("Esa unidad ya no está en servicio: elija una unidad vigente")
    if not asig.equipo_id:
        raise ErrorValidacion("Esa unidad no tiene taxímetro instalado")
    if tarifadas._titular_vigente(db, asig.licencia_id) is None:
        raise ErrorValidacion("La licencia no tiene titular cargado: cárguelo antes de emitir el certificado")
    return asig


def _unidad_del_equipo(db: Session, licencia_id: int, equipo_id: int) -> Asignacion:
    asig = db.scalar(select(Asignacion).where(Asignacion.licencia_id == licencia_id, Asignacion.equipo_id == equipo_id,
                                              Asignacion.fecha_fin.is_(None)))
    if asig is None:
        raise ErrorValidacion("El taxímetro ya no está instalado en esa licencia: no se puede emitir el reemplazo")
    return unidad(db, asig.id)


def datos_de_unidad(db: Session, asig: Asignacion, motivo: str) -> dict:
    """Datos que hoy tiene el sistema para el certificado (los mismos campos que el de tarifadas)."""
    licencia = db.get(Licencia, asig.licencia_id)
    equipo = db.get(Equipo, asig.equipo_id)
    titular = tarifadas._titular_vigente(db, asig.licencia_id)
    vehiculo = asig.vehiculo
    return {
        "fecha": date.today().isoformat(),
        "vehiculo_marca": " ".join(p for p in ((vehiculo.marca if vehiculo else None),
                                               (vehiculo.modelo if vehiculo else None)) if p) or "",
        "dominio": (vehiculo.patente if vehiculo else None) or "",
        "reloj_numero": equipo.id_reloj or "",
        "reloj_marca": equipo.marca or "",
        "titular": titular.nombre_completo if titular else "",
        "licencia": licencia.numero,
        "precinto": "",
        "observaciones": MP.OBSERVACIONES.get(motivo, ""),
    }


def activo_de_precinto(db: Session, precinto_id: int) -> CertificadoPrecinto | None:
    return db.scalar(select(CertificadoPrecinto).options(defer(CertificadoPrecinto.pdf))
                     .where(CertificadoPrecinto.precinto_id == precinto_id, CertificadoPrecinto.anulado_en.is_(None)))


def precinto_de_instalacion(db: Session, asig: Asignacion) -> Precinto | None:
    """Precinto que colocó la instalación de esta unidad, si todavía se puede certificar: vigente, con motivo
    «Instalación», colocado el día en que empezó la unidad y sin certificado. Si tuvo uno y se anuló, el camino es el
    reemplazo de ese certificado (queda vinculado), no un certificado suelto."""
    p = precintos.vigente(db, asig.equipo_id)
    if (p is None or p.motivo != MOTIVO_INSTALACION or asig.fecha_inicio is None
            or p.fecha_colocacion != asig.fecha_inicio):
        return None
    usado = db.scalar(select(CertificadoPrecinto.id).where(or_(CertificadoPrecinto.precinto_id == p.id,
                                                               CertificadoPrecinto.precinto_correccion_id == p.id)))
    return None if usado else p


def _anterior_a_instalacion(db: Session, p: Precinto) -> Precinto | None:
    """El precinto que retiró la instalación (el vigente antes de ella), si había."""
    return db.scalar(select(Precinto).where(Precinto.equipo_id == p.equipo_id, Precinto.id < p.id,
                                            Precinto.fecha_retiro == p.fecha_colocacion)
                     .order_by(Precinto.id.desc()).limit(1))


def precinto_para_reemplazo(db: Session, anulado: CertificadoPrecinto) -> Precinto | None:
    """Precinto que puede certificar el reemplazo de un certificado anulado: el corregido al anular o, si no hubo
    corrección, el mismo. Tiene que seguir vigente y no tener otro certificado activo."""
    if not anulado.anulado or db.scalar(select(CertificadoPrecinto.id)
                                        .where(CertificadoPrecinto.reemplaza_id == anulado.id)):
        return None
    p = db.get(Precinto, anulado.precinto_correccion_id or anulado.precinto_id)
    vigente = precintos.vigente(db, anulado.equipo_id)
    if vigente is None or vigente.id != p.id or activo_de_precinto(db, p.id):
        return None
    return p


def aviso_tarifadas(db: Session, equipo_id: int) -> list[str]:
    """Tarifadas registradas de este taxímetro que todavía no tienen certificado: si se cambia el precinto, su
    certificado de tarifa no se podrá emitir mientras el precinto instalado no sea el de la orden (regla de
    tarifadas, sin cambios). Solo se avisa: no bloquea."""
    avisos = []
    for item in db.scalars(select(CampanaItem).where(CampanaItem.equipo_id == equipo_id,
                                                     CampanaItem.estado == EstadoItemTarifada.TARIFADA)):
        if tarifadas.certificado_vigente(db, item.id) is None:
            precinto = db.get(Precinto, item.precinto_id) if item.precinto_id else None
            avisos.append(f"La tarifada «{item.campana.nombre}» tiene registrado el precinto "
                          f"{precinto.numero if precinto else '—'} y todavía no tiene certificado. Si cambia el "
                          "precinto, ese certificado de tarifa no se podrá emitir mientras el precinto colocado sea "
                          "otro.")
    return avisos


# ---------------------------------------------------------------- emisión

def _crear(db: Session, *, motivo: str, asig: Asignacion, precinto: Precinto, anterior: Precinto | None,
           form: dict, actor: Usuario, reemplaza: CertificadoPrecinto | None = None) -> CertificadoPrecinto:
    if activo_de_precinto(db, precinto.id):
        raise ErrorValidacion(f"El precinto {precinto.numero} ya tiene un certificado activo")
    base = {**datos_de_unidad(db, asig, motivo), "precinto": precinto.numero}
    # Del formulario solo se toman la fecha y las observaciones; el resto sale del sistema.
    elegidos = {c: form[c] for c in ("fecha", "observaciones") if c in form}
    datos = tarifadas._limpiar_datos(elegidos, base)
    fecha = date.fromisoformat(datos["fecha"])
    if precinto.fecha_colocacion and fecha < precinto.fecha_colocacion:
        raise ErrorValidacion(f"La fecha del certificado no puede ser anterior a la colocación del precinto "
                              f"({precinto.fecha_colocacion:%d/%m/%Y})")
    titular = tarifadas._titular_vigente(db, asig.licencia_id)
    numero = f"{PREFIJO}-{fecha.year}-{siguiente_numero(db, CLAVE_SECUENCIA, fecha.year):04d}"
    impreso = {**datos, "numero": numero, "version": 1, "fecha": f"{fecha:%d/%m/%Y}",
               "reemplaza": f"{reemplaza.fecha_emision:%d/%m/%Y} ({reemplaza.numero})" if reemplaza else None}
    pdf = certificado_pdf.generar(impreso)
    copia = {**datos, "motivo": motivo, "precinto_anterior": anterior.numero if anterior else None,
             "precinto_fecha_colocacion": precinto.fecha_colocacion.isoformat() if precinto.fecha_colocacion else None,
             "reemplaza": reemplaza.numero if reemplaza else None}
    cert = CertificadoPrecinto(numero=numero, motivo=motivo, fecha_emision=fecha, licencia_id=asig.licencia_id,
                               equipo_id=asig.equipo_id, entidad_id=titular.id, precinto_id=precinto.id,
                               precinto_anterior_id=anterior.id if anterior else None,
                               reemplaza_id=reemplaza.id if reemplaza else None, datos=copia, pdf=pdf,
                               sha256=hashlib.sha256(pdf).hexdigest(), emitido_por_id=actor.id)
    db.add(cert)
    db.flush()
    auditoria.registrar(db, accion="certificado_precinto.emitir", usuario=actor, entidad_tipo="certificado_precinto",
                        entidad_id=cert.id, detalle={"numero": numero, "motivo": motivo, "equipo_id": asig.equipo_id,
                                                     "precinto": precinto.numero,
                                                     "precinto_anterior": anterior.numero if anterior else None,
                                                     "reemplaza": reemplaza.numero if reemplaza else None,
                                                     "sha256": cert.sha256})
    return cert


def emitir(db: Session, form: dict, actor: Usuario) -> CertificadoPrecinto:
    """form: unidad (asignación), motivo, precinto (solo rotura), fecha, observaciones; o reemplaza (id de un
    certificado anulado) para emitir su reemplazo con el precinto que quedó disponible."""
    if _id(form.get("reemplaza")):
        return emitir_reemplazo(db, _id(form.get("reemplaza")), form, actor)
    motivo = form.get("motivo")
    if motivo not in MP.TODOS:
        raise ErrorValidacion("Elija el motivo: rotura de precinto o nueva instalación")
    asig = unidad(db, form.get("unidad"))
    equipo = db.get(Equipo, asig.equipo_id)
    if motivo == MP.ROTURA:
        anterior = precintos.vigente(db, equipo.id)
        nuevo = precintos.cambiar_precinto(db, equipo, form.get("precinto"), form.get("fecha"), MOTIVO_ROTURA, actor)
        form = {**form, "fecha": form.get("fecha") or nuevo.fecha_colocacion.isoformat()}
        return _crear(db, motivo=motivo, asig=asig, precinto=nuevo, anterior=anterior, form=form, actor=actor)
    p = precinto_de_instalacion(db, asig)
    if p is None:
        raise ErrorValidacion("No hay un precinto de instalación para certificar en esta unidad: tiene que ser el "
                              "precinto vigente, registrado al instalar el taxímetro en esta unidad y sin otro "
                              "certificado. Si el precinto se rompió, use «Rotura de precinto».")
    return _crear(db, motivo=motivo, asig=asig, precinto=p, anterior=_anterior_a_instalacion(db, p), form=form,
                  actor=actor)


def emitir_reemplazo(db: Session, anulado_id: int, form: dict, actor: Usuario) -> CertificadoPrecinto:
    anulado = db.get(CertificadoPrecinto, anulado_id)
    if anulado is None or not anulado.anulado:
        raise ErrorValidacion("Solo se reemplaza un certificado anulado")
    p = precinto_para_reemplazo(db, anulado)
    if p is None:
        raise ErrorValidacion(f"El certificado {anulado.numero} ya no se puede reemplazar: ya tiene reemplazo, o su "
                              "precinto ya no es el vigente del taxímetro, o tiene otro certificado.")
    asig = _unidad_del_equipo(db, anulado.licencia_id, anulado.equipo_id)
    anterior = db.get(Precinto, anulado.precinto_anterior_id) if anulado.precinto_anterior_id else None
    return _crear(db, motivo=anulado.motivo, asig=asig, precinto=p, anterior=anterior, form=form, actor=actor,
                  reemplaza=anulado)


# ---------------------------------------------------------------- anulación

def anular(db: Session, cert: CertificadoPrecinto, form: dict, actor: Usuario) -> CertificadoPrecinto:
    """Solo administradores, con motivo. form: motivo, precinto_estado («correcto» o «numero_mal») y, si el número
    estaba mal, precinto_correcto."""
    if not actor.es_admin:
        raise ErrorValidacion("Solo un administrador puede anular un certificado")
    motivo = texto_libre(form.get("motivo"))
    if not motivo:
        raise ErrorValidacion("Indique el motivo de la anulación")
    if cert.anulado:
        raise ErrorValidacion("El certificado ya estaba anulado")
    estado = form.get("precinto_estado")
    if estado not in (PRECINTO_CORRECTO, PRECINTO_NUMERO_MAL):
        raise ErrorValidacion("Indique si el precinto quedó bien colocado o si el número se cargó mal")
    correccion = None
    precinto = db.get(Precinto, cert.precinto_id)
    if estado == PRECINTO_NUMERO_MAL:
        vigente = precintos.vigente(db, cert.equipo_id)
        if vigente is None or vigente.id != precinto.id:
            raise ErrorValidacion(f"El precinto {precinto.numero} ya no es el vigente del taxímetro: no se puede "
                                  "corregir desde acá. Anule indicando que el precinto quedó bien colocado.")
        if not limpiar(form.get("precinto_correcto")):
            raise ErrorValidacion("Ingrese el número correcto del precinto colocado")
        correccion = precintos.cambiar_precinto(
            db, db.get(Equipo, cert.equipo_id), form.get("precinto_correcto"), precinto.fecha_colocacion,
            MOTIVO_CORRECCION, actor,
            observaciones=f"Número correcto del precinto colocado: el {precinto.numero} se cargó mal "
                          f"(certificado {cert.numero} anulado).")
    hecho = db.execute(update(CertificadoPrecinto)
                       .where(CertificadoPrecinto.id == cert.id, CertificadoPrecinto.anulado_en.is_(None))
                       .values(anulado_en=ahora(), anulado_por_id=actor.id, motivo_anulacion=motivo,
                               precinto_correccion_id=correccion.id if correccion else None)).rowcount
    if hecho != 1:
        raise ErrorValidacion("Otra persona anuló este certificado al mismo tiempo. Recargue la página.")
    db.refresh(cert)
    auditoria.registrar(db, accion="certificado_precinto.anular", usuario=actor, entidad_tipo="certificado_precinto",
                        entidad_id=cert.id, detalle={"numero": cert.numero, "motivo": motivo, "precinto_estado": estado,
                                                     "precinto": precinto.numero,
                                                     "precinto_correcto": correccion.numero if correccion else None})
    return cert


# ---------------------------------------------------------------- consultas

def historial(db: Session, q: str | None = None) -> list[CertificadoPrecinto]:
    """Todos los certificados (también los anulados), del más nuevo al más viejo. q: número CP, licencia o reloj."""
    consulta = (select(CertificadoPrecinto).options(defer(CertificadoPrecinto.pdf))
                .join(Licencia, Licencia.id == CertificadoPrecinto.licencia_id)
                .join(Equipo, Equipo.id == CertificadoPrecinto.equipo_id))
    texto = limpiar(q)
    if texto:
        clave = normalizar_codigo(texto)
        consulta = consulta.where(or_(CertificadoPrecinto.numero == texto.upper(), Licencia.numero == texto,
                                      Equipo.id_reloj_normalizado == clave))
    return list(db.scalars(consulta.order_by(CertificadoPrecinto.id.desc())))


def de_equipo(db: Session, equipo_id: int) -> list[CertificadoPrecinto]:
    return list(db.scalars(select(CertificadoPrecinto).options(defer(CertificadoPrecinto.pdf))
                           .where(CertificadoPrecinto.equipo_id == equipo_id)
                           .order_by(CertificadoPrecinto.id.desc())))


def reemplazo_de(db: Session, cert: CertificadoPrecinto) -> CertificadoPrecinto | None:
    return db.scalar(select(CertificadoPrecinto).options(defer(CertificadoPrecinto.pdf))
                     .where(CertificadoPrecinto.reemplaza_id == cert.id))


def nombre_archivo(cert: CertificadoPrecinto) -> str:
    return f"certificado_precintado_{cert.numero}.pdf"
