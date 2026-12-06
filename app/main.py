import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.openapi.docs import get_swagger_ui_html
from .orchestrator import DELIVERABLES_DIR
from .events import bus
from .llm import configured_providers
from .antigravity_bridge import get_antigravity_status, dispatch_mission_handoff
from .learning_engine import LearnedInsight, distill_all_articles, learn_from_mission
from .claude_sync import sync_claude_notes, claude_sync_status, claude_sync_loop
from .subagents import list_subagents_for_squad
from .mcp_server import handle_jsonrpc
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from .config import settings
from .db import (
    init_db,
    get_session,
    Mission,
    MissionStep,
    DONE_STATUSES,
    FINISHED_STATUSES,
    AuditEvent,
    record_event,
    get_mission,
    list_missions,
    list_mission_steps,
    recover_interrupted_missions,
    get_next_eligible_mission,
)
from .squads import public_squads, route_objective, get_squad, ids_do_modo, modo_id
from .orchestrator import execute_mission_record, review_mission_record, chat_mission_record
from .resources import check_ollama_ready, can_run_llm_safely
from .worker import worker
from .research import (
    RESEARCH_PLANS,
    fetch_arxiv,
    fetch_openalex,
    deduplicate_and_ingest,
    compute_research_coverage,
)
from .memory import (
    KnowledgeItem,
    EpisodicMemory,
    ProceduralMemory,
    SOURCE_TYPES,
    add_knowledge_item,
    validate_knowledge_item,
    chunk_text,
    resolve_safe_workspace_file,
    search_knowledge,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    recover_interrupted_missions()
    if settings.worker_enabled:
        worker.start(settings.worker_interval_seconds)
    if settings.claude_sync_enabled:
        claude_sync_loop.start(settings.claude_sync_interval_minutes)
    from .vetores import vetor_loop

    vetor_loop.start()  # só roda com EMBEDDINGS_ENABLED=true
    try:
        yield
    finally:
        await claude_sync_loop.stop()
        from .vetores import vetor_loop

        await vetor_loop.stop()
        await worker.stop()


OPENAPI_TAGS = [
    {"name": "Squads & Missões", "description": "Criação, roteamento automático entre os 12 squads, execução, aprovação humana (HITL) e revisão cruzada."},
    {"name": "Antigravity & Segundo Cérebro", "description": "Integração com projetos/skills do Antigravity, sincronização com o Obsidian e handoff em 2 estágios."},
    {"name": "Fila & Worker Autônomo", "description": "Controle da fila prioritária persistente em SQLite e do worker em segundo plano."},
    {"name": "RAG, Memória & Pesquisa", "description": "Base de conhecimento FTS5, memória episódica/procedural e coleta científica no arXiv/OpenAlex."},
    {"name": "Entregáveis & Eventos SSE", "description": "Arquivos gerados em deliverables/ e stream de eventos em tempo real (SSE)."},
    {"name": "Sistema & Saúde", "description": "Status da API, provedores LLM configurados, telemetria de RAM/CPU e relatórios."},
]

API_DESCRIPTION = """
### Painel REST do MASTER AI — Orquestrador Local Multi-Squad
Use os grupos abaixo para criar missões, disparar execuções nos **12 squads**, enviar handoffs para **Antigravity / Claude**, consultar o **RAG (675+ fontes)** e monitorar **RAM/CPU**.

- **Dashboard Visual:** [http://127.0.0.1:8000/](/)
- **Dica:** Clique em qualquer endpoint → **Execute** para testar diretamente no navegador.
"""

app = FastAPI(
    title="MASTER AI — API & Orquestrador",
    description=API_DESCRIPTION,
    version="2.0.0",
    openapi_tags=OPENAPI_TAGS,
    docs_url=None,
    lifespan=lifespan,
)




ALLOWED_HOSTS = {"127.0.0.1:8000", "localhost:8000", "127.0.0.1", "localhost", "testserver"}


@app.middleware("http")
async def local_security_guard(request: Request, call_next):
    host = (request.headers.get("host") or "").lower()
    is_local = (not host) or (host in ALLOWED_HOSTS)
    share_tok = (settings.share_token or "").strip()
    set_access_cookie = False

    if not is_local:
        if not share_tok:
            return PlainTextResponse("Host não autorizado.", status_code=403)
        q_tok = request.query_params.get("access") or ""
        c_tok = request.cookies.get("master_ai_access") or ""
        h_tok = request.headers.get("x-access-token") or ""
        supplied = q_tok or c_tok or h_tok
        if not supplied or not hmac.compare_digest(supplied, share_tok):
            return PlainTextResponse("Acesso restrito. Use o link privado completo.", status_code=401)
        if q_tok and hmac.compare_digest(q_tok, share_tok):
            set_access_cookie = True

    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = (request.headers.get("origin") or "").lower()
        allowed_origin = (
            not origin
            or origin.startswith("http://127.0.0.1")
            or origin.startswith("http://localhost")
            or (not is_local and share_tok and origin in {f"https://{host}", f"http://{host}"})
        )
        if not allowed_origin:
            return PlainTextResponse("Origin não autorizado.", status_code=403)

    response = await call_next(request)
    if set_access_cookie:
        response.set_cookie(
            key="master_ai_access",
            value=share_tok,
            httponly=True,
            samesite="lax",
            path="/",
            max_age=86400,
        )
    return response

@app.get("/docs", include_in_schema=False)
def custom_swagger_ui():
    resp = get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title="MASTER AI — Documentação Interativa da API",
        swagger_ui_parameters={
            "docExpansion": "list",
            "defaultModelsExpandDepth": -1,
            "filter": True,
            "tryItOutEnabled": True,
        },
    )
    dark_css = """
    <style>
      body { background: #03050a !important; color: #f1f5f9 !important; font-family: Inter, system-ui, sans-serif !important; }
      .swagger-ui { color: #f1f5f9 !important; }
      .swagger-ui .topbar { background: #070b14 !important; border-bottom: 1px solid rgba(56,189,248,0.28); }
      .swagger-ui .info .title, .swagger-ui .info h1, .swagger-ui .info h2, .swagger-ui .info h3 { color: #38bdf8 !important; }
      .swagger-ui .info p, .swagger-ui .info li, .swagger-ui .opblock-description-wrapper p,
      .swagger-ui .opblock-external-docs-wrapper p, .swagger-ui .opblock-title_normal p,
      .swagger-ui table thead tr th, .swagger-ui table thead tr td, .swagger-ui .parameter__name,
      .swagger-ui .parameter__type, .swagger-ui .response-col_status, .swagger-ui .response-col_description,
      .swagger-ui .opblock-summary-description, .swagger-ui .opblock-tag { color: #e2e8f0 !important; }
      .swagger-ui .opblock-tag { border-bottom: 1px solid rgba(255,255,255,0.10) !important; background: rgba(13,18,30,0.75); border-radius: 10px; padding: 10px 14px !important; margin-top: 12px; }
      .swagger-ui .opblock-tag small { color: #9fb0c9 !important; font-size: 13px !important; }
      .swagger-ui .opblock { background: #0b1120 !important; border: 1px solid rgba(255,255,255,0.10) !important; border-radius: 10px !important; }
      .swagger-ui .opblock .opblock-summary-path { color: #f8fafc !important; }
      .swagger-ui .opblock-section-header { background: #0f172a !important; }
      .swagger-ui input, .swagger-ui textarea, .swagger-ui select { background: #060a14 !important; color: #f8fafc !important; border: 1px solid rgba(56,189,248,0.35) !important; border-radius: 6px; }
      .swagger-ui .filter-container input { padding: 8px 12px !important; }
      .swagger-ui .btn.execute { background: #38bdf8 !important; color: #03050a !important; border-color: #38bdf8 !important; font-weight: 700; }
      .swagger-ui .btn.try-out__btn, .swagger-ui .btn.cancel { color: #e2e8f0 !important; border-color: rgba(255,255,255,0.25) !important; }
      .swagger-ui .scheme-container { background: #070b14 !important; box-shadow: none !important; border-bottom: 1px solid rgba(255,255,255,0.08); }
      .swagger-ui svg { fill: #9fb0c9 !important; }
      .swagger-ui .markdown code, .swagger-ui pre { background: #02040a !important; color: #34d399 !important; }
    </style>
    """
    html = resp.body.decode("utf-8").replace("</head>", dark_css + "\n</head>", 1)
    return HTMLResponse(html)


class MissionCreate(BaseModel):
    objective: str = Field(min_length=8, max_length=4000)
    risk: str = Field(default="low", pattern="^(low|medium|high|critical)$")
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    depends_on_id: Optional[int] = None
    squad_id: Optional[str] = None
    require_review: bool = False
    provider: Optional[str] = Field(default=None, pattern="^(ollama|openai|gemini|anthropic)$")
    ollama_model: Optional[str] = Field(default=None, max_length=80)
    target_executor: str = Field(default="claude", pattern="^(master_ai|antigravity|claude)$")


class ApprovalRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)



DASHBOARD_HTML = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard():
    return DASHBOARD_HTML.read_text(encoding="utf-8")


@app.get("/health", tags=["Sistema & Saúde"], summary="Verifica se a API está online")
def health():
    return {"status": "ok", "service": settings.app_name, "version": "3.0.1"}


@app.get("/squads", tags=["Squads & Missões"], summary="Lista os 12 squads especializados e seus líderes")
def squads():
    return public_squads()


@app.post("/missions", tags=["Squads & Missões"], summary="Cria uma nova missão e roteia para o squad ideal")
def create_mission(payload: MissionCreate, session: Session = Depends(get_session)):
    if payload.depends_on_id is not None and not get_mission(session, payload.depends_on_id):
        raise HTTPException(404, f"Missão dependente #{payload.depends_on_id} não encontrada")

    squad = get_squad(payload.squad_id) if payload.squad_id else route_objective(payload.objective)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {payload.squad_id}")

    reviewer_id = squad.review_squad_id if (payload.require_review or payload.risk in {"high", "critical"}) else None
    mission = Mission(
        objective=payload.objective,
        risk=payload.risk,
        priority=payload.priority,
        squad_id=squad.id,
        depends_on_id=payload.depends_on_id,
        provider=payload.provider,
        ollama_model=payload.ollama_model,
        target_executor=payload.target_executor,
        reviewer_squad_id=reviewer_id,
        review_status="pending" if reviewer_id else None,
    )
    session.add(mission)
    session.commit()
    session.refresh(mission)
    record_event(
        session,
        "mission_created",
        f"Encaminhada para {squad.name} (priority={mission.priority}, depends_on={mission.depends_on_id})",
        mission.id,
    )
    session.refresh(mission)
    return mission


@app.get("/missions", tags=["Squads & Missões"], summary="Lista todas as missões registradas")
def missions(session: Session = Depends(get_session)):
    return list_missions(session)


@app.get("/missions/{mission_id}", tags=["Squads & Missões"], summary="Detalha missão, etapas e trilha de auditoria")
def mission_detail(mission_id: int, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    events = session.exec(select(AuditEvent).where(AuditEvent.mission_id == mission_id)).all()
    steps = list_mission_steps(session, mission_id)
    return {"mission": mission, "steps": steps, "audit": events}


@app.delete("/missions/{mission_id}", tags=["Squads & Missões"], summary="Apaga uma missão e suas etapas")
def delete_mission(mission_id: int, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    for st in session.exec(select(MissionStep).where(MissionStep.mission_id == mission_id)).all():
        session.delete(st)
    for ev in session.exec(select(AuditEvent).where(AuditEvent.mission_id == mission_id)).all():
        session.delete(ev)
    for child in session.exec(select(Mission).where(Mission.depends_on_id == mission_id)).all():
        child.depends_on_id = None
        session.add(child)
    session.delete(mission)
    session.commit()
    bus.publish("mission_deleted", "orchestrator", mission.squad_id, f"Missão #{mission_id} removida.", mission_id=mission_id, stage="idle")
    return {"deleted": True, "id": mission_id}


@app.post("/missions/{mission_id}/run", tags=["Squads & Missões"], summary="Executa uma missão usando o orquestrador")
async def execute_mission(mission_id: int, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    squad = get_squad(mission.squad_id)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {mission.squad_id}")
    outcome = await execute_mission_record(session, mission, squad)
    session.refresh(mission)
    return {"mission": mission, "execution": outcome}


@app.post("/missions/{mission_id}/approve", tags=["Squads & Missões"], summary="Aprova manualmente missão de risco high/critical (HITL)")
def approve_mission(mission_id: int, payload: Optional[ApprovalRequest] = None, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    if mission.status != "awaiting_approval":
        raise HTTPException(400, f"Missão #{mission_id} não está aguardando aprovação (status={mission.status})")
    mission.approved = True
    mission.status = "queued"
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    note = payload.note if payload and payload.note else "Aprovação humana registrada"
    record_event(session, "mission_approved", note, mission.id)
    session.refresh(mission)
    return mission


class FeedbackRequest(BaseModel):
    voto: str = Field(..., description="bom (👍: vira conhecimento validado para todos os squads) ou ruim (👎: esquece o que a missão ensinou)")
    nota: Optional[str] = Field(default=None, max_length=500)


@app.post("/missions/{mission_id}/feedback", tags=["Squads & Missões"], summary="👍/👎 do Hagy: valida ou descarta o que a missão ensinou")
def mission_feedback(mission_id: int, payload: FeedbackRequest, session: Session = Depends(get_session)):
    from .learning_engine import descartar_aprendizado_missao, learn_from_mission as _aprender, promote_mission_learning

    voto = (payload.voto or "").strip().lower()
    if voto not in ("bom", "ruim"):
        raise HTTPException(422, "voto deve ser 'bom' ou 'ruim'")
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    nota = (payload.nota or "").strip()
    record_event(session, f"feedback_{voto}", f"voto={voto}" + (f"; nota={nota}" if nota else ""), mission.id)
    if voto == "ruim":
        n = descartar_aprendizado_missao(session, mission.id)
        return {"mission_id": mission.id, "voto": voto, "descartados": n,
                "mensagem": "Esquecido: o que essa missão ensinou saiu da memória." if n else "Nada a esquecer: essa missão não tinha gerado aprendizado."}
    n = promote_mission_learning(session, mission.id)
    if not n and mission.result:
        # 👎 antes e 👍 agora, ou resposta que ainda não tinha virado aprendizado: aprende de novo
        _aprender(session=session, mission_id=mission.id, squad_id=mission.squad_id,
                  objective=mission.objective, result_text=mission.result, origin="mission_feedback")
        n = promote_mission_learning(session, mission.id)
    return {"mission_id": mission.id, "voto": voto, "validados": n,
            "mensagem": "Aprendido: agora vale para todos os squads." if n else "Registrado, mas a resposta é curta ou genérica demais para virar aprendizado."}


@app.post("/missions/{mission_id}/review", tags=["Squads & Missões"], summary="Executa revisão cruzada por outro squad")
async def review_mission(mission_id: int, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    squad = get_squad(mission.squad_id)
    reviewer_id = mission.reviewer_squad_id or (squad.review_squad_id if squad else "security_governance")
    reviewer = get_squad(reviewer_id) or get_squad("security_governance")
    review_outcome = await review_mission_record(session, mission, reviewer)
    session.refresh(mission)
    return {"mission": mission, "review": review_outcome}


@app.get("/queue", tags=["Fila & Worker Autônomo"], summary="Lista missões pendentes na fila prioritária")
def queue_status(session: Session = Depends(get_session)):
    queued = session.exec(select(Mission).where(Mission.status == "queued").order_by(Mission.id.asc())).all()
    next_mission = get_next_eligible_mission(session)
    return {
        "queued_count": len(queued),
        "next_eligible_id": next_mission.id if next_mission else None,
        "queued": queued,
    }


@app.post("/queue/next", tags=["Fila & Worker Autônomo"], summary="Processa a próxima missão elegível da fila")
async def process_next_in_queue(session: Session = Depends(get_session)):
    mission = get_next_eligible_mission(session)
    if not mission:
        return {"processed": False, "detail": "Nenhuma missão elegível na fila."}
    squad = get_squad(mission.squad_id)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {mission.squad_id}")
    outcome = await execute_mission_record(session, mission, squad)
    session.refresh(mission)
    return {"processed": True, "mission": mission, "execution": outcome}

@app.post("/queue/run-all", tags=["Fila & Worker Autônomo"], summary="Executa em sequência todas as missões elegíveis")
async def process_all_in_queue(limit: int = 10, session: Session = Depends(get_session)):
    processed = []
    stopped_reason = None
    for _ in range(max(1, min(limit, 25))):
        ok, reason, _ = can_run_llm_safely()
        if not ok:
            stopped_reason = reason
            break
        mission = get_next_eligible_mission(session)
        if not mission:
            break
        squad = get_squad(mission.squad_id)
        if not squad:
            continue
        outcome = await execute_mission_record(session, mission, squad)
        session.refresh(mission)
        processed.append({"id": mission.id, "squad_id": mission.squad_id, "status": outcome.get("status")})
    return {"processed_count": len(processed), "processed": processed, "stopped_reason": stopped_reason}



class KnowledgeCreate(BaseModel):
    title: str = Field(min_length=3, max_length=250)
    content: str = Field(min_length=10, max_length=20000)
    domain: str = "agents"
    source_type: str = "local_doc"
    source_url: Optional[str] = None
    doi: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    tags: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class FileIngestRequest(BaseModel):
    rel_path: str = Field(min_length=1, max_length=300)
    domain: str = "architecture"
    tags: str = "workspace"
    validated: bool = False


class KnowledgeValidateRequest(BaseModel):
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    promote_collective: bool = False


class ProceduralCreate(BaseModel):
    squad_id: str
    title: str = Field(min_length=3, max_length=200)
    checklist: str = Field(min_length=10, max_length=8000)


@app.post("/knowledge", tags=["RAG, Memória & Pesquisa"], summary="Adiciona item manualmente à base de conhecimento")
def create_knowledge(payload: KnowledgeCreate, session: Session = Depends(get_session)):
    if payload.source_type not in SOURCE_TYPES:
        raise HTTPException(400, f"source_type inválido. Use: {sorted(SOURCE_TYPES)}")
    item = KnowledgeItem(
        title=payload.title,
        content=payload.content,
        domain=payload.domain,
        scope="squad",
        source_type=payload.source_type,
        source_url=payload.source_url,
        doi=payload.doi,
        author=payload.author,
        published_at=payload.published_at,
        tags=payload.tags,
        confidence=payload.confidence,
        validated=False,
    )
    saved = add_knowledge_item(session, item)
    record_event(session, "knowledge_ingested", f"item={saved.id}; domain={saved.domain}; source={saved.source_type}")
    session.refresh(saved)
    return saved


@app.post("/knowledge/ingest-file", tags=["RAG, Memória & Pesquisa"], summary="Ingere arquivo local seguro na base FTS5")
def ingest_workspace_file(payload: FileIngestRequest, session: Session = Depends(get_session)):
    try:
        target = resolve_safe_workspace_file(payload.rel_path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(403, str(exc))

    raw = target.read_text(encoding="utf-8", errors="ignore")
    chunks = chunk_text(raw)
    created_ids: list[int] = []
    for idx, chunk in enumerate(chunks, start=1):
        item = KnowledgeItem(
            title=f"{payload.rel_path} (parte {idx}/{len(chunks)})",
            content=chunk,
            domain=payload.domain,
            scope="squad",
            source_type="local_doc",
            source_url=payload.rel_path,
            tags=payload.tags,
            confidence=0.8 if payload.validated else 0.5,
            validated=payload.validated,
        )
        saved = add_knowledge_item(session, item)
        if saved.id is not None:
            created_ids.append(saved.id)
    record_event(session, "knowledge_file_ingested", f"path={payload.rel_path}; chunks={len(created_ids)}")
    return {"rel_path": payload.rel_path, "chunks_ingested": len(created_ids), "item_ids": created_ids}


@app.get("/knowledge/search", tags=["RAG, Memória & Pesquisa"], summary="Busca citações e trechos no RAG (FTS5)")
def knowledge_search(
    q: str,
    squad_id: Optional[str] = None,
    validated_only: bool = False,
    limit: int = 5,
    modo: str = "auto",
    rrf_k: Optional[int] = None,
    limiar_hibrido: Optional[float] = None,
    vetor_relativo: Optional[float] = None,
    peso_vetor: Optional[float] = None,
    pesquisa: Optional[bool] = None,
    session: Session = Depends(get_session),
):
    """modo: auto (palavras + significado), palavras, hibrido. rrf_k, limiar_hibrido, vetor_relativo e peso_vetor servem para ajuste fino.
    pesquisa: true inclui os artigos científicos; vazio = só quando a pergunta pede (artigo, pesquisa, paper...)."""
    from . import memory as _mem

    if modo not in ("auto", "palavras", "hibrido"):
        raise HTTPException(422, "modo deve ser auto, palavras ou hibrido")
    results = search_knowledge(
        session, q, squad_id=squad_id, validated_only=validated_only, limit=max(1, min(limit, 20)),
        modo=modo, rrf_k=rrf_k, limiar_hibrido=limiar_hibrido, vetor_relativo=vetor_relativo, peso_vetor=peso_vetor,
        pesquisa=pesquisa,
    )
    return {"query": q, "modo": modo, "count": len(results), "results": results,
            "falha_vetorial": _mem.ultima_falha_vetorial if modo != "palavras" else None}


@app.get("/knowledge/vetores", tags=["RAG, Memória & Pesquisa"], summary="Situação da busca por significado (vetores)")
def knowledge_vectors_status(session: Session = Depends(get_session)):
    from .vetores import status as vetores_status

    return vetores_status(session)


@app.post("/knowledge/{item_id}/validate", tags=["RAG, Memória & Pesquisa"], summary="Valida conhecimento antes de promover para collective")
def validate_knowledge(item_id: int, payload: KnowledgeValidateRequest, session: Session = Depends(get_session)):
    item = session.get(KnowledgeItem, item_id)
    if not item:
        raise HTTPException(404, "Item de conhecimento não encontrado")
    updated = validate_knowledge_item(
        session,
        item,
        confidence=payload.confidence,
        promote_collective=payload.promote_collective,
    )
    record_event(
        session,
        "knowledge_validated",
        f"item={updated.id}; scope={updated.scope}; confidence={updated.confidence}",
    )
    session.refresh(updated)
    return updated


@app.get("/memory/episodic", tags=["RAG, Memória & Pesquisa"], summary="Lista memórias episódicas de execuções")
def list_episodic_memory(squad_id: Optional[str] = None, limit: int = 20, session: Session = Depends(get_session)):
    stmt = select(EpisodicMemory)
    if squad_id:
        stmt = stmt.where(EpisodicMemory.squad_id.in_(ids_do_modo(squad_id)))
    rows = session.exec(stmt.order_by(EpisodicMemory.id.desc()).limit(max(1, min(limit, 50)))).all()
    return rows


@app.post("/memory/procedural", tags=["RAG, Memória & Pesquisa"], summary="Registra procedimento reutilizável")
def create_procedural_memory(payload: ProceduralCreate, session: Session = Depends(get_session)):
    if not get_squad(payload.squad_id):
        raise HTTPException(400, f"Squad inválido: {payload.squad_id}")
    proc = ProceduralMemory(squad_id=modo_id(payload.squad_id), title=payload.title, checklist=payload.checklist, approved=True)
    session.add(proc)
    session.commit()
    session.refresh(proc)
    record_event(session, "procedural_memory_created", f"squad={proc.squad_id}; title={proc.title}")
    session.refresh(proc)
    return proc


@app.get("/memory/procedural", tags=["RAG, Memória & Pesquisa"], summary="Lista procedimentos salvos")
def list_procedural_memory(squad_id: Optional[str] = None, session: Session = Depends(get_session)):
    stmt = select(ProceduralMemory)
    if squad_id:
        stmt = stmt.where(ProceduralMemory.squad_id.in_(ids_do_modo(squad_id)))
    return session.exec(stmt.order_by(ProceduralMemory.id.desc())).all()


class ResearchDiscoverRequest(BaseModel):
    squad_id: str = "agents"
    query: Optional[str] = Field(default=None, max_length=300)
    source: str = Field(default="both", pattern="^(arxiv|openalex|both)$")
    max_results: int = Field(default=5, ge=1, le=10)
    ingest: bool = True


@app.get("/research/plans", tags=["RAG, Memória & Pesquisa"], summary="Lista os 12 planos de pesquisa científica")
def research_plans():
    return {"total_domains": len(RESEARCH_PLANS), "plans": RESEARCH_PLANS}


@app.get("/research/coverage", tags=["RAG, Memória & Pesquisa"], summary="Mostra cobertura de artigos por squad")
def research_coverage(session: Session = Depends(get_session)):
    return compute_research_coverage(session, target_per_domain=10)


@app.post("/research/discover", tags=["RAG, Memória & Pesquisa"], summary="Coleta novos artigos no arXiv e OpenAlex")
async def research_discover(payload: ResearchDiscoverRequest, session: Session = Depends(get_session)):
    if not get_squad(payload.squad_id):
        raise HTTPException(400, f"Squad inválido: {payload.squad_id}")
    plan = RESEARCH_PLANS.get(payload.squad_id, {})
    query = payload.query or plan.get("query") or payload.squad_id
    candidates: list[dict] = []
    errors: list[str] = []

    if payload.source in {"arxiv", "both"}:
        try:
            candidates.extend(await fetch_arxiv(query, max_results=payload.max_results))
        except Exception as exc:
            errors.append(f"arxiv: {exc}")

    if payload.source in {"openalex", "both"}:
        try:
            candidates.extend(await fetch_openalex(query, max_results=payload.max_results))
        except Exception as exc:
            errors.append(f"openalex: {exc}")

    summary = deduplicate_and_ingest(
        session,
        candidates,
        domain=payload.squad_id,
        tags=f"scientific,{payload.squad_id}",
        ingest=payload.ingest,
    )
    record_event(
        session,
        "research_discovery",
        f"squad={payload.squad_id}; discovered={summary['discovered']}; accepted={summary['accepted']}; dup={summary['skipped_duplicates']}",
    )
    return {"squad_id": payload.squad_id, "query": query, "errors": errors, **summary}


class WorkerStartRequest(BaseModel):
    interval_seconds: Optional[int] = Field(default=None, ge=5, le=3600)


@app.get("/system/resources", tags=["Sistema & Saúde"], summary="Telemetria atual de RAM, CPU, Ollama e Worker")
async def system_resources():
    safe, reason, snap = can_run_llm_safely()
    ollama = await check_ollama_ready()
    return {
        "safe_for_llm": safe,
        "policy_reason": reason,
        "resources": snap,
        "ollama": ollama,
        "worker": worker.status(),
    }


@app.get("/worker/status", tags=["Fila & Worker Autônomo"], summary="Status atual do worker em segundo plano")
def worker_status():
    return worker.status()


@app.post("/worker/start", tags=["Fila & Worker Autônomo"], summary="Inicia o worker automático")
async def worker_start(payload: Optional[WorkerStartRequest] = None, session: Session = Depends(get_session)):
    interval = payload.interval_seconds if payload else None
    st = worker.start(interval)
    record_event(session, "worker_started", f"interval={st['interval_seconds']}s")
    return st


@app.post("/worker/stop", tags=["Fila & Worker Autônomo"], summary="Para o worker automático")
async def worker_stop(session: Session = Depends(get_session)):
    st = await worker.stop()
    record_event(session, "worker_stopped", "Worker parado com segurança")
    return st


@app.post("/worker/tick", tags=["Fila & Worker Autônomo"], summary="Executa um ciclo manual do worker")
async def worker_tick():
    return await worker.run_once()


@app.get("/reports/summary", tags=["Sistema & Saúde"], summary="Resumo consolidado de missões e saúde")
def reports_summary(session: Session = Depends(get_session)):
    all_missions = list_missions(session)
    by_status: dict[str, int] = {}
    for m in all_missions:
        by_status[m.status] = by_status.get(m.status, 0) + 1
    audit_count = len(session.exec(select(AuditEvent)).all())
    coverage = compute_research_coverage(session, target_per_domain=10)
    safe, reason, snap = can_run_llm_safely()
    return {
        "missions_total": len(all_missions),
        "missions_by_status": by_status,
        "audit_events_total": audit_count,
        "research": {
            "total_sources": coverage["total_sources"],
            "total_validated": coverage["total_validated"],
            "target_total": coverage["target_total"],
            "goal_met": coverage["goal_met"],
        },
        "resources": snap,
        "safe_for_llm": safe,
        "policy_reason": reason,
        "worker": worker.status(),
    }


@app.get("/events/recent", tags=["Entregáveis & Eventos SSE"], summary="Últimos eventos do barramento cognitivo")
def recent_events(limit: int = 40):
    return {"active_mind": bus.active_mind, "events": bus.recent(max(1, min(limit, 80)))}


@app.get("/events/stream", tags=["Entregáveis & Eventos SSE"], summary="Stream Server-Sent Events (SSE) em tempo real")
async def stream_events():
    return StreamingResponse(
        bus.subscribe(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/deliverables", tags=["Entregáveis & Eventos SSE"], summary="Lista entregáveis gerados em deliverables/")
def list_deliverables():
    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    files = []
    for f in sorted(DELIVERABLES_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if f.is_file() and f.suffix.lower() in {".md", ".html", ".txt"}:
            files.append({
                "filename": f.name,
                "path": f"deliverables/{f.name}",
                "size_bytes": f.stat().st_size,
                "url": f"/deliverables/{f.name}",
            })
    return {"count": len(files), "deliverables": files}


@app.get("/deliverables/{filename}", tags=["Entregáveis & Eventos SSE"], summary="Abre o conteúdo de um entregável")
def read_deliverable(filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(403, "Nome de arquivo inválido.")
    target = (DELIVERABLES_DIR / filename).resolve()
    try:
        target.relative_to(DELIVERABLES_DIR.resolve())
    except ValueError:
        raise HTTPException(403, "Caminho fora da pasta deliverables.")
    if not target.is_file():
        raise HTTPException(404, "Entregável não encontrado.")
    content = target.read_text(encoding="utf-8", errors="ignore")
    if target.suffix.lower() == ".html":
        return HTMLResponse(content, headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"})
    return PlainTextResponse(content, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/providers", tags=["Sistema & Saúde"], summary="Lista provedores LLM configurados no .env")
def list_providers():
    return {"default": settings.llm_provider, "providers": configured_providers()}


@app.post("/mcp", tags=["Antigravity & Segundo Cérebro"], summary="Endpoint HTTP JSON-RPC 2.0 do servidor MCP")
async def mcp_http_endpoint(payload: dict):
    resp = await handle_jsonrpc(payload)
    return resp or {"ok": True}


@app.get("/antigravity/status", tags=["Antigravity & Segundo Cérebro"], summary="Lista projetos, skills e MCPs do Antigravity")
def antigravity_status():
    return get_antigravity_status()


@app.post("/antigravity/sync-brain", tags=["Antigravity & Segundo Cérebro"], summary="Reindexa todas as notas do Segundo Cérebro (Obsidian)")
def antigravity_sync_brain():
    import sys
    brain_dir = Path.home() / ".segundo-cerebro"
    if not (brain_dir / "brain.py").exists():
        raise HTTPException(404, "Segundo Cérebro não encontrado em ~/.segundo-cerebro")
    sys.path.insert(0, str(brain_dir))
    import brain
    count = brain.index_vault()
    return {"ok": True, "indexed_notes": count}


class DispatchRequest(BaseModel):
    target: str = Field(default="claude", pattern="^(antigravity|claude)$")
    launch: bool = True


@app.post("/missions/{mission_id}/dispatch", tags=["Antigravity & Segundo Cérebro"], summary="Envia handoff da missão para Antigravity ou Claude")
async def dispatch_mission(mission_id: int, payload: DispatchRequest, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    squad = get_squad(mission.squad_id)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {mission.squad_id}")
    if mission.status == "queued":
        await execute_mission_record(session, mission, squad)
        session.refresh(mission)
    # Simulada pode ir para o Claude/Antigravity: é justamente quando o modelo local falhou.
    if mission.status not in FINISHED_STATUSES:
        raise HTTPException(409, f"Missão ainda não concluída pelo MASTER AI (status={mission.status})")
    mission.target_executor = payload.target
    session.add(mission)
    session.commit()
    plan_result = mission.result or ""
    from .db import MissionStep
    user_msgs = session.exec(
        select(MissionStep)
        .where(MissionStep.mission_id == mission.id, MissionStep.role == "user")
        .order_by(MissionStep.id.desc())
        .limit(3)
    ).all()
    if user_msgs:
        conversa = "\n".join(f"- {s.output}" for s in reversed(user_msgs) if s.output)
        plan_result = f"### Últimas mensagens do Hagy no chat da missão\n{conversa}\n\n### Resposta mais recente do squad\n{plan_result}"
    handoff = dispatch_mission_handoff(
        mission_id=mission.id,
        objective=mission.objective,
        squad_name=squad.name,
        squad_leader=squad.leader,
        plan_result=plan_result,
        target=payload.target,
        launch=payload.launch,
    )
    record_event(session, "mission_dispatched", f"target={payload.target}; launched={handoff['launched']}", mission.id)
    bus.publish("mind_routing", squad.id, payload.target, handoff["detail"], mission_id=mission.id, stage="completed")
    return handoff


@app.get("/handoffs/pending", tags=["Antigravity & Segundo Cérebro"], summary="Caixa de entrada do Claude: handoffs ainda não concluídos")
def pending_handoffs(session: Session = Depends(get_session)):
    from .db import list_pending_claude_handoffs
    pending = list_pending_claude_handoffs(session)
    return {"count": len(pending), "pending": pending}


class HandoffCompleteRequest(BaseModel):
    summary: str = Field(min_length=4, max_length=8000)
    executor: str = Field(default="claude", pattern="^(antigravity|claude)$")


@app.post("/missions/{mission_id}/complete-handoff", tags=["Antigravity & Segundo Cérebro"], summary="Registra a conclusão de um handoff executado no Antigravity ou Claude")
def complete_handoff(mission_id: int, payload: HandoffCompleteRequest, session: Session = Depends(get_session)):
    from .db import record_step
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    mission.status = "completed"
    mission.mode = payload.executor
    prev = (mission.result or "").strip()
    mission.result = f"{prev}\n\n---\n### Execução Concluída ({payload.executor})\n{payload.summary}".strip()
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    session.refresh(mission)
    record_step(session, mission.id, role=payload.executor, title=f"Execução concluída ({payload.executor})", output=payload.summary, status="completed")
    session.add(EpisodicMemory(mission_id=mission.id, squad_id=mission.squad_id, summary=payload.summary[:400], outcome_status="completed"))
    session.commit()
    learn_from_mission(
        session=session,
        mission_id=mission.id,
        squad_id=mission.squad_id,
        objective=mission.objective,
        result_text=payload.summary,
        origin="handoff_completion",
    )
    record_event(session, "handoff_completed", f"executor={payload.executor}", mission.id)
    bus.publish("mind_completed", payload.executor, "orchestrator", f"Handoff #{mission.id} concluído por {payload.executor}", mission_id=mission.id, stage="completed")
    return {"ok": True, "mission_id": mission.id, "status": mission.status, "executor": payload.executor}


@app.post("/missions/{mission_id}/retry", tags=["Squads & Missões"], summary="Reenfileira e opcionalmente reexecuta uma missão")
async def retry_mission(mission_id: int, run_now: bool = False, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    mission.status = "queued"
    mission.error = None
    mission.updated_at = datetime.now(timezone.utc)
    session.add(mission)
    session.commit()
    session.refresh(mission)
    record_event(session, "mission_retried", f"run_now={run_now}", mission.id)
    if run_now:
        squad = get_squad(mission.squad_id)
        if not squad:
            raise HTTPException(400, f"Squad inválido: {mission.squad_id}")
        outcome = await execute_mission_record(session, mission, squad)
        return {"mission_id": mission.id, "retried": True, "outcome": outcome}
    return {"mission_id": mission.id, "retried": True, "status": mission.status}


@app.post("/research/validate-batch", tags=["RAG, Memória & Pesquisa"], summary="Valida em lote fontes acadêmicas verificáveis (DOI / arXiv / OpenAlex)")
def validate_research_batch(session: Session = Depends(get_session)):
    items = session.exec(select(KnowledgeItem).where(KnowledgeItem.validated == False)).all()  # noqa: E712
    validated_count = 0
    for it in items:
        url = (it.source_url or "").lower()
        if it.doi or "arxiv.org" in url or "openalex.org" in url:
            it.validated = True
            it.scope = "collective"
            session.add(it)
            validated_count += 1
    session.commit()
    if validated_count:
        record_event(session, "research_batch_validated", f"validated={validated_count}")
    return {"ok": True, "newly_validated": validated_count}


@app.post("/learning/consolidate", tags=["RAG, Memória & Pesquisa"], summary="Consolida todos os artigos em base de aprendizados e dossiês no Obsidian")
def consolidate_learning(sync_obsidian: bool = True, session: Session = Depends(get_session)):
    res = distill_all_articles(session, sync_obsidian=sync_obsidian)
    record_event(session, "learning_consolidated", f"insights={res['insights_created']}; obsidian={res['obsidian_dossiers_updated']}")
    return res


@app.post("/learning/sync-claude", tags=["RAG, Memória & Pesquisa"], summary="Aprende agora com o Obsidian (notas do Claude e do Hagy)")
def sync_claude_learning(session: Session = Depends(get_session)):
    res = sync_claude_notes(session)
    if res.get("ok"):
        record_event(
            session,
            "claude_learning_synced",
            f"new={res['new']}; updated={res['updated']}; removed={res.get('removed', 0)}",
        )
        if res.get("new") or res.get("updated") or res.get("removed"):
            from .claude_sync import vault_dir
            from .second_brain import reindex_second_brain

            res["reindexed"] = reindex_second_brain(vault_dir())
    return res


@app.get("/learning/claude-status", tags=["RAG, Memória & Pesquisa"], summary="Mostra o que o MASTER AI já aprendeu com o Claude e com o Obsidian")
def claude_learning_status(session: Session = Depends(get_session)):
    return {**claude_sync_status(session), "loop": claude_sync_loop.status()}


@app.get("/learning/summary", tags=["RAG, Memória & Pesquisa"], summary="Lista aprendizados consolidados e técnicas aprendidas com o uso")
def learning_summary(limit: int = 20, session: Session = Depends(get_session)):
    rows = list(session.exec(select(LearnedInsight).order_by(LearnedInsight.id.desc()).limit(max(1, min(limit, 100)))).all())
    total = len(session.exec(select(LearnedInsight)).all())
    return {"total_insights": total, "recent": rows}


@app.get("/subagents", tags=["Squads & Missões"], summary="Lista os 15 Xquads (183 subagentes) mapeados aos 12 squads")
def get_subagents(squad_id: Optional[str] = None):
    items = list_subagents_for_squad(squad_id)
    return {"xquads_count": len(items), "total_subagents": sum(i["agents_count"] for i in items), "subagents": items}


@app.post("/missions/chain", tags=["Squads & Missões"], summary="Decompõe automaticamente 1 missão em cadeia de 3 etapas dependentes (ideal para modelos 7B/8B)")
async def create_mission_chain(payload: MissionCreate, run_now: bool = False, session: Session = Depends(get_session)):
    squad = get_squad(payload.squad_id) if payload.squad_id else route_objective(payload.objective)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {payload.squad_id}")

    stages = [
        ("Etapa 1/3 (Diagnóstico e Contexto)", f"Etapa 1/3 — Diagnóstico e Contexto: Levantar requisitos, restrições e referências do RAG/Obsidian para: {payload.objective}", "master_ai", False),
        ("Etapa 2/3 (Arquitetura e Plano)", f"Etapa 2/3 — Arquitetura e Plano Concreto: Com base no diagnóstico anterior, estruturar solução técnica executável para: {payload.objective}", "master_ai", False),
        ("Etapa 3/3 (Validação e Entrega Final)", f"Etapa 3/3 — Validação, Riscos e Entrega Final: Revisar lacunas, critérios de teste e consolidar entrega/handoff para: {payload.objective}", payload.target_executor, payload.require_review or payload.risk in {"high", "critical"}),
    ]

    created = []
    prev_id = payload.depends_on_id
    for label, stage_obj, exec_target, rev_flag in stages:
        rev_id = squad.review_squad_id if rev_flag else None
        m = Mission(
            objective=stage_obj[:4000],
            risk=payload.risk if exec_target != "master_ai" or label.startswith("Etapa 3") else "low",
            priority=payload.priority,
            squad_id=squad.id,
            depends_on_id=prev_id,
            provider=payload.provider,
        ollama_model=payload.ollama_model,
            target_executor=exec_target,
            reviewer_squad_id=rev_id,
            review_status="pending" if rev_id else None,
        )
        session.add(m)
        session.commit()
        session.refresh(m)
        prev_id = m.id
        created.append(m)
        record_event(session, "mission_created", f"{label} -> {squad.name} (depends_on={m.depends_on_id})", m.id)

    if run_now:
        for m in created:
            await execute_mission_record(session, m, squad)
            session.refresh(m)

    for m in created:
        session.refresh(m)
    return {"ok": True, "chain": [m.model_dump(mode="json") for m in created], "final_mission_id": created[-1].id}


class MissionChatRequest(BaseModel):
    message: str = Field(min_length=2, max_length=4000)
    ollama_model: Optional[str] = Field(default=None, max_length=80)


@app.post("/missions/{mission_id}/chat", tags=["Squads & Missões"], summary="Conversa contínua com o squad na missão (streaming em tempo real via SSE)")
async def chat_mission(mission_id: int, payload: MissionChatRequest, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    squad = get_squad(mission.squad_id)
    if not squad:
        raise HTTPException(400, f"Squad inválido: {mission.squad_id}")
    return await chat_mission_record(session, mission, squad, payload.message, ollama_model=payload.ollama_model)
