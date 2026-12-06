@echo off
title MASTER AI - Aplicar v2.9.1 (Ollama sem atraso de 2s + peso do significado)
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\aplicar_v2_9_1_log.txt
set PYTHONUNBUFFERED=1
echo ==== %date% %time% ==== > "%LOG%"

echo [1/6] Parando o MASTER AI na porta 8000...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"

echo [2/6] Rodando os testes...
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo TESTES_FALHARAM >> "%LOG%"
  echo ERRO: algum teste falhou. Nada foi publicado. Veja %LOG%
  call "%~dp0iniciar_master_ai.bat"
  pause
  exit /b 1
)
echo TESTES_OK >> "%LOG%"

echo [3/6] Commit e envio para o GitHub...
git add app tests scripts .env.example aplicar_v2_9_1.bat >> "%LOG%" 2>&1
git commit -F deliverables\commit_msg_v2_9_1.txt >> "%LOG%" 2>&1
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1

echo [4/6] Testando o peso da busca por significado (1-2 min)...
.venv\Scripts\python.exe scripts\ajustar_hibrido.py >> "%LOG%" 2>&1
echo AJUSTE_EXIT=%errorlevel% >> "%LOG%"

echo [5/6] Ligando o MASTER AI de novo...
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"

echo [6/6] Medindo a memoria (busca nos dois modos + respostas ao vivo)...
.venv\Scripts\python.exe scripts\avaliar_memoria.py --modo ambos >> "%LOG%" 2>&1
echo AVALIACAO_EXIT=%errorlevel% >> "%LOG%"
echo FIM >> "%LOG%"
