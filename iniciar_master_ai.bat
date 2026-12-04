@echo off
title MASTER AI - Servidor Local
cd /d "%~dp0"
echo Verificando MASTER AI na porta 8000...
powershell -NoProfile -Command "if (-not (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)) { Start-Process -FilePath '.\.venv\Scripts\uvicorn.exe' -ArgumentList 'app.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory '%CD%' -WindowStyle Minimized; Start-Sleep -Seconds 2 }"
start "" "http://127.0.0.1:8000/"
