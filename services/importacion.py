"""Importador de Excel/CSV (clientes, licencias, vehículos, equipos y precintos).

Reglas:
- El archivo subido se COPIA a data/imports; el original nunca se modifica.
- Los valores originales de cada fila se conservan tal cual en import_filas.datos.
- No se inventan datos: lo que falta queda vacío / fecha desconocida (NULL).
- Los duplicados y conflictos NO se importan automáticamente: quedan 'retenidas' para revisión.
- Dos titulares con el mismo nombre NO se fusionan: se crean separados y se avisa.
- Antes de importar se hace un backup; la importación es una única transacción (todo o nada).
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_rutas
from app.core.errores import ErrorBackup, ErrorValidacion
from app.core.texto import normalizar_codigo, normalizar_texto
from app.models import (Asignacion, Entidad, Equipo, ImportFila, ImportLote, Licencia, LicenciaTitular,
                        Precinto, PropiedadEquipo, Usuario, Vehiculo)
from app.models.importacion import EstadoFila, EstadoLote
from app.services import alertas, auditoria, equipos as svc_equipos
from app.services.backup import create_backup

CAMPOS = ("licencia", "id_reloj", "marca_reloj", "titular", "precinto", "auto_marca", "patente")
ETIQUETAS = {"licencia": "Licencia", "id_reloj": "ID_RELOJ", "marca_reloj": "Marca del reloj",
             "titular": "Titular", "precinto": "Precinto", "auto_marca": "Marca del auto", "patente": "Patente"}
OBLIGATORIOS = ("licencia",)
SINONIMOS = {
    "licencia": {"LICENCIA", "NLICENCIA", "NROLICENCIA", "NUMEROLICENCIA", "LIC"},
    "id_reloj": {"IDRELOJ", "RELOJ", "CHAPA", "NCHAPA", "IDTAXIMETRO"},
    "marca_reloj": {"MARCARELOJ", "MARCATAXIMETRO", "MARCAEQUIPO"},
    "titular": {"TITULAR", "NOMBRE", "CLIENTE", "PROPIETARIO", "APELLIDOYNOMBRE"},
    "precinto": {"PRECINTO", "NPRECINTO", "NROPRECINTO"},
    "auto_marca": {"AUTOMARCA", "MARCAAUTO", "AUTO", "VEHICULO", "MARCAVEHICULO"},
    "patente": {"PATENTE", "DOMINIO"},
}
EXTENSIONES = {".xlsx", ".csv"}
MAX_BYTES = 20 * 1024 * 1024
MAX_FILAS = 20000
_PATENTE_OK = (re.compile(r"^[A-Z]{3}\d{3}$"), re.compile(r"^[A-Z]{2}\d{3}[A-Z]{2}$"),
               re.compile(r"^\d{3}[A-Z]{3}$"), re.compile(r"^[A-Z]\d{3}[A-Z]{3}$"))


def _msg(nivel: str, codigo: str, texto: str) -> dict:
    return {"nivel": nivel, "codigo": codigo, "texto": texto}


# ----------------------------------------------------------------- archivo

def guardar_archivo(db: Session, nombre_original: str, contenido: bytes, usuario: Usuario) -> ImportLote:
    nombre = Path(nombre_original or "").name
    ext = Path(nombre).suffix.lower()
    if ext not in EXTENSIONES:
        raise ErrorValidacion("Solo se aceptan archivos .xlsx o .csv")
    if not contenido:
        raise ErrorValidacion("El archivo está vacío")
    if len(contenido) > MAX_BYTES:
        raise ErrorValidacion("El archivo supera los 20 MB")
    rutas = get_rutas()
    rutas.imports.mkdir(parents=True, exist_ok=True)
    seguro = re.sub(r"[^A-Za-z0-9._-]", "_", nombre)
    destino = rutas.imports / f"{datetime.now():%Y%m%d_%H%M%S}_{seguro}"
    destino.write_bytes(contenido)                       # copia de trabajo; el original queda intacto
    lote = ImportLote(archivo_nombre=nombre, archivo_ruta=str(destino.relative_to(rutas.data)),
                      archivo_sha256=hashlib.sha256(contenido).hexdigest(), creado_por_id=usuario.id)
    db.add(lote)
    db.flush()
    auditoria.registrar(db, accion="importacion.subir", usuario=usuario, entidad_tipo="import_lote",
                        entidad_id=lote.id, detalle={"archivo": nombre})
    return lote


def _ruta(lote: ImportLote) -> Path:
    return get_rutas().data / lote.archivo_ruta


def listar_hojas(lote: ImportLote) -> list[str]:
    ruta = _ruta(lote)
    if ruta.suffix.lower() == ".csv":
        return ["(CSV)"]
    from openpyxl import load_workbook
    wb = load_workbook(ruta, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _texto(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v)
    return s if s.strip() else None


def leer_hoja(lote: ImportLote, hoja: str | None) -> tuple[list[str], list[tuple[int, list[str | None]]]]:
    """-> (encabezados, [(número de fila en el archivo, valores)]). La fila 1 son los encabezados."""
    ruta = _ruta(lote)
    if ruta.suffix.lower() == ".csv":
        crudo = ruta.read_bytes()
        try:
            texto = crudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = crudo.decode("latin-1")
        try:
            dialecto = csv.Sniffer().sniff(texto[:4096], delimiters=",;\t")
        except csv.Error:
            dialecto = csv.excel
        filas = [[_texto(c) for c in fila] for fila in csv.reader(io.StringIO(texto), dialecto)]
    else:
        from openpyxl import load_workbook
        wb = load_workbook(ruta, read_only=True, data_only=True)
        try:
            if hoja not in wb.sheetnames:
                raise ErrorValidacion("La hoja elegida no existe en el archivo")
            filas = [[_texto(c) for c in fila] for fila in wb[hoja].iter_rows(values_only=True)]
        finally:
            wb.close()
    if not filas:
        raise ErrorValidacion("La hoja está vacía")
    if len(filas) > MAX_FILAS + 1:
        raise ErrorValidacion(f"La hoja tiene más de {MAX_FILAS} filas")
    encabezados = [(c or "").strip() for c in filas[0]]
    while encabezados and not encabezados[-1]:          # columnas vacías al final de la hoja
        encabezados.pop()
    return encabezados, [(i, f) for i, f in enumerate(filas[1:], start=2)]


def sugerir_mapeo(encabezados: list[str]) -> dict[str, int | None]:
    mapeo: dict[str, int | None] = {c: None for c in CAMPOS}
    for i, enc in enumerate(encabezados):
        clave = re.sub(r"[^A-Z0-9]", "", normalizar_texto(enc))
        for campo, sinonimos in SINONIMOS.items():
            if clave in sinonimos and mapeo[campo] is None:
                mapeo[campo] = i
    return mapeo


def vista_previa(lote: ImportLote, hoja: str | None, n: int = 8):
    enc, filas = leer_hoja(lote, hoja)
    return enc, filas[:n], len(filas), sugerir_mapeo(enc)


# ----------------------------------------------------------------- análisis

def _valor(fila: list, indice: int | None) -> str | None:
    if indice is None or indice >= len(fila):
        return None
    return fila[indice]


def analizar(db: Session, lote: ImportLote, hoja: str | None, mapeo: dict, usuario: Usuario) -> dict:
    """Valida todas las filas SIN tocar los datos reales. Guarda el resultado para revisión."""
    if lote.estado == EstadoLote.IMPORTADO:
        raise ErrorValidacion("Este archivo ya fue importado")
    mapeo = {c: (int(mapeo[c]) if mapeo.get(c) not in (None, "") else None) for c in CAMPOS}
    for c in OBLIGATORIOS:
        if mapeo[c] is None:
            raise ErrorValidacion(f"Falta indicar qué columna es «{ETIQUETAS[c]}»")
    usadas = [i for i in mapeo.values() if i is not None]
    if len(usadas) != len(set(usadas)):
        raise ErrorValidacion("Una misma columna no puede asignarse a dos campos")
    _, filas = leer_hoja(lote, hoja)

    registros = []
    for nro, valores in filas:
        crudo = {c: _valor(valores, mapeo[c]) for c in CAMPOS}
        limpio = {
            "licencia": " ".join((crudo["licencia"] or "").split()) or None,
            "id_reloj": " ".join((crudo["id_reloj"] or "").split()) or None,
            "marca_reloj": " ".join((crudo["marca_reloj"] or "").split()) or None,
            "titular": " ".join((crudo["titular"] or "").split()) or None,
            "precinto": " ".join((crudo["precinto"] or "").split()) or None,
            "auto_marca": " ".join((crudo["auto_marca"] or "").split()) or None,
            "patente": " ".join((crudo["patente"] or "").split()) or None,
        }
        registros.append({"fila": nro, "crudo": crudo, "c": limpio, "msgs": [], "estado": None,
                          "vacia": not any(limpio.values())})
    activos = [r for r in registros if not r["vacia"]]

    por_lic, por_pat, por_rel, por_tit, por_pre = (defaultdict(list) for _ in range(5))
    for r in activos:
        c = r["c"]
        if c["licencia"]:
            por_lic[c["licencia"]].append(r["fila"])
        if c["patente"] and normalizar_codigo(c["patente"]):
            por_pat[normalizar_codigo(c["patente"])].append(r["fila"])
        if c["id_reloj"] and normalizar_codigo(c["id_reloj"]):
            por_rel[normalizar_codigo(c["id_reloj"])].append(r["fila"])
        if c["titular"]:
            por_tit[normalizar_texto(c["titular"])].append(r["fila"])
        if c["precinto"] and normalizar_codigo(c["precinto"]):
            por_pre[normalizar_codigo(c["precinto"])].append(r["fila"])

    lic_existentes = set(db.scalars(select(Licencia.numero)))
    pat_existentes = set(db.scalars(select(Vehiculo.patente_normalizada).where(Vehiculo.patente_normalizada.is_not(None))))
    rel_existentes = set(db.scalars(select(Equipo.id_reloj_normalizado).where(Equipo.id_reloj_normalizado.is_not(None))))
    pre_existentes = set(db.scalars(select(Precinto.numero_normalizado).where(Precinto.numero_normalizado.is_not(None))))
    tit_existentes = set(db.scalars(select(Entidad.nombre_normalizado).where(Entidad.es_propia.is_(False))))

    def otras(lista, fila):
        return ", ".join(str(x) for x in lista if x != fila)

    for r in activos:
        c, m, fila = r["c"], r["msgs"], r["fila"]
        retener = existente = False
        if not c["licencia"]:
            m.append(_msg("error", "sin_licencia", "Falta el número de licencia."))
            retener = True
        elif len(por_lic[c["licencia"]]) > 1:
            m.append(_msg("error", "licencia_repetida", f"La licencia {c['licencia']} está repetida en el archivo "
                          f"(también en fila {otras(por_lic[c['licencia']], fila)})."))
            retener = True
        elif c["licencia"] in lic_existentes:
            m.append(_msg("info", "licencia_existente", f"La licencia {c['licencia']} ya está cargada en el sistema: se omite."))
            existente = True
        pat = normalizar_codigo(c["patente"])
        if pat:
            if len(por_pat[pat]) > 1:
                m.append(_msg("error", "patente_repetida", f"La patente {c['patente']} aparece en más de una fila "
                              f"(también en fila {otras(por_pat[pat], fila)})."))
                retener = True
            elif pat in pat_existentes and not existente:
                m.append(_msg("error", "patente_existente", f"La patente {c['patente']} ya existe en el sistema."))
                retener = True
            if not any(p.match(pat) for p in _PATENTE_OK):
                m.append(_msg("aviso", "patente_formato", f"Formato de patente inusual: «{c['patente']}»."))
        if retener or existente:
            r["estado"] = EstadoFila.RETENIDA if retener else EstadoFila.EXISTENTE
            continue
        rel = normalizar_codigo(c["id_reloj"])
        if c["id_reloj"]:
            if not c["id_reloj"].isdigit():
                m.append(_msg("aviso", "id_reloj_formato", f"ID_RELOJ con letras: «{c['id_reloj']}»."))
            if len(por_rel[rel]) > 1 or rel in rel_existentes:
                donde = f"en fila(s) {otras(por_rel[rel], fila)}" if len(por_rel[rel]) > 1 else "en el sistema"
                m.append(_msg("aviso", "id_reloj_repetido", f"El ID_RELOJ {c['id_reloj']} también figura {donde}. "
                              "Se importa como equipo separado para revisar."))
        elif c["precinto"] or c["marca_reloj"]:
            m.append(_msg("aviso", "sin_id_reloj", "Hay datos del reloj pero falta el ID_RELOJ: no se crea el equipo."))
        _, reconocida = svc_equipos.reconocer_marca(c["marca_reloj"])
        if not reconocida:
            m.append(_msg("aviso", "marca_dudosa", f"Marca del reloj no reconocida: «{c['marca_reloj']}». Se guarda tal cual."))
        if not c["titular"]:
            m.append(_msg("aviso", "sin_titular", "La licencia no tiene titular."))
        else:
            tn = normalizar_texto(c["titular"])
            if len(por_tit[tn]) > 1 or tn in tit_existentes:
                m.append(_msg("aviso", "titular_similar", f"Hay otro titular con el mismo nombre «{c['titular']}». "
                              "Se crea como persona separada: revise si es la misma."))
        pre = normalizar_codigo(c["precinto"])
        if pre and (len(por_pre[pre]) > 1 or pre in pre_existentes):
            m.append(_msg("aviso", "precinto_repetido", f"El precinto {c['precinto']} figura más de una vez."))
        if c["precinto"] and not c["id_reloj"]:
            m.append(_msg("aviso", "precinto_sin_reloj", "Hay precinto pero no ID_RELOJ: el precinto no se puede asociar."))
        r["estado"] = EstadoFila.ADVERTENCIA if any(x["nivel"] == "aviso" for x in m) else EstadoFila.OK

    db.execute(delete(ImportFila).where(ImportFila.lote_id == lote.id))
    conteo: dict[str, int] = defaultdict(int)
    for r in registros:
        estado = EstadoFila.VACIA if r["vacia"] else r["estado"]
        conteo[estado] += 1
        db.add(ImportFila(lote_id=lote.id, numero_fila=r["fila"], datos=r["crudo"], estado=estado,
                          mensajes=r["msgs"] or None))
    avisos: dict[str, int] = defaultdict(int)
    for r in activos:
        for x in r["msgs"]:
            avisos[x["codigo"]] += 1
    lote.hoja, lote.mapeo, lote.estado = hoja, mapeo, EstadoLote.ANALIZADO
    lote.resumen = {"total_filas": len(registros), "por_estado": dict(conteo), "por_codigo": dict(avisos)}
    auditoria.registrar(db, accion="importacion.analizar", usuario=usuario, entidad_tipo="import_lote",
                        entidad_id=lote.id, detalle=lote.resumen)
    return lote.resumen


# ----------------------------------------------------------------- confirmación

_ALERTAS_POR_CODIGO = {"id_reloj_formato": "equipo", "marca_dudosa": "equipo", "patente_formato": "vehiculo",
                       "titular_similar": "entidad", "sin_titular": "licencia", "precinto_repetido": "equipo"}


def confirmar(db: Session, lote: ImportLote, usuario: Usuario) -> dict:
    if lote.estado != EstadoLote.ANALIZADO:
        raise ErrorValidacion("Primero hay que analizar el archivo")
    filas = list(db.scalars(select(ImportFila).where(
        ImportFila.lote_id == lote.id, ImportFila.estado.in_([EstadoFila.OK, EstadoFila.ADVERTENCIA]))
        .order_by(ImportFila.numero_fila)))
    if not filas:
        raise ErrorValidacion("No hay filas listas para importar")

    try:                                   # 1) red de seguridad ANTES de tocar nada
        backup = create_backup("preimportacion")
    except ErrorBackup as exc:
        raise ErrorValidacion(f"No se importó: falló el backup previo ({exc.mensaje})") from exc
    lote_id, nombres = lote.id, backup.archivo_local.name

    try:                                   # 2) una sola transacción: todo o nada
        creadas = {"licencias": 0, "titulares": 0, "vehiculos": 0, "equipos": 0, "precintos": 0, "asignaciones": 0}
        for fila in filas:
            d = {k: " ".join((v or "").split()) or None for k, v in fila.datos.items()}
            codigos = {x["codigo"] for x in (fila.mensajes or [])}
            titular = None
            if d["titular"]:
                titular = Entidad(nombre=d["titular"].title(), origen="importado")
                db.add(titular)
                creadas["titulares"] += 1
            licencia = Licencia(numero=d["licencia"], origen="importado")
            db.add(licencia)
            db.flush()
            creadas["licencias"] += 1
            if titular:
                db.flush()
                db.add(LicenciaTitular(licencia_id=licencia.id, entidad_id=titular.id, origen="importado"))
            vehiculo = equipo = None
            if d["patente"] or d["auto_marca"]:
                vehiculo = Vehiculo(patente=d["patente"].upper() if d["patente"] else None,
                                    marca=d["auto_marca"].upper() if d["auto_marca"] else None, origen="importado")
                db.add(vehiculo)
                creadas["vehiculos"] += 1
            if d["id_reloj"]:
                marca, _ = svc_equipos.reconocer_marca(d["marca_reloj"])
                equipo = Equipo(id_reloj=d["id_reloj"].upper(), marca=marca, origen="importado")
                db.add(equipo)
                creadas["equipos"] += 1
            db.flush()
            if vehiculo or equipo:
                db.add(Asignacion(licencia_id=licencia.id, vehiculo_id=vehiculo.id if vehiculo else None,
                                  equipo_id=equipo.id if equipo else None, origen="importado",
                                  observaciones="Asignación inicial importada del Excel (fecha desconocida)."))
                creadas["asignaciones"] += 1
            if equipo and titular:                 # regla del taller: el titular es el dueño del taxímetro
                db.add(PropiedadEquipo(equipo_id=equipo.id, entidad_id=titular.id, origen="importado",
                                       motivo="Titular de la licencia asignada",
                                       observaciones="Propietario asumido por regla del taller (fecha desconocida)."))
            if equipo and d["precinto"]:
                db.add(Precinto(equipo_id=equipo.id, numero=d["precinto"], origen="importado",
                                observaciones="Último precinto conocido (importado). Fecha desconocida."))
                creadas["precintos"] += 1
            if equipo:
                svc_equipos.detectar_id_reloj_repetido(db, equipo)
            destinos = {"equipo": equipo, "vehiculo": vehiculo, "entidad": titular, "licencia": licencia}
            for x in fila.mensajes or []:
                tipo_ent = _ALERTAS_POR_CODIGO.get(x["codigo"])
                destino = destinos.get(tipo_ent) if tipo_ent else None
                if destino is not None:
                    if tipo_ent == "equipo" and x["codigo"] != "precinto_repetido":
                        destino.requiere_revision = True
                    alertas.crear_alerta(db, tipo=x["codigo"], entidad_tipo=tipo_ent, entidad_id=destino.id,
                                         descripcion=x["texto"], datos={"lote": lote_id, "fila": fila.numero_fila})
            fila.estado, fila.licencia_id = EstadoFila.IMPORTADA, licencia.id
        db.flush()
        lote.estado, lote.importado_en, lote.backup_previo = EstadoLote.IMPORTADO, datetime.now(), nombres
        resumen = dict(lote.resumen or {})
        resumen["importado"] = creadas
        lote.resumen = resumen
        auditoria.registrar(db, accion="importacion.confirmar", usuario=usuario, entidad_tipo="import_lote",
                            entidad_id=lote_id, detalle={"creado": creadas, "backup": nombres})
        db.commit()
    except Exception:
        db.rollback()
        raise
    return creadas


# ----------------------------------------------------------------- informe

def filas_para_informe(db: Session, lote_id: int, estados: tuple[str, ...]) -> list[ImportFila]:
    return list(db.scalars(select(ImportFila).where(ImportFila.lote_id == lote_id, ImportFila.estado.in_(estados))
                           .order_by(ImportFila.numero_fila)))


def informe_csv(db: Session, lote: ImportLote) -> bytes:
    """CSV (abre bien en Excel) con las filas que requieren atención y el motivo."""
    salida = io.StringIO()
    w = csv.writer(salida, delimiter=";")
    w.writerow(["fila_excel", "resultado", *[ETIQUETAS[c] for c in CAMPOS], "motivos"])
    estados = (EstadoFila.RETENIDA, EstadoFila.EXISTENTE, EstadoFila.ADVERTENCIA, EstadoFila.IMPORTADA)
    for f in filas_para_informe(db, lote.id, estados):
        if f.estado == EstadoFila.IMPORTADA and not any(m["nivel"] == "aviso" for m in (f.mensajes or [])):
            continue
        w.writerow([f.numero_fila, f.estado, *[f.datos.get(c) or "" for c in CAMPOS],
                    " | ".join(m["texto"] for m in (f.mensajes or []))])
    return ("\ufeff" + salida.getvalue()).encode("utf-8")
