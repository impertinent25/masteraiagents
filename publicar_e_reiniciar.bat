@echo off
title MASTER AI - Publicar no GitHub e reiniciar
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set LOG=deliverables\publicar_log.txt
echo ==== %date% %time% ==== > "%LOG%"
echo [1/4] Conferindo se o codigo carrega...
.venv\Scripts\python.exe -c "import app.main, app.mcp_server, app.claude_sync; print('import ok')" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo ERRO: o codigo nao carregou. Nada foi publicado. Veja %LOG%
  echo IMPORT_FALHOU >> "%LOG%"
  pause
  exit /b 1
)
echo [2/4] Commit...
git status --short >> "%LOG%" 2>&1
git add app tests reiniciar_master_ai.bat publicar_e_reiniciar.bat >> "%LOG%" 2>&1
if exist deliverables\commit_msg.txt (
  git commit -F deliverables\commit_msg.txt >> "%LOG%" 2>&1
) else (
  git commit -m "MASTER AI: atualizacao" >> "%LOG%" 2>&1
)
echo COMMIT_EXIT=%errorlevel% >> "%LOG%"
echo [3/4] Enviando para o GitHub...
git push origin main >> "%LOG%" 2>&1
echo PUSH_EXIT=%errorlevel% >> "%LOG%"
git log --oneline -3 >> "%LOG%" 2>&1
if exist deliverables\commit_msg.txt del deliverables\commit_msg.txt
echo [4/4] Reiniciando o MASTER AI...
echo RESTART >> "%LOG%"
call "%~dp0reiniciar_master_ai.bat"
