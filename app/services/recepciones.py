"""Recepción digital: formulario público del QR + revisión interna + generación de la orden de trabajo.

Reglas:
  - Una recepción NO es una orden de trabajo. La orden se genera después, a mano, con ordenes.crear (el mecanismo
    existente) y queda vinculada (recepciones.orden_id, único). Una recepción genera como máximo una orden.
  - Los datos que escribió la persona se conservan tal cual (constancia; los protege la base).
  - Nada de lo recibido modifica fichas de clientes, licencias, vehículos, taxímetros ni precintos. Vincular una
    licencia es solo una referencia. El teléfono se incorpora a la ficha únicamente si la ficha no tiene ninguno y
    una persona del taller lo decide.
  - El teléfono de la recepción es el contacto de ESA operación: si la orden respalda una tarifada, el certificado se
    envía a ese número (tarifadas.contacto_de), sin tocar el teléfono de la ficha del titular.
  - Las coincidencias (licencia, titular, patente, teléfono, duplicados) se calculan acá y solo se muestran en el
    panel interno. La respuesta pública es siempre la misma, exista o no la licencia.
  - Estados con transiciones fijas; cada cambio queda en el historial con usuario y fecha.
  - Los servicios no hacen commit (lo hace la ruta). No se registran datos personales en los logs.
"""
from __future__ import annotations

import hashlib
import unicodedata
from datetime import datetime, timedelta

from sqlalchemy import false, or_, select, update
from sqlalchemy.orm import Session

from app.core.errores import ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import Entidad, Licencia, OrdenTrabajo, Recepcion, RecepcionEvento, Usuario, Vehiculo
from app.models.base import ahora
from app.models.constantes import (EstadoRecepcion as ER, EventoRecepcion as EV, RelacionRecepcion as REL,
                                   TipoOrden)
from app.services import asignaciones, auditoria, propiedad
from app.services.comun import Pagina, contiene, filtro_palabras, limpiar, paginar, texto_libre
from app.services.tarifadas import normalizar_telefono

VENTANA_DUPLICADOS = timedelta(hours=12)
TIPO_OT_DEFECTO = TipoOrden.CAMBIO_TARIFA

# ---------------------------------------------------------------- textos para el público

AVISO_WHATSAPP = ("El número de WhatsApp que ingreses será utilizado por SERMAR para comunicarse con vos sobre la "
                  "tarifada y también para enviarte el certificado correspondiente una vez que esté realizado.")
TEXTO_REVISION = ("Revisá que tus datos sean correctos. El número de WhatsApp indicado será utilizado para informarte "
                  "sobre la tarifada y enviarte el certificado correspondiente.")
TEXTO_ACEPTACION = ("Leí el aviso de privacidad y acepto que SERMAR use estos datos para gestionar la tarifada y "
                    "comunicarse conmigo por WhatsApp, incluido el envío del certificado.")

# Versión del aviso de privacidad. Cambiar el texto de abajo exige cambiar la versión: cada recepción guarda la
# versión, el texto exacto que se mostró y su huella. TEXTO INICIAL: revisarlo legalmente antes de usarlo en
# producción (ver docs/reglas_de_negocio.md).
AVISO_VERSION = "2026-11-v1"


def texto_aviso() -> str:
    """Aviso de privacidad con los datos del responsable tomados de data/config/taller.json (configuración local).
    No se inventa ningún dato: si falta la configuración, ErrorValidacion y el formulario no se ofrece."""
    from app.services.certificado_pdf import datos_taller
    t = datos_taller()
    responsable = f"{t.nombre} {t.subtitulo}".strip()
    return "\n\n".join([
        f"Responsable de los datos: {responsable}, CUIT {t.cuit}, con domicilio en {t.direccion}. "
        f"Teléfono: {t.telefono}.",
        "Qué datos pedimos: número de licencia, patente del vehículo, nombre y apellido de quien entrega el "
        "taxímetro, su relación con el vehículo y un número de WhatsApp.",
        "Para qué los usamos: para registrar en el taller la entrega del taxímetro, gestionar la tarifada (el cambio "
        "de tarifa) y comunicarnos con vos por WhatsApp sobre ese trabajo, incluido el envío del certificado "
        "correspondiente. No los usamos para publicidad ni para enviarte promociones.",
        "Los datos son necesarios para registrar la entrega por este medio. Si preferís no darlos, podés hacer el "
        "trámite en persona en el taller. Se conservan como constancia del trabajo realizado.",
        "Tus derechos: podés pedir el acceso, la rectificación, la actualización o la supresión de tus datos en el "
        f"taller ({t.direccion}) o al teléfono {t.telefono}. El titular de los datos personales tiene la facultad "
        "de ejercer el derecho de acceso a los mismos en forma gratuita a intervalos no inferiores a seis meses, "
        "salvo que se acredite un interés legítimo al efecto conforme lo establecido en el artículo 14, inciso 3 "
        "de la Ley N.º 25.326.",
        "La Agencia de Acceso a la Información Pública, en su carácter de Órgano de Control de la Ley N.º 25.326, "
        "tiene la atribución de atender las denuncias y reclamos que interpongan quienes resulten afectados en sus "
        "derechos por incumplimiento de las normas vigentes en materia de protección de datos personales.",
    ])


# ---------------------------------------------------------------- validación del formulario público

CAMPOS = ("licencia", "patente", "nombre", "telefono", "relacion", "relacion_detalle")


def _tiene_control(texto: str) -> bool:
    return any(unicodedata.category(c).startswith("C") for c in texto)


def validar_formulario(datos: dict) -> tuple[dict, dict]:
    """-> (datos limpios, errores por campo). Toda la validación es del servidor (no se confía en el navegador)."""
    errores: dict[str, str] = {}
    limpio: dict = {}

    lic = limpiar(datos.get("licencia")) or ""
    if not lic:
        errores["licencia"] = "Escribí el número de licencia."
    elif len(lic) > 20 or _tiene_control(lic) or not normalizar_codigo(lic) or \
            not any(c.isdigit() for c in lic) or not all(c.isalnum() or c in " -/." for c in lic):
        errores["licencia"] = "El número de licencia no parece correcto. Escribilo como figura en la licencia."
    limpio["licencia"] = lic[:20]

    pat = limpiar(datos.get("patente")) or ""
    pat_norm = normalizar_codigo(pat) or ""
    if not pat:
        errores["patente"] = "Escribí la patente del vehículo."
    elif len(pat) > 15 or _tiene_control(pat) or not 5 <= len(pat_norm) <= 8 or \
            not any(c.isdigit() for c in pat_norm) or not any(c.isalpha() for c in pat_norm):
        errores["patente"] = "La patente no parece correcta. Ejemplos: AB 123 CD o ABC 123."
    limpio["patente"] = pat.upper()[:15]

    nombre = limpiar(datos.get("nombre")) or ""
    palabras = [p for p in nombre.replace(".", " ").replace("-", " ").split() if any(c.isalpha() for c in p)]
    if not nombre:
        errores["nombre"] = "Escribí tu nombre y apellido."
    elif len(nombre) > 120 or _tiene_control(nombre) or not all(c.isalpha() or c in " '.-" for c in nombre):
        errores["nombre"] = "Usá solo letras en el nombre y apellido."
    elif len(palabras) < 2:
        errores["nombre"] = "Escribí tu nombre y también tu apellido."
    limpio["nombre"] = nombre[:120]

    tel = limpiar(datos.get("telefono")) or ""
    if not tel:
        errores["telefono"] = "Escribí tu número de WhatsApp."
    elif len(tel) > 40 or _tiene_control(tel) or not normalizar_telefono(tel):
        errores["telefono"] = ("El número no parece correcto. Escribí el código de área y el número, por ejemplo "
                               "297 4990001.")
    limpio["telefono"] = tel[:40]

    relacion = (datos.get("relacion") or "").strip()
    detalle = limpiar(datos.get("relacion_detalle")) or ""
    if relacion not in REL.TODOS:
        errores["relacion"] = "Elegí tu relación con el vehículo."
        relacion = ""
    elif relacion == REL.OTRO:
        if len(detalle) < 2:
            errores["relacion_detalle"] = "Contanos cuál es tu relación con el vehículo."
        elif len(detalle) > 80 or _tiene_control(detalle):
            errores["relacion_detalle"] = "Escribilo más corto (hasta 80 letras)."
    else:
        detalle = ""
    limpio["relacion"] = relacion
    limpio["relacion_detalle"] = detalle[:80]
    return limpio, errores


# ---------------------------------------------------------------- coincidencias (solo panel interno)

def buscar_licencia(db: Session, informada: str | None) -> Licencia | None:
    """Exacta; si no, la misma sin espacios/guiones y sin ceros a la izquierda. Nunca adivina entre varias."""
    numero = limpiar(informada)
    if not numero:
        return None
    exacta = db.scalar(select(Licencia).where(Licencia.numero == numero))
    if exacta is not None:
        return exacta
    clave = (normalizar_codigo(numero) or "").lstrip("0")
    if not clave:
        return None
    candidatas = [l for l in db.scalars(select(Licencia)) if (normalizar_codigo(l.numero) or "").lstrip("0") == clave]
    return candidatas[0] if len(candidatas) == 1 else None


def _telefonos_ficha(entidad: Entidad) -> set[str]:
    return {n for n in (normalizar_telefono(entidad.whatsapp), normalizar_telefono(entidad.telefono)) if n}


def analizar(db: Session, licencia: str, patente_norm: str, telefono_norm: str,
             excluir_id: int | None = None) -> dict:
    """Qué coincide con lo que ya está cargado. Diccionario serializable (se guarda como constancia)."""
    c: dict = {"licencia": "no_existe", "licencia_id": None, "licencia_numero": None, "titular_id": None,
               "titular": None, "telefono": None, "patente": None, "vehiculo_id": None,
               "patente_en_otras_licencias": [], "duplicado_de": None}
    lic = buscar_licencia(db, licencia)
    if lic is not None:
        c.update(licencia="existe", licencia_id=lic.id, licencia_numero=lic.numero)
        lt = propiedad.titular_de(db, lic.id)
        titular = db.get(Entidad, lt.entidad_id) if lt else None
        if titular is None:
            c["telefono"] = "sin_titular"
        else:
            c.update(titular_id=titular.id, titular=titular.nombre_completo)
            fichas = _telefonos_ficha(titular)
            c["telefono"] = "coincide" if telefono_norm in fichas else ("ficha_sin_telefono" if not fichas else "distinto")
        vehiculos = [u.vehiculo for u in asignaciones.unidades_vigentes(db, lic.id) if u.vehiculo is not None]
        igual = next((v for v in vehiculos if v.patente_normalizada == patente_norm), None)
        c["patente"] = "coincide" if igual else ("sin_vehiculo" if not vehiculos else "no_coincide")
        c["vehiculo_id"] = igual.id if igual else None
    if c["vehiculo_id"] is None:
        v = db.scalar(select(Vehiculo).where(Vehiculo.patente_normalizada == patente_norm))
        if v is not None:
            from app.models import Asignacion
            otras = db.scalars(select(Licencia.numero).join(Asignacion, Asignacion.licencia_id == Licencia.id)
                               .where(Asignacion.vehiculo_id == v.id, Asignacion.fecha_fin.is_(None)))
            c["patente_en_otras_licencias"] = sorted(set(otras) - {c["licencia_numero"]})
    desde = ahora() - VENTANA_DUPLICADOS
    stmt = (select(Recepcion.id).where(Recepcion.licencia_normalizada == (normalizar_codigo(licencia) or ""),
                                       Recepcion.patente_normalizada == patente_norm,
                                       Recepcion.telefono_normalizado == telefono_norm,
                                       Recepcion.creado_en >= desde, Recepcion.estado.in_(ER.ABIERTOS))
            .order_by(Recepcion.id.desc()).limit(1))
    if excluir_id:
        stmt = stmt.where(Recepcion.id != excluir_id)
    c["duplicado_de"] = db.scalar(stmt)
    return c


def motivos_revision(c: dict) -> list[str]:
    """Lo que obliga a revisar la recepción antes de seguir (en palabras simples)."""
    m = []
    if c.get("licencia") == "no_existe":
        m.append("La licencia informada no está cargada en SERMAR. Si corresponde, cárguela y vincúlela.")
    if c.get("telefono") == "sin_titular":
        m.append("La licencia no tiene titular cargado.")
    if c.get("telefono") == "distinto":
        m.append("El WhatsApp informado es distinto del que figura en la ficha del titular (no se reemplaza solo).")
    if c.get("patente") == "no_coincide":
        m.append("La patente no coincide con los vehículos en servicio de la licencia.")
    if c.get("patente") == "sin_vehiculo":
        m.append("La licencia no tiene vehículos en servicio cargados: verifique la patente.")
    if c.get("patente_en_otras_licencias"):
        m.append("La patente figura en servicio en otra licencia: " + ", ".join(c["patente_en_otras_licencias"]) + ".")
    if c.get("duplicado_de"):
        m.append(f"Posible recepción duplicada: hay otra abierta con los mismos datos (N.º {c['duplicado_de']}).")
    return m


def avisos(c: dict) -> list[str]:
    """Información útil que no obliga a revisar."""
    a = []
    if c.get("telefono") == "coincide":
        a.append("El WhatsApp coincide con el de la ficha del titular.")
    if c.get("telefono") == "ficha_sin_telefono":
        a.append("La ficha del titular no tiene teléfono: puede incorporar este si corresponde.")
    if c.get("patente") == "coincide":
        a.append("La patente coincide con un vehículo en servicio de la licencia.")
    return a


# ---------------------------------------------------------------- registro (formulario público)

def _evento(db: Session, r: Recepcion, tipo: str, actor: Usuario | None, *, anterior: str | None = None,
            nuevo: str | None = None, detalle: str | None = None) -> None:
    db.add(RecepcionEvento(recepcion_id=r.id, tipo=tipo, estado_anterior=anterior, estado_nuevo=nuevo,
                           detalle=detalle, fecha=ahora(), usuario_id=actor.id if actor else None,
                           usuario_nombre=actor.username if actor else "formulario"))
    db.flush()


def registrar(db: Session, datos: dict, aviso: str, aceptado: bool, comprobante_sha256: str | None = None) -> Recepcion:
    """Guarda la recepción confirmada por la persona. Vuelve a validar todo (no confía en el paso anterior)."""
    limpio, errores = validar_formulario(datos)
    if errores:
        raise ErrorValidacion("Hay datos para corregir: " + " ".join(errores.values()))
    if not aceptado:
        raise ErrorValidacion("Para enviar tenés que aceptar el aviso de privacidad.")
    pat_norm = normalizar_codigo(limpio["patente"]) or ""
    tel_norm = normalizar_telefono(limpio["telefono"]) or ""
    c = analizar(db, limpio["licencia"], pat_norm, tel_norm)
    c["motivos"], c["avisos"] = motivos_revision(c), avisos(c)
    momento = ahora()
    r = Recepcion(
        licencia_informada=limpio["licencia"], licencia_normalizada=normalizar_codigo(limpio["licencia"]) or "",
        patente_informada=limpio["patente"], patente_normalizada=pat_norm,
        nombre_informado=limpio["nombre"], nombre_normalizado=normalizar_texto(limpio["nombre"])[:120],
        telefono_informado=limpio["telefono"], telefono_normalizado=tel_norm,
        relacion=limpio["relacion"], relacion_detalle=limpio["relacion_detalle"] or None,
        aviso_version=AVISO_VERSION, aviso_texto=aviso, aviso_sha256=hashlib.sha256(aviso.encode("utf-8")).hexdigest(),
        aviso_aceptado_en=momento, coincidencias=c, comprobante_sha256=comprobante_sha256, creado_en=momento,
        estado=ER.PARA_REVISAR if c["motivos"] else ER.PENDIENTE,
        posible_duplicado_de_id=c["duplicado_de"], licencia_id=c["licencia_id"], vehiculo_id=c["vehiculo_id"],
        entidad_id=c["titular_id"], telefono_contacto=tel_norm)
    db.add(r)
    db.flush()
    _evento(db, r, EV.RECIBIDA, None, nuevo=r.estado,
            detalle="Recibida por el formulario público" + (" — para revisar" if c["motivos"] else ""))
    auditoria.registrar(db, accion="recepcion.recibir", usuario_nombre="formulario", entidad_tipo="recepcion",
                        entidad_id=r.id, detalle={"estado": r.estado, "aviso_version": AVISO_VERSION})
    return r


class ComprobanteYaUsado(Exception):
    """El mismo comprobante ya registró una recepción (doble envío): no se guarda otra."""


def registrar_publica(db: Session, datos: dict, aviso: str, comprobante_sha256: str) -> Recepcion:
    """Lo que usa el formulario público. Dentro de UNA transacción y en este orden:
      1. toma el bloqueo de escritura (servicio_recepcion.tomar_bloqueo): desde acá hasta el commit nadie puede
         cambiar la habilitación, y si un administrador la estaba cambiando, se espera a que termine;
      2. vuelve a mirar la habilitación (ya no puede cambiar antes de confirmar);
      3. mira si el comprobante ya se usó (con el bloqueo tomado, dos envíos del mismo comprobante se ordenan);
      4. guarda. El índice único de la base es la última barrera contra duplicados.
    El comprobante queda «usado» solo si la transacción se confirma: si algo falla, la ruta revierte y se puede
    reintentar con el mismo comprobante mientras siga vigente."""
    from app.services import servicio_recepcion
    servicio_recepcion.tomar_bloqueo(db)
    if not servicio_recepcion.habilitada(db):
        raise servicio_recepcion.RecepcionDeshabilitada("La recepción digital no está habilitada en este momento.")
    if db.scalar(select(Recepcion.id).where(Recepcion.comprobante_sha256 == comprobante_sha256)) is not None:
        raise ComprobanteYaUsado()
    return registrar(db, datos, aviso, True, comprobante_sha256)


# ---------------------------------------------------------------- consulta (panel interno)

def listar(db: Session, q: str | None = None, estado: str | None = None, pagina: int = 1) -> Pagina:
    stmt = select(Recepcion).order_by(Recepcion.id.desc())
    if estado:
        stmt = stmt.where(Recepcion.estado == estado)
    if q and q.strip():
        cond = []
        if cod := normalizar_codigo(q):
            cond += [contiene(Recepcion.licencia_normalizada, cod), contiene(Recepcion.patente_normalizada, cod)]
        cifras = "".join(ch for ch in q if ch.isdigit())
        if len(cifras) >= 4:
            cond += [contiene(Recepcion.telefono_normalizado, cifras), contiene(Recepcion.telefono_contacto, cifras)]
        if (f := filtro_palabras(Recepcion.nombre_normalizado, q)) is not None:
            cond.append(f)
        if q.strip().isdigit():
            cond.append(Recepcion.id == int(q.strip()))
        stmt = stmt.where(or_(*cond)) if cond else stmt.where(false())
    return paginar(db, stmt, pagina)


def contar_abiertas(db: Session) -> dict[str, int]:
    from sqlalchemy import func
    filas = db.execute(select(Recepcion.estado, func.count()).where(Recepcion.estado.in_(ER.ABIERTOS))
                       .group_by(Recepcion.estado)).all()
    return {e: n for e, n in filas}


def historial(db: Session, recepcion_id: int) -> list[RecepcionEvento]:
    return list(db.scalars(select(RecepcionEvento).where(RecepcionEvento.recepcion_id == recepcion_id)
                           .order_by(RecepcionEvento.id)))


def de_orden(db: Session, orden_id: int | None) -> Recepcion | None:
    return db.scalar(select(Recepcion).where(Recepcion.orden_id == orden_id)) if orden_id else None


def situacion_actual(db: Session, r: Recepcion) -> dict:
    """Las coincidencias recalculadas hoy (los datos del sistema pueden haber cambiado desde que se recibió)."""
    c = analizar(db, r.licencia_informada, r.patente_normalizada, r.telefono_normalizado, excluir_id=r.id)
    c["motivos"], c["avisos"] = motivos_revision(c), avisos(c)
    if r.licencia_id and r.licencia_id != c["licencia_id"]:
        lic = db.get(Licencia, r.licencia_id)
        c["avisos"].insert(0, f"Vinculada a mano a la licencia {lic.numero if lic else ''}.")
    return c


# ---------------------------------------------------------------- estados

TRANSICIONES = {
    ER.PENDIENTE: (ER.PARA_REVISAR, ER.LISTA, ER.CANCELADA),
    ER.PARA_REVISAR: (ER.LISTA, ER.CANCELADA),
    ER.LISTA: (ER.PARA_REVISAR, ER.CANCELADA),        # a «OT generada» solo con generar_ot
    ER.CANCELADA: (ER.PARA_REVISAR,),                  # reabrir: solo administrador, con motivo
    ER.OT_GENERADA: (),                                # final
}


def transiciones_posibles(r: Recepcion, actor: Usuario) -> list[str]:
    return [e for e in TRANSICIONES.get(r.estado, ()) if r.estado != ER.CANCELADA or actor.es_admin]


def _titular_de_licencia(db: Session, licencia_id: int | None) -> Entidad | None:
    if not licencia_id:
        return None
    lt = propiedad.titular_de(db, licencia_id)
    return db.get(Entidad, lt.entidad_id) if lt else None


def _cambiar(db: Session, r: Recepcion, nuevo: str, **valores) -> None:
    """UPDATE condicional: si otra persona cambió el estado mientras tanto, no se pisa."""
    anterior = r.estado
    hecho = db.execute(update(Recepcion).where(Recepcion.id == r.id, Recepcion.estado == anterior)
                       .values(estado=nuevo, actualizado_en=ahora(), **valores)).rowcount
    if hecho != 1:
        raise ErrorValidacion("La recepción cambió mientras tanto (otra persona la actualizó). Recargue la página.")
    db.refresh(r)


def cambiar_estado(db: Session, r: Recepcion, nuevo: str, motivo: str | None, actor: Usuario) -> Recepcion:
    motivo = texto_libre(motivo)
    if nuevo not in ER.TODOS:
        raise ErrorValidacion("Estado desconocido")
    if nuevo == ER.OT_GENERADA:
        raise ErrorValidacion("Para pasar a «OT generada» use el botón «Generar Orden de Trabajo».")
    if nuevo not in TRANSICIONES.get(r.estado, ()):
        raise ErrorValidacion(f"No se puede pasar de «{r.estado_legible}» a «{ER.ETIQUETAS[nuevo]}».")
    if r.estado == ER.CANCELADA:
        if not actor.es_admin:
            raise ErrorValidacion("Solo un administrador puede reabrir una recepción cancelada.")
        if not motivo:
            raise ErrorValidacion("Indique el motivo para reabrirla.")
    if nuevo == ER.CANCELADA and not motivo:
        raise ErrorValidacion("Indique el motivo de la cancelación.")
    if nuevo == ER.LISTA:
        if not r.licencia_id:
            raise ErrorValidacion("Primero vincule la recepción a una licencia cargada en SERMAR (si no existe, "
                                  "cárguela desde Licencias y después vincúlela).")
        if _titular_de_licencia(db, r.licencia_id) is None:
            raise ErrorValidacion("La licencia vinculada no tiene titular cargado: cárguelo antes de seguir.")
    anterior = r.estado
    valores: dict = {"revisado_por_id": actor.id, "revisado_en": ahora()}
    if nuevo == ER.CANCELADA:
        valores["motivo_cancelacion"] = motivo
    _cambiar(db, r, nuevo, **valores)
    _evento(db, r, EV.ESTADO, actor, anterior=anterior, nuevo=nuevo, detalle=motivo)
    auditoria.registrar(db, accion="recepcion.estado", usuario=actor, entidad_tipo="recepcion", entidad_id=r.id,
                        detalle={"antes": anterior, "despues": nuevo})
    return r


def _editable(r: Recepcion) -> None:
    if r.estado not in ER.ABIERTOS:
        raise ErrorValidacion(f"La recepción está «{r.estado_legible}»: ya no se modifica.")


# ---------------------------------------------------------------- acciones controladas

def vincular_licencia(db: Session, r: Recepcion, numero: str | None, actor: Usuario) -> Recepcion:
    """Vincula la recepción a una licencia EXISTENTE (no crea nada). Toma su titular vigente y, si la patente
    coincide con un vehículo en servicio de esa licencia, ese vehículo."""
    _editable(r)
    lic = buscar_licencia(db, numero)
    if lic is None:
        raise ErrorValidacion("No existe esa licencia. Si corresponde, cárguela desde Licencias y vuelva a intentar.")
    titular = _titular_de_licencia(db, lic.id)
    vehiculo = next((u.vehiculo for u in asignaciones.unidades_vigentes(db, lic.id)
                     if u.vehiculo is not None and u.vehiculo.patente_normalizada == r.patente_normalizada), None)
    antes = r.licencia.numero if r.licencia else None
    r.licencia_id, r.entidad_id = lic.id, titular.id if titular else None
    r.vehiculo_id = vehiculo.id if vehiculo else None
    r.revisado_por_id, r.revisado_en = actor.id, ahora()
    db.flush()
    _evento(db, r, EV.VINCULADA, actor, detalle=f"Licencia {antes or '(ninguna)'} → {lic.numero}"
            + ("" if vehiculo else " (la patente informada no coincide con sus vehículos en servicio)"))
    auditoria.registrar(db, accion="recepcion.vincular", usuario=actor, entidad_tipo="recepcion", entidad_id=r.id,
                        detalle={"licencia": [antes, lic.numero]})
    return r


def corregir_contacto(db: Session, r: Recepcion, telefono: str | None, motivo: str | None,
                      actor: Usuario) -> Recepcion:
    """Corrige el teléfono de contacto de esta operación (lo informado queda como constancia)."""
    if r.estado == ER.CANCELADA:
        raise ErrorValidacion("La recepción está cancelada: no se modifica.")
    numero = normalizar_telefono(telefono)
    if not numero:
        raise ErrorValidacion("El teléfono no es válido. Escriba el código de área y el número, por ejemplo "
                              "297 4990001 (sin 0 ni 15).")
    motivo = texto_libre(motivo)
    if not motivo:
        raise ErrorValidacion("Indique el motivo de la corrección del teléfono.")
    anterior = r.telefono_contacto
    if anterior == numero:
        raise ErrorValidacion("Es el mismo teléfono que ya tiene la recepción.")
    r.telefono_contacto = numero
    db.flush()
    _evento(db, r, EV.CONTACTO, actor, detalle=f"Contacto {anterior} → {numero}. Motivo: {motivo}")
    auditoria.registrar(db, accion="recepcion.contacto", usuario=actor, entidad_tipo="recepcion", entidad_id=r.id,
                        detalle={"telefono": [anterior, numero], "motivo": motivo})
    return r


def guardar_observaciones(db: Session, r: Recepcion, texto: str | None, actor: Usuario) -> Recepcion:
    nuevo = texto_libre(texto)
    if nuevo == r.observaciones_internas:
        raise ErrorValidacion("No cambió nada.")
    r.observaciones_internas = nuevo
    db.flush()
    _evento(db, r, EV.OBSERVACIONES, actor, detalle=nuevo or "(se borraron las observaciones)")
    return r


def telefono_a_ficha(db: Session, r: Recepcion, actor: Usuario) -> Entidad:
    """Caso «la ficha del titular no tiene teléfono»: una persona del taller decide incorporarlo.
    Nunca reemplaza un teléfono existente."""
    if r.estado == ER.CANCELADA:
        raise ErrorValidacion("La recepción está cancelada.")
    titular = db.get(Entidad, r.entidad_id) if r.entidad_id else None
    if titular is None:
        raise ErrorValidacion("La recepción no está vinculada a un titular.")
    if _telefonos_ficha(titular) or limpiar(titular.whatsapp) or limpiar(titular.telefono):
        raise ErrorValidacion("La ficha del titular ya tiene un teléfono: no se reemplaza desde la recepción. Si "
                              "corresponde cambiarlo, hágalo desde la ficha del cliente.")
    from app.services.tarifadas import guardar_telefono
    guardar_telefono(db, titular, r.telefono_contacto, actor)
    _evento(db, r, EV.TELEFONO_FICHA, actor,
            detalle=f"WhatsApp {r.telefono_contacto} incorporado a la ficha de {titular.nombre_completo}")
    return titular


# ---------------------------------------------------------------- orden de trabajo

def unidades_para_ot(db: Session, r: Recepcion) -> tuple[list, str]:
    """Unidades vigentes de la licencia vinculada y cuál preseleccionar (la de la patente, o la única)."""
    if not r.licencia_id:
        return [], ""
    unidades = asignaciones.unidades_vigentes(db, r.licencia_id)
    elegida = next((u for u in unidades if r.vehiculo_id and u.vehiculo_id == r.vehiculo_id), None)
    if elegida is None and len(unidades) == 1:
        elegida = unidades[0]
    return unidades, str(elegida.id) if elegida else ""


def generar_ot(db: Session, r: Recepcion, datos: dict, actor: Usuario) -> OrdenTrabajo:
    """Crea la orden con el mecanismo existente (ordenes.crear) y la vincula. Una sola vez por recepción."""
    from app.services import ordenes
    if r.orden_id is not None or r.estado == ER.OT_GENERADA:
        raise ErrorValidacion("Esta recepción ya generó su orden de trabajo.")
    if r.estado != ER.LISTA:
        raise ErrorValidacion("Primero revise la recepción y márquela como «Lista para generar OT».")
    lic = db.get(Licencia, r.licencia_id) if r.licencia_id else None
    if lic is None:
        raise ErrorValidacion("La recepción no está vinculada a una licencia.")
    tipo = datos.get("tipo") or TIPO_OT_DEFECTO
    if tipo not in TipoOrden.TODOS:
        raise ErrorValidacion("Elija el tipo de trabajo")
    unidades, defecto = unidades_para_ot(db, r)
    unidad = (datos.get("unidad") or "").strip() if "unidad" in datos else defecto
    if unidad and unidad not in {str(u.id) for u in unidades}:
        raise ErrorValidacion("La unidad elegida no es de la licencia vinculada.")
    nota = (f"Recepción digital N.º {r.id} del {r.creado_en:%d/%m/%Y %H:%M}. Entregó: {r.nombre_informado} "
            f"({r.relacion_legible}). WhatsApp de contacto: {r.telefono_contacto}.")
    orden = ordenes.crear(db, {"tipo": tipo, "licencia_numero": lic.numero, "unidad": unidad,
                               "observaciones": nota}, actor)
    momento = ahora()
    hecho = db.execute(update(Recepcion).where(Recepcion.id == r.id, Recepcion.estado == ER.LISTA,
                                               Recepcion.orden_id.is_(None))
                       .values(estado=ER.OT_GENERADA, orden_id=orden.id, ot_generada_en=momento,
                               ot_generada_por_id=actor.id, actualizado_en=momento)).rowcount
    if hecho != 1:          # otra persona la generó al mismo tiempo: la ruta revierte todo (también la orden)
        raise ErrorValidacion("Otra persona ya generó la orden de esta recepción. Recargue la página.")
    db.refresh(r)
    _evento(db, r, EV.OT_GENERADA, actor, anterior=ER.LISTA, nuevo=ER.OT_GENERADA, detalle=f"Orden {orden.numero}")
    auditoria.registrar(db, accion="recepcion.generar_ot", usuario=actor, entidad_tipo="recepcion", entidad_id=r.id,
                        detalle={"orden_id": orden.id, "numero": orden.numero})
    return orden


def desvincular_orden_eliminada(db: Session, orden_id: int, numero: str, actor: Usuario) -> None:
    """Lo llama ordenes.eliminar ANTES de borrar la orden: la recepción vuelve a «Lista para generar OT» y el
    historial lo registra (la recepción y sus datos se conservan)."""
    for r in db.scalars(select(Recepcion).where(Recepcion.orden_id == orden_id)):
        anterior = r.estado
        r.orden_id, r.ot_generada_en, r.ot_generada_por_id, r.estado = None, None, None, ER.LISTA
        db.flush()
        _evento(db, r, EV.OT_ELIMINADA, actor, anterior=anterior, nuevo=ER.LISTA,
                detalle=f"Se eliminó la orden {numero}: la recepción quedó lista para generar otra")
