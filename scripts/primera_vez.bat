@echo off
chcp 65001 >nul <nul
title SERMAR - Preparar las actualizaciones
rem Se usa UNA vez, desde una copia descargada aparte (no desde la carpeta de SERMAR). Ver docs\actualizar_notebook.md
set "CARPETA=%~1"
if not defined CARPETA (
  echo.
  echo  Escriba la carpeta donde esta instalado SERMAR, o arrastrela a esta ventana, y presione Enter.
  set /p "CARPETA=Carpeta: "
)
if not defined CARPETA goto :mal
set "CARPETA=%CARPETA:"=%"
if not exist "%CARPETA%\.venv\Scripts\python.exe" goto :mal
"%CARPETA%\.venv\Scripts\python.exe" -X utf8 "%~dp0actualizar.py" primera-vez "%CARPETA%"
echo.
pause
exit /b
:mal
echo.
echo  Esa carpeta no tiene SERMAR instalado (falta .venv). No se cambio nada.
echo.
pause
exit /b 1
