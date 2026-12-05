@echo off
title MASTER AI - Aplicar v2.5
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\aplicar_v2_5_log.txt
echo ==== %date% %time% ==== > "%LOG%"

echo [1/6] Parando o MASTER AI na porta 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"

echo [2/6] Rodando os testes...
.venv\Scripts\python.exe -c "import pytest" 2>nul || .venv\Scripts\python.exe -m pip install -q pytest >> "%LOG%" 2>&1
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo TESTES_FALHARAM >> "%LOG%"
  echo ERRO: algum teste falhou. Nada foi limpo nem publicado. Veja %LOG%
  call "%~dp0iniciar_master_ai.bat"
  pause
  exit /b 1
)
echo TESTES_OK >> "%LOG%"

echo [3/6] Limpando o banco (com backup em backups\)...
.venv\Scripts\python.exe scripts\limpeza_v2_5.py >> "%LOG%" 2>&1
echo LIMPEZA_EXIT=%errorlevel% >> "%LOG%"

echo [4/6] Commit...
git add .gitignore app tests scripts aplicar_v2_5.bat >> "%LOG%" 2>&1
git status --short >> "%LOG%" 2>&1
git commit -F deliverables\commit_msg_v2_5.txt >> "%LOG%" 2>&1
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"

echo [5/6] Enviando para o GitHub...
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1

echo [6/6] Ligando o MASTER AI de novo...
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"
