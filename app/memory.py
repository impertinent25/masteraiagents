from pathlib import Path
from datetime import datetime, timezone
from typing import Optional
import re
from sqlalchemy import text
from sqlmodel import SQLModel, Field, Session, select

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BLOCKED_FILENAMES = {".env", ".env.local", "master_ai.db"}
ALLOWED_EXTENSIONS = {".md", ".txt", ".py", ".json", ".yaml", ".yml"}

SOURCE_TYPES = {
    "primary_source",
    "official_docs",
    "peer_reviewed",
    "preprint",
    "tech_post",
    "opinion",
    "local_doc",
    "claude_session",
}


class KnowledgeItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    content: str
    domain: str = "agents"
    scope: str = "squad"  # "squad" | "collective"
    source_type: str = "local_doc"
    source_url: Optional[str] = None
    doi: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    accessed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).date().isoformat())
    tags: str = ""
    confidence: float = 0.5
    validated: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EpisodicMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mission_id: int
    squad_id: str
    summary: str
    outcome_status: str
    lessons: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProceduralMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    squad_id: str
    title: str
    checklist: str
    approved: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def init_memory_fts(engine):
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts "
                "USING fts5(item_id UNINDEXED, title, content, tags, domain UNINDEXED)"
            )
        )


def _sync_fts(session: Session, item: KnowledgeItem):
    conn = session.connection()
    conn.execute(text("DELETE FROM knowledge_fts WHERE item_id = :id"), {"id": item.id})
    conn.execute(
        text(
            "INSERT INTO knowledge_fts (item_id, title, content, tags, domain) "
            "VALUES (:id, :title, :content, :tags, :domain)"
        ),
        {"id": item.id, "title": item.title, "content": item.content, "tags": item.tags, "domain": item.domain},
    )


def add_knowledge_item(session: Session, item: KnowledgeItem) -> KnowledgeItem:
    if item.scope == "collective" and not item.validated:
        item.scope = "squad"
    session.add(item)
    session.commit()
    session.refresh(item)
    _sync_fts(session, item)
    session.commit()
    return item


def validate_knowledge_item(
    session: Session,
    item: KnowledgeItem,
    confidence: float = 0.85,
    promote_collective: bool = False,
) -> KnowledgeItem:
    item.validated = True
    item.confidence = max(0.0, min(1.0, confidence))
    if promote_collective:
        item.scope = "collective"
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def chunk_text(content: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    clean = content.strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(0, end - overlap)
    return chunks


def resolve_safe_workspace_file(rel_path: str) -> Path:
    candidate = (PROJECT_ROOT / rel_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError as exc:
        raise ValueError("Caminho fora do workspace autorizado.") from exc
    if candidate.name.lower() in BLOCKED_FILENAMES or candidate.name.startswith(".env"):
        raise ValueError("Arquivo sensível bloqueado pela política de segurança.")
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Extensão não permitida para ingestão: {candidate.suffix}")
    if not candidate.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {rel_path}")
    return candidate


def format_citation(item: KnowledgeItem) -> str:
    ref = item.doi or item.source_url or "local"
    status = "validado" if item.validated else "não-validado"
    return f"[Fonte #{item.id}: {item.title} | {item.source_type} | {ref} | {status}]"


def search_knowledge(
    session: Session,
    query: str,
    squad_id: Optional[str] = None,
    validated_only: bool = False,
    limit: int = 5,
) -> list[dict]:
    tokens = re.findall(r"[0-9A-Za-zÀ-ÿ_]{2,}", query)
    matched_ids: list[int] = []
    if tokens:
        fts_query = " OR ".join(tokens[:8])
        try:
            rows = session.connection().execute(
                text(
                    "SELECT item_id FROM knowledge_fts "
                    "WHERE knowledge_fts MATCH :q ORDER BY rank LIMIT :lim"
                ),
                {"q": fts_query, "lim": limit * 4},
            ).fetchall()
            matched_ids = [int(r[0]) for r in rows]
        except Exception:
            matched_ids = []

    items: list[KnowledgeItem] = []
    if matched_ids:
        all_candidates = session.exec(select(KnowledgeItem).where(KnowledgeItem.id.in_(matched_ids))).all()
        by_id = {it.id: it for it in all_candidates}
        items = [by_id[mid] for mid in matched_ids if mid in by_id]
    else:
        items = list(session.exec(select(KnowledgeItem).order_by(KnowledgeItem.id.desc()).limit(50)).all())

    filtered: list[KnowledgeItem] = []
    for it in items:
        if validated_only and not it.validated:
            continue
        if squad_id and it.domain != squad_id and it.scope != "collective":
            continue
        filtered.append(it)
        if len(filtered) >= limit:
            break

    return [
        {
            "id": it.id,
            "title": it.title,
            "domain": it.domain,
            "scope": it.scope,
            "source_type": it.source_type,
            "source_url": it.source_url,
            "doi": it.doi,
            "confidence": it.confidence,
            "validated": it.validated,
            "snippet": it.content[:350],
            "citation": format_citation(it),
        }
        for it in filtered
    ]


def build_rag_context(session: Session, objective: str, squad_id: str, limit: int = 3) -> str:
    hits = search_knowledge(session, objective, squad_id=squad_id, validated_only=False, limit=limit)
    episodes = session.exec(
        select(EpisodicMemory)
        .where(EpisodicMemory.squad_id == squad_id)
        .order_by(EpisodicMemory.id.desc())
        .limit(2)
    ).all()
    procedures = session.exec(
        select(ProceduralMemory)
        .where(ProceduralMemory.squad_id == squad_id, ProceduralMemory.approved == True)  # noqa: E712
        .order_by(ProceduralMemory.id.desc())
        .limit(2)
    ).all()

    parts: list[str] = []
    if hits:
        parts.append("Base de conhecimento (RAG - cite as fontes pelo ID quando usar):")
        for h in hits:
            parts.append(f"- {h['citation']}\n  Conteúdo: {h['snippet']}")
    if procedures:
        parts.append("Memória procedural aprovada do squad:")
        for p in procedures:
            parts.append(f"- {p.title}: {p.checklist[:300]}")
    if episodes:
        parts.append("Memória episódica recente do squad:")
        for ep in episodes:
            parts.append(f"- Missão #{ep.mission_id} ({ep.outcome_status}): {ep.summary[:220]}")
    return "\n".join(parts)
