"""Recepción digital: abrir y cerrar el formulario público y su publicación con Tailscale Funnel (independiente de
SERMAR).

Uso (en Windows: run_recepcion.bat / stop_recepcion.bat):
  iniciar [--sin-tunel]     abre el servidor público (127.0.0.1:8001) y Tailscale Funnel; Ctrl+C cierra los dos
  detener                   cierra los dos desde otra ventana
  estado                    muestra si están funcionando y si la recepción está habilitada en SERMAR

--sin-tunel: solo para probar en esta PC (http://127.0.0.1:8001/recepcion); no publica nada en Internet.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import servicio_recepcion as svc  # noqa: E402


def main(argv=None) -> int:
    if not sys.stdout.isatty():           # salida a un archivo o tubería: UTF-8 (en la ventana ya se ve bien)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Recepción digital de SERMAR")
    sub = parser.add_subparsers(dest="comando", required=True)
    iniciar = sub.add_parser("iniciar")
    iniciar.add_argument("--sin-tunel", action="store_true")
    detener = sub.add_parser("detener")
    detener.add_argument("--espera", type=float, default=30, help=argparse.SUPPRESS)
    sub.add_parser("estado")
    args = parser.parse_args(argv)
    if args.comando == "iniciar":
        return svc.Supervisor(sin_tunel=args.sin_tunel, salida=lambda t: print(t, flush=True)).iniciar()
    if args.comando == "detener":
        return svc.detener(salida=lambda t: print(t, flush=True), espera=max(1.0, min(args.espera, 120.0)))
    e = svc.estado_procesos()
    print(f"Formulario público: {'funcionando' if e['servidor'] else 'detenido'} (127.0.0.1:{e['puerto']})")
    print(f"Túnel: {e['tunel_texto']}")
    print(f"Dirección del QR: {e['direccion']['url'] or 'sin verificar'}")
    print(f"Habilitada en SERMAR: {'sí' if svc.habilitada() else 'no'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
