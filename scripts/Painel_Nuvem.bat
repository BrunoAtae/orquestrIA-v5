@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Painel OrquestrIA (nuvem)
set "PY=%USERPROFILE%\.orquestria\venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" painel_nuvem.py
if errorlevel 1 pause
