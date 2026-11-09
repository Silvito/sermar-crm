from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import requiere_admin, verificar_csrf
from app.core.config import cargar_settings, guardar_settings
from app.core.db import get_db
from app.core.errores import ErrorBackup, ErrorValidacion
from app.models import Usuario
from app.schemas.backup import ConfigBackupIn
from app.services import auditoria
from app.services.backup import (create_backup, estado_destino_externo, listar_backups,
                                 resolver_backup_por_nombre, verificar_backup)

router = APIRouter(prefix="/api/backups", tags=["backups"])


def _estado_externo() -> dict:
    e = estado_destino_externo()
    return {"configurado": e.configurado, "disponible": e.disponible,
            "ruta": str(e.ruta) if e.ruta else None, "mensaje": e.mensaje}


@router.get("")
def listar(_: Usuario = Depends(requiere_admin)):
    return {
        "externo": _estado_externo(),
        "configuracion": cargar_settings(),
        "backups": [{"nombre": b.nombre, "ubicacion": b.ubicacion, "tipo": b.tipo, "bytes": b.bytes,
                     "fecha": b.fecha.isoformat(timespec="seconds")} for b in listar_backups()],
    }


@router.post("", dependencies=[Depends(verificar_csrf)])
def crear(usuario: Usuario = Depends(requiere_admin), db: Session = Depends(get_db)):
    try:
        r = create_backup("manual")
    except ErrorBackup as exc:
        raise HTTPException(500, exc.mensaje) from exc
    auditoria.registrar(db, accion="backup.crear", usuario=usuario, detalle={
        "archivo": r.archivo_local.name, "copia_externa": r.archivo_externo is not None})
    db.commit()
    return {"archivo": r.archivo_local.name, "copia_externa": r.archivo_externo is not None,
            "solo_en_la_notebook": r.solo_local, "advertencias": r.advertencias}


@router.post("/{nombre}/verificar", dependencies=[Depends(verificar_csrf)])
def verificar(nombre: str, _: Usuario = Depends(requiere_admin)):
    try:
        ruta = resolver_backup_por_nombre(nombre)
    except ErrorBackup as exc:
        raise HTTPException(404, exc.mensaje) from exc
    v = verificar_backup(ruta)
    return {"ok": v.ok, "errores": v.errores}


@router.put("/configuracion", dependencies=[Depends(verificar_csrf)])
def configurar(datos: ConfigBackupIn, usuario: Usuario = Depends(requiere_admin),
               db: Session = Depends(get_db)):
    cambios = datos.model_dump(exclude_none=True)
    try:
        guardar_settings(cambios)
    except ErrorValidacion as exc:
        raise HTTPException(422, exc.mensaje) from exc
    auditoria.registrar(db, accion="backup.configurar", usuario=usuario, detalle=cambios)
    db.commit()
    return {"configuracion": cargar_settings(), "externo": _estado_externo()}
