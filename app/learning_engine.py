"""Motor de Autoaprendizado Contínuo — destila todos os artigos e aprende com cada missão."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from sqlmodel import SQLModel, Field, Session, select

from .memory import KnowledgeItem, add_knowledge_item
from .squads import SQUADS, get_squad


class LearnedInsight(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    domain: str
    title: str
    technique: str
    origin: str = "rag_articles"  # rag_articles | mission_execution | handoff_completion
    source_count: int = 1
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def _load_brain():
    brain_dir = Path.home() / ".segundo-cerebro"
    if not (brain_dir / "brain.py").exists():
        return None
    if str(brain_dir) not in sys.path:
        sys.path.insert(0, str(brain_dir))
    import brain
    return brain


def _extract_key_lines(text: str, max_items: int = 5) -> list[str]:
    lines = []
    for raw in (text or "").splitlines():
        s = raw.strip(" -*•\t")
        if len(s) >= 24 and not s.startswith("#") and not s.startswith("http"):
            lines.append(s[:220])
        if len(lines) >= max_items:
            break
    if not lines and text:
        clean = re.sub(r"\s+", " ", text).strip()
        if clean:
            lines.append(clean[:220])
    return lines


def distill_all_articles(session: Session, sync_obsidian: bool = True) -> dict:
    """Consolida todos os artigos do KnowledgeItem por domínio na base interna e no Obsidian."""
    brain = _load_brain() if sync_obsidian else None
    created_insights = 0
    updated_obsidian = 0

    for squad in SQUADS:
        articles = list(
            session.exec(
                select(KnowledgeItem)
                .where(KnowledgeItem.domain == squad.id, KnowledgeItem.source_type.notin_(("distilled_learning", "mission_learning")))
                .order_by(KnowledgeItem.id.desc())
            ).all()
        )
        if not articles:
            continue

        # Agrupa técnicas e títulos reais de todos os artigos do domínio
        bullets: list[str] = []
        dois: list[str] = []
        for art in articles:
            snippet = re.sub(r"\s+", " ", art.content).strip()[:160]
            bullets.append(f"- [{art.id}] **{art.title}**: {snippet}")
            if art.doi:
                dois.append(art.doi)

        insight_title = f"Base Consolidada ({squad.name}): {len(articles)} artigos"
        already = session.exec(
            select(LearnedInsight).where(
                LearnedInsight.domain == squad.id,
                LearnedInsight.origin == "rag_articles",
                LearnedInsight.source_count == len(articles),
            )
        ).first()

        summary_text = (
            f"Domínio {squad.name} ({squad.leader}) consolidado a partir de {len(articles)} artigos científicos "
            f"({len(dois)} com DOI). Principais temas: "
            + "; ".join(a.title for a in articles[:8])
        )

        if not already:
            ins = LearnedInsight(
                domain=squad.id,
                title=insight_title,
                technique=summary_text[:1500],
                origin="rag_articles",
                source_count=len(articles),
            )
            session.add(ins)
            session.commit()
            created_insights += 1

            # Também injeta no RAG FTS5 como conhecimento destilado validado
            add_knowledge_item(
                session,
                KnowledgeItem(
                    title=insight_title,
                    content=summary_text + "\n" + "\n".join(bullets[:25]),
                    source_type="distilled_learning",
                    domain=squad.id,
                    scope="collective",
                    confidence=0.9,
                    validated=True,
                    tags=f"distilled,{squad.id}",
                ),
            )

        if brain is not None:
            obs_dir = brain.VAULT_DIR / "06_APRENDIZADOS"
            obs_dir.mkdir(parents=True, exist_ok=True)
            obs_file = obs_dir / f"Base_Conhecimento_{squad.id}.md"
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            md = "\n".join(
                [
                    "---",
                    f"title: Base de Aprendizado — {squad.name}",
                    "projeto: master-ai-mvp",
                    "categoria: 06_APRENDIZADOS",
                    f"stack: [MASTER_AI, RAG, {squad.id}]",
                    f"tags: [Aprendizados, RAG, Stack, {squad.id}]",
                    f"data: {now_str}",
                    "---",
                    f"# Base de Aprendizado — {squad.name}",
                    "",
                    f"**Líder:** {squad.leader} | **Artigos consolidados:** `{len(articles)}` | **Atualizado:** `{now_str}`",
                    "",
                    "## Síntese Automática",
                    summary_text,
                    "",
                    "## Artigos Estudados",
                    *bullets,
                    "",
                    "## Conexões",
                    "- [[_INDICE_GERAL]]",
                    "- [[_INDICE_APRENDIZADOS]]",
                    "",
                ]
            )
            obs_file.write_text(md, encoding="utf-8")
            updated_obsidian += 1

    if brain is not None and updated_obsidian:
        brain.index_vault()

    return {
        "ok": True,
        "insights_created": created_insights,
        "obsidian_dossiers_updated": updated_obsidian,
    }


def learn_from_mission(
    session: Session,
    mission_id: int,
    squad_id: str,
    objective: str,
    result_text: str,
    origin: str = "mission_execution",
) -> Optional[LearnedInsight]:
    """Autoalimenta o RAG interno e o Obsidian com o aprendizado de cada missão real concluída."""
    if not result_text or len(result_text.strip()) < 20:
        return None
    squad = get_squad(squad_id)
    squad_name = squad.name if squad else squad_id
    key_lines = _extract_key_lines(result_text, max_items=4)
    technique = " | ".join(key_lines)[:1200]
    title = f"Aprendizado Missão #{mission_id}: {objective[:70]}"

    ins = LearnedInsight(
        domain=squad_id,
        title=title,
        technique=technique,
        origin=origin,
        source_count=1,
    )
    session.add(ins)
    session.commit()
    session.refresh(ins)

    # Autoalimenta o RAG FTS5 do MASTER AI para futuras missões encontrarem essa técnica
    add_knowledge_item(
        session,
        KnowledgeItem(
            title=title,
            content=f"Objetivo: {objective}\nSquad: {squad_name}\nTécnicas e padrões aprendidos:\n" + "\n".join(f"- {l}" for l in key_lines),
            source_type="mission_learning",
            domain=squad_id,
            scope="collective",
            confidence=0.85,
            validated=True,
            tags=f"auto_learning,{squad_id},{origin}",
        ),
    )
    return ins
