import json
import shutil
import sqlite3
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core import db as dbmod
from app.core.config import guardar_settings
from app.core.errores import ErrorBackup
from app.models import Entidad
from app.services import backup as bk


def agregar_entidad(nombre):
    with dbmod.session_scope() as s:
        s.add(Entidad(nombre=nombre, apellido="Prueba"))


def nombres_entidades():
    with dbmod.get_sessionmaker()() as s:
        return sorted(e.nombre for e in s.scalars(select(Entidad)))


def foto(sistema, nombre="a.jpg", contenido=b"\xff\xd8datos"):
    ruta = sistema.uploads / "fotos" / "equipo" / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    return ruta


def test_backup_contenido_y_manifest(sistema):
    foto(sistema)
    guardar_settings({"sesion_horas": 8})
    sistema.secret_file.write_text("super-secreta")
    r = bk.create_backup("manual")
    assert r.archivo_local.name.startswith("sermar_backup_") and r.archivo_local.suffix == ".zip"
    with zipfile.ZipFile(r.archivo_local) as zf:
        nombres = set(zf.namelist())
        m = json.loads(zf.read("manifest.json"))
    assert {"manifest.json", "database/sermar.db", "uploads/fotos/equipo/a.jpg", "config/settings.json"} <= nombres
    assert not any("secret" in n for n in nombres)          # la clave de sesiones no viaja en backups
    assert m["schema_revision"] and m["formato"] == 1
    assert bk.verificar_backup(r.archivo_local).ok
    assert not list(sistema.backups.glob("*.part"))


def test_backup_con_base_en_uso_es_consistente(sistema):
    for i in range(30):
        agregar_entidad(f"N{i}")
    con = sqlite3.connect(sistema.db_file)               # conexión abierta con escritura pendiente
    r = bk.create_backup("manual")
    con.close()
    assert bk.verificar_backup(r.archivo_local).ok


def test_aviso_si_solo_queda_en_la_notebook(sistema):
    r = bk.create_backup("manual")
    assert r.solo_local and any("solamente en la notebook" in a for a in r.advertencias)


def test_copia_externa_disponible(sistema, tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()
    guardar_settings({"backup_dir_externo": str(usb)})
    r = bk.create_backup("manual")
    assert not r.solo_local and r.advertencias == []
    assert r.archivo_externo.read_bytes() == r.archivo_local.read_bytes()
    assert {i.ubicacion for i in bk.listar_backups()} == {"local", "externo"}


def test_unidad_externa_ausente_avisa(sistema, tmp_path):
    guardar_settings({"backup_dir_externo": str(tmp_path / "unidad_desconectada" / "SERMAR")})
    r = bk.create_backup("manual")
    assert r.solo_local and not r.externo.disponible
    assert any("solamente en la notebook" in a for a in r.advertencias)
    assert not (tmp_path / "unidad_desconectada").exists()    # no inventa unidades


def test_verificacion_detecta_alteraciones(sistema, tmp_path):
    foto(sistema)
    original = bk.create_backup("manual").archivo_local
    alterado = tmp_path / "alterado.zip"
    with zipfile.ZipFile(original) as zin, zipfile.ZipFile(alterado, "w") as zout:
        for item in zin.infolist():
            datos = zin.read(item.filename)
            if item.filename.endswith("a.jpg"):
                datos = b"manipulado"
            zout.writestr(item.filename, datos)
    v = bk.verificar_backup(alterado)
    assert not v.ok and any("no coincide" in e for e in v.errores)


def test_verificacion_rechaza_basura_y_rutas_peligrosas(sistema, tmp_path):
    feo = tmp_path / "feo.zip"
    feo.write_bytes(b"no soy un zip")
    assert not bk.verificar_backup(feo).ok
    peligroso = tmp_path / "peligroso.zip"
    with zipfile.ZipFile(peligroso, "w") as zf:
        zf.writestr("../../escape.txt", "x")
        zf.writestr("manifest.json", json.dumps({
            "aplicacion": "SERMAR", "formato": 1, "schema_revision": "0001",
            "archivos": [{"ruta": "../../escape.txt", "sha256": "0", "bytes": 1},
                         {"ruta": "database/sermar.db", "sha256": "0", "bytes": 0}]}))
    v = bk.verificar_backup(peligroso)
    assert not v.ok and any("insegura" in e for e in v.errores)


def test_restaurar_exige_confirmacion_y_no_toca_nada(sistema):
    r = bk.create_backup("manual")
    agregar_entidad("Posterior")
    with pytest.raises(ErrorBackup, match="confirmación"):
        bk.restaurar_backup(r.archivo_local, confirmar=False)
    assert "Posterior" in nombres_entidades()


def test_restauracion_completa(sistema):
    agregar_entidad("Original")
    f = foto(sistema, "uno.jpg", b"contenido-original")
    respaldo = bk.create_backup("manual").archivo_local

    agregar_entidad("Despues del backup")                  # cambios posteriores...
    f.write_bytes(b"modificado")
    foto(sistema, "nuevo.jpg")

    resultado = bk.restaurar_backup(respaldo, confirmar=True)

    assert "Despues del backup" not in nombres_entidades() and "Original" in nombres_entidades()
    assert (sistema.uploads / "fotos" / "equipo" / "uno.jpg").read_bytes() == b"contenido-original"
    assert not (sistema.uploads / "fotos" / "equipo" / "nuevo.jpg").exists()
    # backup de seguridad previo, con los datos que había antes de restaurar
    assert resultado.backup_seguridad and resultado.backup_seguridad.archivo_local.name.startswith("sermar_prerestore_")
    assert bk.verificar_backup(resultado.backup_seguridad.archivo_local).ok
    assert not list(sistema.tmp.glob("antes_*")) and not list(sistema.tmp.glob("restore_*"))


def test_restaurar_desde_unidad_externa(sistema, tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()
    guardar_settings({"backup_dir_externo": str(usb)})
    agregar_entidad("Guardada")
    r = bk.create_backup("manual")
    copia = r.archivo_externo
    agregar_entidad("Mas tarde")
    bk.restaurar_backup(copia, confirmar=True)
    assert "Mas tarde" not in nombres_entidades() and "Guardada" in nombres_entidades()


def test_restauracion_en_otra_pc_vacia(sistema, tmp_path, monkeypatch):
    """Migración: se restaura el ZIP en una instalación nueva, sin datos previos."""
    agregar_entidad("Cliente real")
    foto(sistema, "x.jpg", b"123")
    zip_origen = shutil.copy(bk.create_backup("manual").archivo_local, tmp_path / "llevar.zip")

    from app.core import config
    dbmod.reset_engine()
    monkeypatch.setenv("SERMAR_DATA_DIR", str(tmp_path / "pc_nueva"))
    config.get_rutas.cache_clear()
    nuevas = config.get_rutas()

    bk.restaurar_backup(zip_origen, confirmar=True)
    assert nuevas.db_file.exists() and "Cliente real" in nombres_entidades()
    assert (nuevas.uploads / "fotos" / "equipo" / "x.jpg").read_bytes() == b"123"


def test_restauracion_fallida_deja_todo_como_estaba(sistema, monkeypatch):
    agregar_entidad("Intacto")
    respaldo = bk.create_backup("manual").archivo_local
    agregar_entidad("Actual")

    def explota():
        raise RuntimeError("fallo simulado de migración")

    monkeypatch.setattr(bk, "upgrade_to_head", explota)
    with pytest.raises(ErrorBackup, match="datos actuales se conservaron"):
        bk.restaurar_backup(respaldo, confirmar=True)
    assert {"Intacto", "Actual"} <= set(nombres_entidades())


def test_retencion_de_automaticos(sistema):
    guardar_settings({"backup_retencion_auto": 3})
    for _ in range(5):
        bk.create_backup("auto")
    bk.create_backup("manual")
    tipos = [i.tipo for i in bk.listar_backups()]
    assert tipos.count("auto") == 3 and tipos.count("manual") == 1   # los manuales no se purgan


def test_resolver_nombre_no_permite_rutas(sistema):
    with pytest.raises(ErrorBackup):
        bk.resolver_backup_por_nombre("../../etc/passwd")
    with pytest.raises(ErrorBackup):
        bk.resolver_backup_por_nombre("no_existe.zip")


def test_backup_automatico_segun_configuracion(sistema):
    from app.services.backup_auto import BackupAutomatico
    assert BackupAutomatico.ejecutar_si_corresponde() is True       # nunca hubo backup
    assert BackupAutomatico.ejecutar_si_corresponde() is False      # reciente: no repite
    guardar_settings({"backup_auto_activo": False})
    assert BackupAutomatico.ejecutar_si_corresponde() is False
