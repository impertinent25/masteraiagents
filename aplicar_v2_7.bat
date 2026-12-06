@echo off
title MASTER AI - Aplicar v2.7 e medir
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\aplicar_v2_7_log.txt
echo ==== %date% %time% ==== > "%LOG%"

echo [1/5] Parando o MASTER AI na porta 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"

echo [2/5] Rodando os testes...
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo TESTES_FALHARAM >> "%LOG%"
  echo ERRO: algum teste falhou. Nada foi publicado. Veja %LOG%
  call "%~dp0iniciar_master_ai.bat"
  pause
  exit /b 1
)
echo TESTES_OK >> "%LOG%"

echo [3/5] Commit e envio para o GitHub...
git add app tests scripts .env.example .gitignore aplicar_v2_7.bat >> "%LOG%" 2>&1
git status --short >> "%LOG%" 2>&1
git commit -F deliverables\commit_msg_v2_7.txt >> "%LOG%" 2>&1
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1

echo [4/5] Ligando o MASTER AI de novo...
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"

echo [5/5] Medindo a memoria (busca + respostas ao vivo; pode levar uns 15 min)...
.venv\Scripts\python.exe scripts\avaliar_memoria.py --modo ambos >> "%LOG%" 2>&1
echo AVALIACAO_EXIT=%errorlevel% >> "%LOG%"
echo FIM >> "%LOG%"
