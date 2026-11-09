"""Herramientas de administración de SERMAR.

Uso (en Windows:  scripts\\sermar.bat <comando>):
  crear-admin [--usuario U] [--nombre N] [--rol administrador|operador]
  reset-password --usuario U
  estado
  backup
  listar-backups
  verificar-backup RUTA_ZIP
  restaurar RUTA_ZIP [--con-configuracion]
  config-backup [--externo RUTA | --sin-externo] [--auto si|no] [--cada-horas N] [--retencion N]
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import APP_VERSION, cargar_settings, get_rutas, guardar_settings  # noqa: E402
from app.core.db import session_scope  # noqa: E402
from app.core.errores import SermarError  # noqa: E402
from app.models import Usuario  # noqa: E402
from app.models.constantes import Rol  # noqa: E402
from app.services import usuarios as svc_usuarios  # noqa: E402
from app.services.backup import (create_backup, estado_destino_externo, listar_backups,  # noqa: E402
                                 restaurar_backup, verificar_backup)
from app.services.inicializacion import inicializar_sistema  # noqa: E402


def _pedir_password() -> str:
    while True:
        p1 = getpass.getpass("Contraseña: ")
        if p1 != getpass.getpass("Repetir contraseña: "):
            print("No coinciden, intente de nuevo.")
            continue
        return p1


def _mostrar_resultado_backup(r) -> None:
    print(f"Backup local:   {r.archivo_local}")
    print(f"Copia externa:  {r.archivo_externo or '— NO —'}")
    for aviso in r.advertencias:
        print(f"AVISO: {aviso}")


def cmd_crear_admin(a) -> None:
    inicializar_sistema()
    usuario = a.usuario or input("Usuario: ")
    nombre = a.nombre or input("Nombre y apellido: ")
    with session_scope() as db:
        svc_usuarios.crear_usuario(db, username=usuario, password=_pedir_password(),
                                   nombre_completo=nombre, rol=a.rol)
    print(f"Usuario '{usuario}' creado ({a.rol}).")


def cmd_reset_password(a) -> None:
    inicializar_sistema()
    with session_scope() as db:
        u = db.scalar(select(Usuario).where(Usuario.username == a.usuario.strip().lower()))
        if not u:
            raise SermarError("No existe ese usuario")
        svc_usuarios.cambiar_password(db, u, _pedir_password())
    print("Contraseña actualizada. Las sesiones abiertas de ese usuario se cerraron.")


def cmd_estado(_a) -> None:
    inicializar_sistema()
    rutas = get_rutas()
    ext = estado_destino_externo()
    with session_scope() as db:
        usuarios = db.scalars(select(Usuario)).all()
    print(f"SERMAR {APP_VERSION}\nDatos:  {rutas.data}\nBase:   {rutas.db_file}")
    print("Usuarios: " + (", ".join(f"{u.username} ({u.rol})" for u in usuarios) or "ninguno (use crear-admin)"))
    print(f"Backup externo: {ext.ruta if ext.disponible else (ext.mensaje)}")
    bks = listar_backups()
    print(f"Backups: {len(bks)}; último: {bks[0].nombre if bks else '—'}")


def cmd_backup(_a) -> None:
    _mostrar_resultado_backup(create_backup("manual"))


def cmd_listar(_a) -> None:
    for b in listar_backups():
        print(f"{b.fecha:%Y-%m-%d %H:%M}  {b.ubicacion:8} {b.tipo:12} {b.bytes/1e6:8.1f} MB  {b.ruta}")


def cmd_verificar(a) -> None:
    v = verificar_backup(a.ruta)
    if v.ok:
        print("Backup VÁLIDO.")
    else:
        print("Backup NO válido:")
        for e in v.errores:
            print(" -", e)
        sys.exit(1)


def cmd_restaurar(a) -> None:
    v = verificar_backup(a.ruta)
    if not v.ok:
        raise SermarError("El backup no es válido: " + "; ".join(v.errores))
    m = v.manifest or {}
    print(f"Backup del {m.get('creado_en')} (equipo {m.get('equipo')}), {len(m.get('archivos', []))} archivos.")
    print("ATENCIÓN: esto REEMPLAZA todos los datos actuales (se hace antes un backup de seguridad).")
    if input("Escriba RESTAURAR para continuar: ").strip() != "RESTAURAR":
        print("Cancelado. No se modificó nada.")
        return
    r = restaurar_backup(a.ruta, confirmar=True, con_configuracion=a.con_configuracion)
    print("Restauración completada.")
    if r.backup_seguridad:
        print(f"Backup de seguridad previo: {r.backup_seguridad.archivo_local}")


def cmd_config_backup(a) -> None:
    cambios: dict = {}
    if a.externo:
        cambios["backup_dir_externo"] = a.externo
    if a.sin_externo:
        cambios["backup_dir_externo"] = ""
    if a.auto:
        cambios["backup_auto_activo"] = a.auto == "si"
    if a.cada_horas:
        cambios["backup_auto_cada_horas"] = a.cada_horas
    if a.retencion:
        cambios["backup_retencion_auto"] = a.retencion
    if cambios:
        guardar_settings(cambios)
    for clave, valor in cargar_settings().items():
        print(f"{clave}: {valor}")
    e = estado_destino_externo()
    print("Destino externo:", "disponible" if e.disponible else e.mensaje)


def main() -> None:
    p = argparse.ArgumentParser(prog="sermar", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    c = sub.add_parser("crear-admin"); c.add_argument("--usuario"); c.add_argument("--nombre")
    c.add_argument("--rol", default=Rol.ADMIN, choices=Rol.TODOS); c.set_defaults(fn=cmd_crear_admin)
    c = sub.add_parser("reset-password"); c.add_argument("--usuario", required=True); c.set_defaults(fn=cmd_reset_password)
    sub.add_parser("estado").set_defaults(fn=cmd_estado)
    sub.add_parser("backup").set_defaults(fn=cmd_backup)
    sub.add_parser("listar-backups").set_defaults(fn=cmd_listar)
    c = sub.add_parser("verificar-backup"); c.add_argument("ruta"); c.set_defaults(fn=cmd_verificar)
    c = sub.add_parser("restaurar"); c.add_argument("ruta"); c.add_argument("--con-configuracion", action="store_true")
    c.set_defaults(fn=cmd_restaurar)
    c = sub.add_parser("config-backup"); c.add_argument("--externo"); c.add_argument("--sin-externo", action="store_true")
    c.add_argument("--auto", choices=("si", "no")); c.add_argument("--cada-horas", type=int)
    c.add_argument("--retencion", type=int); c.set_defaults(fn=cmd_config_backup)
    args = p.parse_args()
    try:
        args.fn(args)
    except SermarError as exc:
        print(f"ERROR: {exc.mensaje}")
        sys.exit(1)


if __name__ == "__main__":
    main()
