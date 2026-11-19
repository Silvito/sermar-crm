@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute scripts\install.bat
  pause
  exit /b 1
)
title SERMAR - Recepcion digital
echo.
echo  SERMAR - Recepcion digital (formulario publico del QR)
echo  Abre el formulario publico (solo en esta PC, 127.0.0.1:8001) y lo publica en Internet con Tailscale Funnel.
echo  NO abre ni publica SERMAR (puerto 8000): eso es run.bat.
echo  Ademas, la recepcion tiene que estar HABILITADA en SERMAR (Recepciones - Recepcion digital).
echo  Para cerrar: Ctrl+C en esta ventana, o stop_recepcion.bat.
echo.
".venv\Scripts\python.exe" scripts\recepcion.py iniciar %*
echo.
pause
