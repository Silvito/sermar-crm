"""Supervisor para las PRUEBAS: el mismo de producción, con Tailscale SIMULADO inyectado desde código.

Es la única forma de usar el Tailscale simulado: scripts/recepcion.py (producción) no tiene ninguna opción para
cambiar el programa, y settings.json / los backups tampoco. Nunca se ejecuta el Tailscale real. Uso:
  supervisor_prueba.py [--sin-tunel] [--demora SEGUNDOS] [--ignorar-cierre] [--pausa PUNTO ...]

--pausa PUNTO (antes_instancia | grupo | antes_servidor | antes_tunel): al llegar a ese punto del arranque escribe
«llego_PUNTO» en la carpeta SERMAR_PRUEBA_PAUSAS y espera a que la prueba cree «seguir_PUNTO» (máximo 60 s). Así las
carreras entre iniciar y detener se reproducen siempre igual, sin depender de demoras.
"""
import argparse
import os
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from app.services.servicio_recepcion import Supervisor  # noqa: E402

TAILSCALE_FALSO = Path(__file__).with_name("tailscale_falso.py")


def pausas(nombres: list[str]):
    carpeta = Path(os.environ.get("SERMAR_PRUEBA_PAUSAS") or ".")

    def punto(nombre: str) -> None:
        if nombre not in nombres:
            return
        (carpeta / f"llego_{nombre}").write_text("", encoding="utf-8")
        limite = time.monotonic() + 60
        while not (carpeta / f"seguir_{nombre}").exists() and time.monotonic() < limite:
            time.sleep(0.05)
    return punto


def main() -> int:
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--sin-tunel", action="store_true")
    p.add_argument("--demora", type=float, default=0)
    p.add_argument("--ignorar-cierre", action="store_true")
    p.add_argument("--pausa", action="append", default=[])
    a = p.parse_args()
    # Intérprete BASE (no el lanzador del .venv): así el proceso de Funnel que queda corriendo es exactamente el que
    # lanzó el supervisor, como pasa con tailscale.exe (la verificación de identidad se aplica igual).
    base = getattr(sys, "_base_executable", sys.executable)
    return Supervisor(sin_tunel=a.sin_tunel, salida=lambda t: print(t, flush=True),
                      _tailscale_prueba=[base, "-I", str(TAILSCALE_FALSO)], _demora_arranque=a.demora,
                      _ignorar_cierre=a.ignorar_cierre, _punto=pausas(a.pausa)).iniciar()


if __name__ == "__main__":
    sys.exit(main())
