@echo off
chcp 65001 >nul
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Listo. Ya puede volver a abrir run.bat
pause
