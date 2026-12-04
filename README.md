# MASTER AI — MVP local

MVP inicial: API FastAPI, 12 squads, roteamento determinístico, persistência SQLite, auditoria e integração opcional com Ollama.

## Limites desta versão
Ainda não inclui LangGraph, PostgreSQL/pgvector, Redis, RAG, MCP, painel web ou execução de ferramentas externas. Não é uma instalação de produção.

## Instalação
Requer Python 3.11+.
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
Abra http://127.0.0.1:8000/docs.

## Modelo local
Instale Ollama e execute:
```bash
ollama pull qwen2.5:7b
ollama serve
```
Ajuste `OLLAMA_MODEL` em `.env`. Sem Ollama, o MVP pode responder em modo simulado, claramente identificado.

## API
- `GET /health`
- `GET /squads`
- `POST /missions` com `{"objective":"...","risk":"low"}`
- `GET /missions`
- `GET /missions/{id}`
- `POST /missions/{id}/run`

## Segurança
Não exponha a API à internet. Não habilite shell irrestrito. Escrita em arquivos, execução de comandos, deploy, exclusão, uso de credenciais e publicação externa precisam de allowlists, sandbox, logs e aprovação humana.
