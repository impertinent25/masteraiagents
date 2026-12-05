@echo off
title MASTER AI - Reiniciar
cd /d "%~dp0"
echo Parando o MASTER AI na porta 8000 (se estiver ligado)...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"
call "%~dp0iniciar_master_ai.bat"
