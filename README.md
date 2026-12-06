# MASTER AI

Orquestrador de IA que roda inteiro no seu computador: um chat com 12 squads especializados,
modelo local pelo Ollama, memória com fontes citadas e aprendizado contínuo com as notas do Obsidian.

**Guia completo (instalar, usar, aprimorar):** [docs/GUIA_MASTER_AI.pdf](docs/GUIA_MASTER_AI.pdf) · [versão em texto](docs/GUIA_MASTER_AI.md)

## Começar rápido (Windows)

1. Instale o [Python 3.11+](https://www.python.org/downloads/) (marque "Add python.exe to PATH") e o [Ollama](https://ollama.com/download).
2. Dê dois cliques em `instalar_master_ai.bat`. Ele cria o ambiente, instala tudo, baixa o modelo `qwen2.5:7b`, roda os testes e abre o painel.
3. O painel abre em http://127.0.0.1:8000/. Nas próximas vezes, use `iniciar_master_ai.bat`.
4. Com o painel ligado, encha a memória: `.venv\Scripts\python.exe scripts\popular_conhecimento.py`.

Linux e Mac: veja a seção 9 do guia.

## O que tem aqui

| Parte | Onde |
|---|---|
| API (FastAPI) e rotas | `app/main.py` — documentação em http://127.0.0.1:8000/docs |
| Orquestrador, chat e revisão | `app/orchestrator.py` |
| 12 squads e roteamento | `app/squads.py` |
| Memória e busca com fontes (SQLite FTS5) | `app/memory.py` |
| Leitura do Obsidian (a cada 2 min) | `app/claude_sync.py` |
| Painel Núcleo | `app/static/index.html` |
| Servidor MCP (10 ferramentas) | `app/mcp_server.py` — `python -m app.mcp_server` |
| Testes (38) | `tests/` — `python -m pytest -q` |

## Configuração

Copie `.env.example` para `.env` (o instalador faz isso). As linhas principais:

- `OLLAMA_MODEL` — modelo padrão. Em máquina forte, teste `qwen2.5:14b` ou `qwen2.5:32b`.
- `OLLAMA_TIMEOUT_SECONDS` — tempo limite de cada resposta.
- `OBSIDIAN_VAULT` — pasta do cofre do Obsidian, para o MASTER AI aprender com as notas.

## Contribuir

Faça um fork, crie um ramo por melhoria, rode os testes e abra um Pull Request. Ideias de primeiras melhorias estão na seção 7 do guia.

## Segurança

O servidor só aceita acesso da própria máquina, em `127.0.0.1:8000`. Não exponha essa porta à internet.
Nunca compartilhe o `.env` (pode ter chaves de API) nem o `master_ai.db` (guarda as suas conversas e notas).
