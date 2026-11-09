@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute scripts\install.bat
  pause
  exit /b 1
)
echo.
echo  SERMAR - Gestion integral de taller
echo  Abra en esta PC:   http://localhost:8000
echo  Desde otro equipo: http://IP-DE-ESTA-PC:8000   (vea la IP con "ipconfig")
echo  Para cerrar el sistema cierre esta ventana.
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:crear_app --factory --host 0.0.0.0 --port 8000
pause
