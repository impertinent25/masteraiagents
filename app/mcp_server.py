import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

os.chdir(Path(__file__).resolve().parent.parent)

from sqlmodel import Session
import app.db as db_module
from .db import init_db, Mission, get_mission, record_event
from .squads import public_squads, route_objective, get_squad
from .orchestrator import execute_mission_record
from .memory import search_knowledge
from .research import RESEARCH_PLANS, fetch_arxiv, fetch_openalex, deduplicate_and_ingest
from .resources import can_run_llm_safely, check_ollama_ready
from .llm import configured_providers

MCP_TOOLS = [
    {
        "name": "master_ai_list_squads",
        "description": "Lista os 4 modos do MASTER AI (memoria, planejar, codigo, revisar) e o que cada um faz.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "master_ai_create_mission",
        "description": "Cria e enfileira uma nova missão no MASTER AI.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "objective": {"type": "string", "description": "Objetivo claro da missão"},
                "squad_id": {"type": "string", "description": "Modo opcional: memoria, planejar, codigo ou revisar (vazio = escolhe sozinho)"},
                "risk": {"type": "string", "enum": ["low", "medium", "high", "critical"], "default": "low"},
                "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent"], "default": "normal"},
                "provider": {"type": "string", "enum": ["ollama", "openai", "gemini", "anthropic"]},
            },
            "required": ["objective"],
        },
    },
    {
        "name": "master_ai_run_mission",
        "description": "Executa uma missão existente pelo ID usando o orquestrador e salva entregável.",
        "inputSchema": {
            "type": "object",
            "properties": {"mission_id": {"type": "integer"}},
            "required": ["mission_id"],
        },
    },
    {
        "name": "master_ai_search_knowledge",
        "description": "Busca na memória local do Hagy (notas do Obsidian, sessões do Claude, decisões), por palavra e por significado, com o trecho e a citação [Fonte #id]. Artigos científicos só entram com pesquisa=true ou se a pergunta pedir.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
                "pesquisa": {"type": "boolean", "description": "Incluir artigos científicos (arXiv/OpenAlex)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "master_ai_perguntar",
        "description": "Pergunta ao modelo local do MASTER AI (Ollama), que responde com a memória do Hagy e cita as fontes. Não grava missão nem aprendizado. Grátis e offline; bom para perguntas sobre os projetos dele.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pergunta": {"type": "string"},
                "modelo": {"type": "string", "description": "Modelo do Ollama (vazio = padrão do .env)"},
            },
            "required": ["pergunta"],
        },
    },
    {
        "name": "master_ai_registrar_memoria",
        "description": "Grava direto na memória do MASTER AI uma decisão, fato ou aprendizado (vale na hora, sem esperar a leitura do Obsidian). Mesmo título atualiza o registro. Use para o que o Hagy decidiu ou pediu para lembrar.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "titulo": {"type": "string"},
                "conteudo": {"type": "string"},
                "projeto": {"type": "string", "description": "Projeto relacionado (opcional)"},
            },
            "required": ["titulo", "conteudo"],
        },
    },
    {
        "name": "master_ai_esquecer_memoria",
        "description": "Apaga da memória um registro feito com master_ai_registrar_memoria (pelo id). Só registros feitos por essa ferramenta podem ser apagados por aqui.",
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": {"type": "integer"}},
            "required": ["item_id"],
        },
    },
    {
        "name": "master_ai_research_discover",
        "description": "Coleta artigos científicos no arXiv/OpenAlex para um dos 12 temas de pesquisa (ex.: agents, data_finetuning, ai_llm) e deduplica no banco.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "squad_id": {"type": "string", "default": "agents"},
                "query": {"type": "string"},
                "max_results": {"type": "integer", "default": 3},
            },
        },
    },
    {
        "name": "master_ai_system_status",
        "description": "Retorna RAM/CPU atual, status do Ollama e provedores LLM configurados.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "master_ai_get_handoff",
        "description": "Obtém o handoff mais recente (ou de um mission_id específico) gerado pelo MASTER AI para execução no Claude (principal) ou no Antigravity.",
        "inputSchema": {
            "type": "object",
            "properties": {"mission_id": {"type": "integer", "description": "ID opcional da missão"}},
        },
    },
    {
        "name": "master_ai_complete_handoff",
        "description": "Registra de volta no MASTER AI o resultado de um handoff executado no Claude (principal) ou no Antigravity.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mission_id": {"type": "integer", "description": "ID da missão no MASTER AI"},
                "summary": {"type": "string", "description": "Resumo da entrega executada"},
                "executor": {"type": "string", "enum": ["claude", "antigravity"], "default": "claude"},
            },
            "required": ["mission_id", "summary"],
        },
    },
    {
        "name": "master_ai_list_pending_handoffs",
        "description": "Caixa de entrada do Claude: lista as missões que o MASTER AI enviou para o Claude e que ainda não foram concluídas (registre a conclusão com master_ai_complete_handoff).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "master_ai_learn_from_claude",
        "description": "Faz o MASTER AI aprender agora com o que foi feito no Claude: ingere no RAG as notas novas ou alteradas do Claude no Obsidian (C04 Claude Obsidian e notas com origem: claude).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


TAG_REGISTRO_MCP = "registro_mcp"


def registrar_memoria(titulo: str, conteudo: str, projeto: str | None = None) -> dict[str, Any]:
    """Grava (ou atualiza, pelo título) um registro do Claude na memória, já validado e coletivo."""
    from .memory import KnowledgeItem, _sync_fts, add_knowledge_item

    titulo = titulo.strip()[:200]
    conteudo = conteudo.strip()
    if not titulo or not conteudo:
        raise ValueError("titulo e conteudo são obrigatórios")
    titulo_item = f"[Claude] {titulo}"
    corpo = (f"Origem: Claude (registro direto pelo MCP)\nProjeto: {projeto}\n\n" if projeto else
             "Origem: Claude (registro direto pelo MCP)\n\n") + conteudo
    with Session(db_module.engine) as session:
        from sqlmodel import select

        it = session.exec(select(KnowledgeItem).where(
            KnowledgeItem.title == titulo_item, KnowledgeItem.tags.contains(TAG_REGISTRO_MCP)
        )).first()
        if it:
            it.content = corpo
            session.add(it)
            session.commit()
            session.refresh(it)
            _sync_fts(session, it)
            session.commit()
            acao = "atualizado"
        else:
            it = add_knowledge_item(session, KnowledgeItem(
                title=titulo_item, content=corpo, source_type="claude_session", domain="memoria",
                scope="collective", validated=True, confidence=0.9,
                tags=",".join(t for t in ("claude", TAG_REGISTRO_MCP, (projeto or "").strip()) if t),
            ))
            acao = "criado"
        record_event(session, "memoria_registrada_mcp", f"item={it.id}; {acao}; titulo={titulo[:80]}")
        return {"item_id": it.id, "acao": acao, "citacao": f"[Fonte #{it.id}]"}


def esquecer_memoria(item_id: int) -> dict[str, Any]:
    from sqlalchemy import text as _text
    from .memory import KnowledgeItem

    with Session(db_module.engine) as session:
        it = session.get(KnowledgeItem, item_id)
        if not it:
            return {"apagado": False, "motivo": "não existe"}
        if TAG_REGISTRO_MCP not in (it.tags or ""):
            return {"apagado": False, "motivo": "só registros feitos por master_ai_registrar_memoria podem ser apagados por aqui"}
        session.connection().execute(_text("DELETE FROM knowledge_fts WHERE item_id = :i"), {"i": item_id})
        session.delete(it)
        session.commit()
        record_event(session, "memoria_esquecida_mcp", f"item={item_id}")
        return {"apagado": True, "item_id": item_id}


async def call_mcp_tool(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}
    if name == "master_ai_list_squads":
        return {"squads": public_squads()}

    if name == "master_ai_list_pending_handoffs":
        from .db import list_pending_claude_handoffs
        with Session(db_module.engine) as session:
            pending = list_pending_claude_handoffs(session)
        return {"count": len(pending), "pending": pending}

    if name == "master_ai_learn_from_claude":
        from .claude_sync import sync_claude_notes
        with Session(db_module.engine) as session:
            res = sync_claude_notes(session)
            if res.get("ok") and (res["new"] or res["updated"]):
                record_event(session, "claude_learning_synced", f"new={res['new']}; updated={res['updated']} (mcp)")
            return res

    if name == "master_ai_complete_handoff":
        from datetime import datetime, timezone
        from .db import record_step
        from .memory import EpisodicMemory
        mid = int(args["mission_id"])
        summary = str(args.get("summary", "")).strip()
        executor = str(args.get("executor", "claude")).lower()
        if len(summary) < 4:
            raise ValueError("summary precisa ter ao menos 4 caracteres")
        with Session(db_module.engine) as session:
            m = get_mission(session, mid)
            if not m:
                raise ValueError(f"Missão #{mid} não encontrada")
            m.status = "completed"
            m.mode = executor
            prev = (m.result or "").strip()
            m.result = f"{prev}\n\n---\n### Execução Concluída ({executor})\n{summary}".strip()
            m.updated_at = datetime.now(timezone.utc)
            session.add(m)
            session.commit()
            record_step(session, m.id, role=executor, title=f"Execução concluída ({executor})", output=summary, status="completed")
            session.add(EpisodicMemory(mission_id=m.id, squad_id=m.squad_id, summary=summary[:400], outcome_status="completed"))
            session.commit()
            record_event(session, "handoff_completed", f"executor={executor}", m.id)
        return {"ok": True, "mission_id": mid, "status": "completed", "executor": executor}

    if name == "master_ai_get_handoff":
        deliv_dir = Path(__file__).resolve().parent.parent / "deliverables"
        handoffs_dir = deliv_dir / "handoffs"
        search_dirs = [d for d in (handoffs_dir, deliv_dir) if d.exists()]
        mid = args.get("mission_id")
        matches = []
        for d in search_dirs:
            pat = f"handoff_mission_{int(mid)}_*.md" if mid is not None else "handoff_mission_*.md"
            matches.extend(d.glob(pat))
        matches = sorted(matches, key=lambda p: p.stat().st_mtime, reverse=True)
        if not matches:
            return {"found": False, "message": "Nenhum handoff pendente encontrado em deliverables/."}
        f = matches[0]
        rel = f.relative_to(deliv_dir.parent).as_posix()
        return {"found": True, "file": rel, "prompt": f.read_text(encoding="utf-8", errors="replace")}

    if name == "master_ai_system_status":
        safe, reason, snap = can_run_llm_safely()
        ollama = await check_ollama_ready()
        return {"safe_for_llm": safe, "reason": reason, "resources": snap, "ollama": ollama, "providers": configured_providers()}

    if name == "master_ai_create_mission":
        objective = str(args.get("objective", "")).strip()
        if len(objective) < 8:
            raise ValueError("objective precisa ter ao menos 8 caracteres")
        squad = get_squad(args["squad_id"]) if args.get("squad_id") else route_objective(objective)
        if not squad:
            raise ValueError(f"Squad inválido: {args.get('squad_id')}")
        with Session(db_module.engine) as session:
            m = Mission(
                objective=objective,
                risk=args.get("risk", "low"),
                priority=args.get("priority", "normal"),
                squad_id=squad.id,
                provider=args.get("provider"),
            )
            session.add(m)
            session.commit()
            session.refresh(m)
            record_event(session, "mission_created_mcp", f"squad={squad.id}", m.id)
            session.refresh(m)
            return m.model_dump(mode="json")

    if name == "master_ai_run_mission":
        mid = int(args["mission_id"])
        with Session(db_module.engine) as session:
            m = get_mission(session, mid)
            if not m:
                raise ValueError(f"Missão #{mid} não encontrada")
            squad = get_squad(m.squad_id)
            outcome = await execute_mission_record(session, m, squad)
            session.refresh(m)
            return {"mission_id": m.id, "status": m.status, "deliverable_path": m.deliverable_path, "execution": outcome}

    if name == "master_ai_search_knowledge":
        with Session(db_module.engine) as session:
            res = search_knowledge(
                session,
                str(args["query"]),
                limit=max(1, min(int(args.get("limit", 5)), 15)),
                pesquisa=args.get("pesquisa"),
            )
            return {"count": len(res), "results": res}

    if name == "master_ai_perguntar":
        from .orchestrator import responder_sem_registrar

        with Session(db_module.engine) as session:
            return await responder_sem_registrar(session, str(args["pergunta"]), ollama_model=args.get("modelo") or None)

    if name == "master_ai_registrar_memoria":
        return registrar_memoria(str(args["titulo"]), str(args["conteudo"]), args.get("projeto"))

    if name == "master_ai_esquecer_memoria":
        return esquecer_memoria(int(args["item_id"]))

    if name == "master_ai_research_discover":
        sq = args.get("squad_id", "agents")
        q = args.get("query") or RESEARCH_PLANS.get(sq, {}).get("query") or sq
        max_r = max(1, min(int(args.get("max_results", 3)), 10))
        cands = []
        cands.extend(await fetch_arxiv(q, max_results=max_r))
        cands.extend(await fetch_openalex(q, max_results=max_r))
        with Session(db_module.engine) as session:
            return deduplicate_and_ingest(session, cands, domain=sq, tags=f"scientific,{sq}", ingest=True)

    raise ValueError(f"Ferramenta MCP desconhecida: {name}")


async def handle_jsonrpc(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "master-ai-mcp", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            out = await call_mcp_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Método não suportado: {method}"}}


async def _stdio_loop():
    init_db()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = await handle_jsonrpc(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    asyncio.run(_stdio_loop())
