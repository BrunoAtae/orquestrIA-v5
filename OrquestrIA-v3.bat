@echo off
chcp 65001 >nul
cd /d "%~dp0"
title OrquestrIA v3
echo.
echo   OrquestrIA v3 - Maestro (Opus)
echo   Na primeira vez, o Claude pergunta se voce confia nesta pasta: escolha "Yes, proceed" (Sim).
echo.
claude --model opus
