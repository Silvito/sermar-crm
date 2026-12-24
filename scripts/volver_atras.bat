@echo off
chcp 65001 >nul <nul
cd /d "%~dp0.."
title SERMAR - Volver a la version anterior
rem Todo va en un solo bloque: Windows lo lee entero antes de empezar, asi que no importa si este archivo cambia o
rem desaparece mientras corre.
(
  if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -X utf8 scripts\actualizar.py volver
  ) else (
    echo No se encontro el entorno de Python. Ejecute primero scripts\install.bat
  )
  echo.
  pause
  exit /b
)
