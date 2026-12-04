from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from .orchestrator import DELIVERABLES_DIR
from .events import bus
from .llm import configured_providers
from .antigravity_bridge import get_antigravity_status, dispatch_mission_handoff
from .mcp_server import handle_jsonrpc
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from .config import settings
from .db import (
    init_db,
    get_session,
    Mission,
    DONE_STATUSES,
    AuditEvent,
    record_event,
    get_mission,
    list_missions,
    list_mission_steps,
    recover_interrupted_missions,
    get_next_eligible_mission,
)
from .squads import public_squads, route_objective, get_squad
from .orchestrator import execute_mission_record, review_mission_record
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
    try:
        yield
    finally:
        await worker.stop()


app = FastAPI(title=settings.app_name, version="1.2.0", lifespan=lifespan)


class MissionCreate(BaseModel):
    objective: str = Field(min_length=8, max_length=4000)
    risk: str = Field(default="low", pattern="^(low|medium|high|critical)$")
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    depends_on_id: Optional[int] = None
    squad_id: Optional[str] = None
    require_review: bool = False
    provider: Optional[str] = Field(default=None, pattern="^(ollama|openai|gemini|anthropic)$")
    target_executor: str = Field(default="master_ai", pattern="^(master_ai|antigravity|claude)$")


class ApprovalRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)



DASHBOARD_HTML = Path(__file__).resolve().parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return DASHBOARD_HTML.read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.app_name, "version": "1.2.0"}


@app.get("/squads")
def squads():
    return public_squads()


@app.post("/missions")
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


@app.get("/missions")
def missions(session: Session = Depends(get_session)):
    return list_missions(session)


@app.get("/missions/{mission_id}")
def mission_detail(mission_id: int, session: Session = Depends(get_session)):
    mission = get_mission(session, mission_id)
    if not mission:
        raise HTTPException(404, "Missão não encontrada")
    events = session.exec(select(AuditEvent).where(AuditEvent.mission_id == mission_id)).all()
    steps = list_mission_steps(session, mission_id)
    return {"mission": mission, "steps": steps, "audit": events}


@app.post("/missions/{mission_id}/run")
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


@app.post("/missions/{mission_id}/approve")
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


@app.post("/missions/{mission_id}/review")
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


@app.get("/queue")
def queue_status(session: Session = Depends(get_session)):
    queued = session.exec(select(Mission).where(Mission.status == "queued").order_by(Mission.id.asc())).all()
    next_mission = get_next_eligible_mission(session)
    return {
        "queued_count": len(queued),
        "next_eligible_id": next_mission.id if next_mission else None,
        "queued": queued,
    }


@app.post("/queue/next")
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

@app.post("/queue/run-all")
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


@app.post("/knowledge")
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


@app.post("/knowledge/ingest-file")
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


@app.get("/knowledge/search")
def knowledge_search(
    q: str,
    squad_id: Optional[str] = None,
    validated_only: bool = False,
    limit: int = 5,
    session: Session = Depends(get_session),
):
    results = search_knowledge(session, q, squad_id=squad_id, validated_only=validated_only, limit=max(1, min(limit, 20)))
    return {"query": q, "count": len(results), "results": results}


@app.post("/knowledge/{item_id}/validate")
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


@app.get("/memory/episodic")
def list_episodic_memory(squad_id: Optional[str] = None, limit: int = 20, session: Session = Depends(get_session)):
    stmt = select(EpisodicMemory)
    if squad_id:
        stmt = stmt.where(EpisodicMemory.squad_id == squad_id)
    rows = session.exec(stmt.order_by(EpisodicMemory.id.desc()).limit(max(1, min(limit, 50)))).all()
    return rows


@app.post("/memory/procedural")
def create_procedural_memory(payload: ProceduralCreate, session: Session = Depends(get_session)):
    if not get_squad(payload.squad_id):
        raise HTTPException(400, f"Squad inválido: {payload.squad_id}")
    proc = ProceduralMemory(squad_id=payload.squad_id, title=payload.title, checklist=payload.checklist, approved=True)
    session.add(proc)
    session.commit()
    session.refresh(proc)
    record_event(session, "procedural_memory_created", f"squad={proc.squad_id}; title={proc.title}")
    session.refresh(proc)
    return proc


@app.get("/memory/procedural")
def list_procedural_memory(squad_id: Optional[str] = None, session: Session = Depends(get_session)):
    stmt = select(ProceduralMemory)
    if squad_id:
        stmt = stmt.where(ProceduralMemory.squad_id == squad_id)
    return session.exec(stmt.order_by(ProceduralMemory.id.desc())).all()


class ResearchDiscoverRequest(BaseModel):
    squad_id: str = "agents"
    query: Optional[str] = Field(default=None, max_length=300)
    source: str = Field(default="both", pattern="^(arxiv|openalex|both)$")
    max_results: int = Field(default=5, ge=1, le=10)
    ingest: bool = True


@app.get("/research/plans")
def research_plans():
    return {"total_domains": len(RESEARCH_PLANS), "plans": RESEARCH_PLANS}


@app.get("/research/coverage")
def research_coverage(session: Session = Depends(get_session)):
    return compute_research_coverage(session, target_per_domain=10)


@app.post("/research/discover")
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


@app.get("/system/resources")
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


@app.get("/worker/status")
def worker_status():
    return worker.status()


@app.post("/worker/start")
async def worker_start(payload: Optional[WorkerStartRequest] = None, session: Session = Depends(get_session)):
    interval = payload.interval_seconds if payload else None
    st = worker.start(interval)
    record_event(session, "worker_started", f"interval={st['interval_seconds']}s")
    return st


@app.post("/worker/stop")
async def worker_stop(session: Session = Depends(get_session)):
    st = await worker.stop()
    record_event(session, "worker_stopped", "Worker parado com segurança")
    return st


@app.post("/worker/tick")
async def worker_tick():
    return await worker.run_once()


@app.get("/reports/summary")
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


@app.get("/events/recent")
def recent_events(limit: int = 40):
    return {"active_mind": bus.active_mind, "events": bus.recent(max(1, min(limit, 80)))}


@app.get("/events/stream")
async def stream_events():
    return StreamingResponse(
        bus.subscribe(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/deliverables")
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


@app.get("/deliverables/{filename}")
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
        return HTMLResponse(content)
    return PlainTextResponse(content)


@app.get("/providers")
def list_providers():
    return {"default": settings.llm_provider, "providers": configured_providers()}


@app.post("/mcp")
async def mcp_http_endpoint(payload: dict):
    resp = await handle_jsonrpc(payload)
    return resp or {"ok": True}


@app.get("/antigravity/status")
def antigravity_status():
    return get_antigravity_status()


@app.post("/antigravity/sync-brain")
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
    target: str = Field(default="antigravity", pattern="^(antigravity|claude)$")
    launch: bool = True


@app.post("/missions/{mission_id}/dispatch")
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
    if mission.status not in DONE_STATUSES:
        raise HTTPException(409, f"Missão ainda não concluída pelo MASTER AI (status={mission.status})")
    mission.target_executor = payload.target
    session.add(mission)
    session.commit()
    handoff = dispatch_mission_handoff(
        mission_id=mission.id,
        objective=mission.objective,
        squad_name=squad.name,
        squad_leader=squad.leader,
        plan_result=mission.result or "",
        target=payload.target,
        launch=payload.launch,
    )
    record_event(session, "mission_dispatched", f"target={payload.target}; launched={handoff['launched']}", mission.id)
    bus.publish("mind_routing", squad.id, payload.target, handoff["detail"], mission_id=mission.id, stage="completed")
    return handoff
