@echo off
rem Instala los plugins de DSPX: doble clic. Pasa los argumentos a instalar-plugins.ps1 (por ejemplo -Simular).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar-plugins.ps1" %*
echo.
pause
