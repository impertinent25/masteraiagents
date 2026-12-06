@echo off
title MASTER AI - Medir a memoria
cd /d "%~dp0"
if not exist deliverables mkdir deliverables
set PYTHONUNBUFFERED=1
echo Medindo a memoria do MASTER AI (busca + respostas ao vivo, uns 3 minutos)...
echo O relatorio fica em deliverables\avaliacao_DATA.md e o historico em avaliacao\historico.csv
echo.
.venv\Scripts\python.exe scripts\avaliar_memoria.py --modo ambos
echo.
pause
