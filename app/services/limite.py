"""Límite de solicitudes del formulario público (en memoria, por proceso).

Ventanas deslizantes por clave (IP del visitante) y una global (protege aunque todas las IP se vean iguales, p. ej.
detrás de un túnel mal configurado). Se reinicia al reiniciar el servidor: es una barrera contra abusos, no un
registro. No guarda datos personales: solo marcas de tiempo.
"""
from __future__ import annotations

import threading
import time
from collections import deque


class Limite:
    def __init__(self, maximo: int, segundos: float, maximo_global: int | None = None):
        self.maximo, self.segundos, self.maximo_global = maximo, segundos, maximo_global
        self._por_clave: dict[str, deque] = {}
        self._global: deque = deque()
        self._lock = threading.Lock()

    def _purgar(self, cola: deque, ahora: float) -> None:
        while cola and ahora - cola[0] > self.segundos:
            cola.popleft()

    def permitir(self, clave: str | None) -> bool:
        """Registra un intento. False si se superó el límite (y entonces no lo cuenta). Sin clave (no hay una IP
        confiable) se aplica solo el límite global: nunca se junta a todos en una misma «IP»."""
        ahora = time.monotonic()
        with self._lock:
            self._purgar(self._global, ahora)
            if self.maximo_global and len(self._global) >= self.maximo_global:
                return False
            if clave is not None:
                cola = self._por_clave.setdefault(clave, deque())
                self._purgar(cola, ahora)
                if len(cola) >= self.maximo:
                    return False
                cola.append(ahora)
            self._global.append(ahora)
            if len(self._por_clave) > 5000:                   # no crecer sin límite
                for k in [k for k, c in self._por_clave.items() if not c][:2500]:
                    del self._por_clave[k]
            return True


class ProteccionFormulario:
    """Lo que usa el formulario público de una aplicación (una instancia por aplicación)."""

    def __init__(self):
        self.vistas = Limite(maximo=60, segundos=600, maximo_global=1200)   # cargar el formulario
        self.revisiones = Limite(maximo=20, segundos=600, maximo_global=300)  # pasar a la revisión
        self.envios = Limite(maximo=5, segundos=600, maximo_global=60)      # recepciones guardadas
        # El uso único de cada comprobante lo garantiza la BASE (recepciones.comprobante_sha256 único), dentro de la
        # misma transacción que guarda la recepción: un error no lo consume y sobrevive a un reinicio.
