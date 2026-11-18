@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Primero ejecute scripts\install.bat
  pause
  exit /b 1
)
echo.
echo  SERMAR - Cerrar la recepcion digital (formulario publico y tunel)
echo  SERMAR (run.bat) sigue funcionando.
echo.
".venv\Scripts\python.exe" scripts\recepcion.py detener
echo.
pause
