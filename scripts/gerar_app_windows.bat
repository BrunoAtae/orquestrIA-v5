@echo off
chcp 65001 >nul
rem Gera o app do Windows (.exe) sempre no mesmo lugar. Detalhes dentro de gerar_app_windows.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0gerar_app_windows.ps1" %*
echo.
pause
