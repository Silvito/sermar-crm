@echo off
chcp 65001 >nul
cd /d "%~dp0.."
where py >nul 2>nul && (py -3.11 -m venv .venv 2>nul || py -3 -m venv .venv) || python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  echo No se pudo crear el entorno. Instale Python 3.11 o superior desde python.org
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Instalacion terminada. Siguiente paso: crear el primer administrador:
echo     scripts\sermar.bat crear-admin
pause
