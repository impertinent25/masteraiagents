@echo off
title MASTER AI - Publicar guia e instalador
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\publicar_guia_log.txt
echo ==== %date% %time% ==== > "%LOG%"

echo [1/4] Rodando os testes...
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo TESTES_FALHARAM >> "%LOG%"
  echo ERRO: algum teste falhou. Nada foi publicado. Veja %LOG%
  pause
  exit /b 1
)
echo TESTES_OK >> "%LOG%"

echo [2/4] Commit...
git add README.md .env.example app\antigravity_bridge.py instalar_master_ai.bat publicar_guia_e_instalador.bat scripts\popular_conhecimento.py docs\GUIA_MASTER_AI.md docs\GUIA_MASTER_AI.pdf >> "%LOG%" 2>&1
git status --short >> "%LOG%" 2>&1
git commit -F deliverables\commit_msg_guia.txt >> "%LOG%" 2>&1
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"

echo [3/4] Enviando para o GitHub...
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1

echo [4/4] Reiniciando o MASTER AI...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2"
echo RESTART >> "%LOG%"
call "%~dp0iniciar_master_ai.bat"
