# AGENTSmasterai.md — Guia Rápido do Projeto MASTER AI

## O que é o projeto
Sistema local de agente multitarefa em Python/FastAPI com um orquestrador central e 12 squads lógicos, usando `qwen2.5:7b` via Ollama local, fila sequencial persistente em SQLite, memória (episódica, semântica/FTS5 e procedural) e pipeline científico (arXiv/OpenAlex).

## Estrutura principal
- `app/main.py` — API FastAPI, lifespan (migração/retomada) e endpoints REST (`/health`, `/squads`, `/missions`, `/queue`, `/knowledge`, `/memory`, `/research`).
- `app/orchestrator.py` — Orquestrador com trava de 1 LLM por vez (`asyncio.Lock`), dependências, bloqueio HITL e revisão cruzada.
- `app/squads.py` — Definição dos 12 squads (líder, especialistas, ferramentas permitidas, revisor e roteamento).
- `app/db.py` — Modelos SQLModel (`Mission`, `MissionStep`, `AuditEvent`), migração SQLite e fila persistente.
- `app/memory.py` — Memória episódica/procedural, RAG com SQLite FTS5, proveniência e allowlist de arquivos.
- `app/research.py` — 12 planos de pesquisa, coleta arXiv/OpenAlex, deduplicação e cobertura.
- `app/llm.py` — Cliente HTTP Ollama (`trust_env=False`, `num_ctx=4096`).
- `app/config.py` — Configurações via `.env`.
- `tests/` — Testes de roteamento e das fases 2, 3 e 4.
- `docs/` — Documentação arquitetural.

## Como rodar e testar
- Subir API local (Swagger em `http://127.0.0.1:8000/docs`):
  `.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000`
- Rodar todos os testes (7 testes):
  `.\.venv\Scripts\python.exe -c "from tests.test_routing import *; from tests.test_phase2 import *; from tests.test_phase3 import *; from tests.test_phase4 import *; test_devops_routes(); test_mcp_routes(); test_default_routes_to_agents(); test_squads_have_phase2_structure(); test_queue_priority_dependency_and_approval(); test_memory_rag_and_security(); test_research_pipeline_and_dedup(); print('OK')"`

## Regras obrigatórias
1. Hardware fixo: Windows 11, Ryzen 5 5600, RX 580 8 GB, 18 GB RAM (sem upgrade). Manter 1 geração LLM por vez e `num_ctx=4096`.
2. Preservar os 12 domínios da ementa e a separação entre fatos, hipóteses e recomendações.
3. Nunca expor a API publicamente, nunca gravar segredos em código/memória/logs e respeitar aprovação humana para risco `high`/`critical`.
4. Não promover conhecimento para `collective` sem validação e não declarar metas (ex.: 120+ fontes) sem registros verificáveis.
5. Não ler imagens, vídeos ou pastas de build/`.venv`.
