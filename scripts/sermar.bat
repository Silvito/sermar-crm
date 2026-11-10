@echo off
chcp 65001 >nul
set "RAIZ=%~dp0.."
if not exist "%RAIZ%\.venv\Scripts\python.exe" (
  echo No se encontro el entorno de Python. Ejecute primero scripts\install.bat
  pause
  exit /b 1
)
if "%~1"=="" (
  echo Falta indicar que hacer. Ejemplos:
  echo    sermar.bat crear-admin
  echo    sermar.bat backup
  echo    sermar.bat estado
  pause
  exit /b 1
)
"%RAIZ%\.venv\Scripts\python.exe" "%~dp0sermar.py" %*
if errorlevel 1 pause
