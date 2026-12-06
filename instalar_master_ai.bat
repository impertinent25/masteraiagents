@echo off
chcp 65001 >nul
title MASTER AI - Instalar
cd /d "%~dp0"
echo ============================================
echo   MASTER AI - instalacao (Windows)
echo ============================================
echo.

echo [1/5] Procurando o Python 3.11 ou mais novo...
where python >nul 2>nul
if errorlevel 1 (
  echo ERRO: Python nao encontrado. Instale em https://www.python.org/downloads/
  echo       e marque "Add python.exe to PATH" na instalacao. Depois rode este arquivo de novo.
  pause
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo ERRO: precisa do Python 3.11 ou mais novo.
  python --version
  pause
  exit /b 1
)

echo [2/5] Criando o ambiente .venv e instalando as dependencias...
if not exist .venv python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip -q
.venv\Scripts\python.exe -m pip install -r requirements.txt pytest -q
if errorlevel 1 (
  echo ERRO: a instalacao das dependencias falhou. Veja a mensagem acima.
  pause
  exit /b 1
)

echo [3/5] Criando o arquivo de configuracao .env...
if not exist .env (
  copy .env.example .env >nul
  echo        .env criado a partir do .env.example
) else (
  echo        .env ja existe, nao foi mexido
)

echo [4/5] Conferindo o Ollama (modelo local)...
where ollama >nul 2>nul
if errorlevel 1 (
  echo AVISO: Ollama nao encontrado. Instale em https://ollama.com/download
  echo        Sem ele o MASTER AI abre, mas responde em modo SIMULADO.
) else (
  echo        Baixando o modelo padrao qwen2.5:7b ^(cerca de 4,7 GB na primeira vez^)...
  ollama pull qwen2.5:7b
  echo        Baixando o modelo de busca por significado bge-m3 ^(cerca de 1,2 GB^)...
  ollama pull bge-m3
)

echo [5/5] Rodando os testes...
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
if errorlevel 1 (
  echo AVISO: algum teste falhou. O painel abre mesmo assim; mande o resultado acima para o Hagy.
)

echo.
echo Pronto. Abrindo o painel em http://127.0.0.1:8000/
call "%~dp0iniciar_master_ai.bat"
pause
