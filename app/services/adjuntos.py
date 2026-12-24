"""Fotos y documentos adjuntos (data/uploads/<tipo>/<id>/<uuid>.<ext>). Se validan tipo, firma y tamaño."""
from __future__ import annotations

import hashlib
import mimetypes
import uuid
from pathlib import Path

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.core.config import get_rutas
from app.core.errores import ErrorValidacion
from app.models import Adjunto, Entidad, Equipo, OrdenTrabajo, Presupuesto, TransaccionEquipo, Usuario, Vehiculo
from app.models.constantes import CategoriaAdjunto
from app.services import auditoria
from app.services.comun import limpiar, texto_libre

DESTINOS = {"orden": OrdenTrabajo, "equipo": Equipo, "vehiculo": Vehiculo, "transaccion": TransaccionEquipo,
            "cliente": Entidad, "presupuesto": Presupuesto}
MAX_BYTES = 15 * 1024 * 1024
# extensión -> (firmas permitidas al comienzo del archivo, o None si no se verifica)
EXTENSIONES = {".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG\r\n\x1a\n",),
               ".gif": (b"GIF87a", b"GIF89a"), ".webp": (b"RIFF",), ".pdf": (b"%PDF",),
               ".txt": None, ".docx": (b"PK",), ".xlsx": (b"PK",)}
IMAGENES = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


_NUEVOS = "adjuntos_sin_confirmar"         # Session.info: archivos escritos por una transacción todavía abierta


@event.listens_for(Session, "after_commit")
def _confirmar_archivos(db: Session) -> None:
    db.info.pop(_NUEVOS, None)


@event.listens_for(Session, "after_rollback")
def _descartar_archivos(db: Session) -> None:
    """Si la transacción no se confirmó, los archivos que escribió no quedan sueltos en el disco."""
    borrar_archivos(db.info.pop(_NUEVOS, []))


def guardar(db: Session, tipo: str, entidad_id: int, nombre_original: str, contenido: bytes, actor: Usuario,
            categoria: str | None = None, descripcion: str | None = None) -> Adjunto:
    modelo = DESTINOS.get(tipo)
    if modelo is None or db.get(modelo, entidad_id) is None:
        raise ErrorValidacion("El registro al que se quiere adjuntar no existe")
    nombre = Path(nombre_original or "").name
    ext = Path(nombre).suffix.lower()
    if ext not in EXTENSIONES:
        raise ErrorValidacion("Tipo de archivo no permitido (use fotos, PDF, Word, Excel o texto)")
    if not contenido:
        raise ErrorValidacion("El archivo está vacío")
    if len(contenido) > MAX_BYTES:
        raise ErrorValidacion("El archivo supera los 15 MB")
    firmas = EXTENSIONES[ext]
    if firmas and not any(contenido.startswith(f) for f in firmas):
        raise ErrorValidacion("El contenido no corresponde a la extensión del archivo")
    if categoria not in CategoriaAdjunto.TODOS:
        categoria = CategoriaAdjunto.FOTO if ext in IMAGENES else CategoriaAdjunto.DOCUMENTO
    rutas = get_rutas()
    relativa = Path(tipo) / str(entidad_id) / f"{uuid.uuid4().hex}{ext}"
    destino = rutas.uploads / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)
    db.info.setdefault(_NUEVOS, []).append(destino)
    destino.write_bytes(contenido)
    adj = Adjunto(entidad_tipo=tipo, entidad_id=entidad_id, categoria=categoria, nombre_original=nombre[:255],
                  ruta_relativa=relativa.as_posix(), mime_type=mimetypes.guess_type(nombre)[0],
                  tamano_bytes=len(contenido), sha256=hashlib.sha256(contenido).hexdigest(),
                  descripcion=texto_libre(descripcion), creado_por_id=actor.id)
    db.add(adj)
    db.flush()
    auditoria.registrar(db, accion="adjunto.subir", usuario=actor, entidad_tipo=tipo, entidad_id=entidad_id,
                        detalle={"archivo": nombre, "bytes": len(contenido)})
    return adj


def ruta_absoluta(adj: Adjunto) -> Path:
    base = get_rutas().uploads.resolve()
    ruta = (base / adj.ruta_relativa).resolve()
    if base not in ruta.parents:
        raise ErrorValidacion("Ruta de archivo inválida")
    return ruta


def eliminar(db: Session, adj: Adjunto, actor: Usuario) -> None:
    ruta = ruta_absoluta(adj)
    auditoria.registrar(db, accion="adjunto.eliminar", usuario=actor, entidad_tipo=adj.entidad_tipo,
                        entidad_id=adj.entidad_id, detalle={"archivo": adj.nombre_original, "sha256": adj.sha256})
    db.delete(adj)
    db.flush()
    ruta.unlink(missing_ok=True)


def listar(db: Session, tipo: str, entidad_id: int) -> list[Adjunto]:
    return list(db.scalars(select(Adjunto).where(Adjunto.entidad_tipo == tipo, Adjunto.entidad_id == entidad_id)
                           .order_by(Adjunto.id.desc())))


def eliminar_todos(db: Session, tipo: str, entidad_id: int) -> list[Path]:
    """Borra los registros de adjuntos de un documento y devuelve las rutas de los archivos.
    Los archivos se borran con borrar_archivos() DESPUÉS de confirmar la transacción (si algo falla, no se pierde nada)."""
    rutas = []
    for adj in listar(db, tipo, entidad_id):
        rutas.append(ruta_absoluta(adj))
        db.delete(adj)
    db.flush()
    return rutas


def borrar_archivos(rutas: list[Path]) -> None:
    for ruta in rutas:
        ruta.unlink(missing_ok=True)
        try:
            ruta.parent.rmdir()          # si la carpeta de ese documento quedó vacía, se limpia
        except OSError:
            pass
