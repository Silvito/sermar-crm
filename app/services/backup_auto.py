"""Backup automático en segundo plano (configurable desde settings)."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

from app.core.config import cargar_settings
from app.services.backup import create_backup, fecha_ultimo_backup

log = logging.getLogger("sermar.backup")


class BackupAutomatico:
    def __init__(self, intervalo_chequeo: float = 300, demora_inicial: float = 60):
        self._stop = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, name="backup-auto", daemon=True)
        self._chequeo, self._demora = intervalo_chequeo, demora_inicial

    def iniciar(self) -> None:
        self._hilo.start()

    def detener(self) -> None:
        self._stop.set()
        if self._hilo.is_alive():
            self._hilo.join(timeout=5)

    def _bucle(self) -> None:
        if self._stop.wait(self._demora):
            return
        while True:
            try:
                self.ejecutar_si_corresponde()
            except Exception:  # un fallo no debe tirar el sistema
                log.exception("Falló el backup automático")
            if self._stop.wait(self._chequeo):
                return

    @staticmethod
    def ejecutar_si_corresponde() -> bool:
        cfg = cargar_settings()
        if not cfg["backup_auto_activo"]:
            return False
        ultimo = fecha_ultimo_backup()
        if ultimo is None or datetime.now() - ultimo >= timedelta(hours=cfg["backup_auto_cada_horas"]):
            resultado = create_backup("auto")
            for aviso in resultado.advertencias:
                log.warning(aviso)
            return True
        return False
