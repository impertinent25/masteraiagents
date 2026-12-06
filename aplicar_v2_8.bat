@echo off
title MASTER AI - Aplicar v2.8 (busca por significado) e medir
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\aplicar_v2_8_log.txt
echo ==== %date% %time% ==== > "%LOG%"

echo [1/8] Parando o MASTER AI na porta 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"

echo [2/8] Instalando dependencias novas (numpy)...
.venv\Scripts\python.exe -m pip install -r requirements.txt -q >> "%LOG%" 2>&1
echo PIP_EXIT=%errorlevel% >> "%LOG%"

echo [3/8] Rodando os testes...
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo TESTES_FALHARAM >> "%LOG%"
  echo ERRO: algum teste falhou. Nada foi publicado. Veja %LOG%
  call "%~dp0iniciar_master_ai.bat"
  pause
  exit /b 1
)
echo TESTES_OK >> "%LOG%"

echo [4/8] Commit e envio para o GitHub...
git add app tests scripts requirements.txt .env.example aplicar_v2_8.bat >> "%LOG%" 2>&1
git status --short >> "%LOG%" 2>&1
git commit -F deliverables\commit_msg_v2_8.txt >> "%LOG%" 2>&1
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1

echo [5/8] Baixando o modelo de busca por significado (bge-m3, ~1,2 GB na primeira vez)...
ollama pull bge-m3 >> "%LOG%" 2>&1
echo PULL_EXIT=%errorlevel% >> "%LOG%"

echo [6/8] Gerando os vetores da memoria (pode levar alguns minutos)...
.venv\Scripts\python.exe scripts\indexar_vetores.py >> "%LOG%" 2>&1
echo INDEXAR_EXIT=%errorlevel% >> "%LOG%"

echo [7/8] Ligando o MASTER AI de novo...
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"

echo [8/8] Medindo a memoria (busca nos dois modos + respostas ao vivo; uns 10 min)...
.venv\Scripts\python.exe scripts\avaliar_memoria.py --modo ambos >> "%LOG%" 2>&1
echo AVALIACAO_EXIT=%errorlevel% >> "%LOG%"
echo FIM >> "%LOG%"
