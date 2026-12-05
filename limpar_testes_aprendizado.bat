@echo off
title MASTER AI - Limpar sobras dos testes de aprendizado
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\limpar_testes_log.txt
echo ==== %date% %time% ==== > "%LOG%"

echo [1/3] Parando o MASTER AI na porta 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"

echo [2/3] Limpando notas e missoes de teste (com backup)...
.venv\Scripts\python.exe scripts\limpar_testes_aprendizado.py >> "%LOG%" 2>&1
echo LIMPEZA_EXIT=%errorlevel% >> "%LOG%"

echo [3/3] Ligando o MASTER AI de novo...
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"
