"""Motor de Autoaprendizado Contínuo — destila todos os artigos e aprende com cada missão."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from sqlmodel import SQLModel, Field, Session, select

from .memory import KnowledgeItem, add_knowledge_item
from .squads import TEMAS_PESQUISA, get_squad, get_tema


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

    for squad in TEMAS_PESQUISA:  # v3.0: temas de pesquisa (os 12 squads antigos)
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


TESTE_RE = re.compile(r"^\s*(teste|testar|test)\b", re.IGNORECASE)
MIN_RESPOSTA = 200


def _linhas_aprendidas(text: str, max_items: int = 4) -> list[str]:
    """Linhas úteis da resposta, sem as que só repetem fontes do contexto (eco do RAG)."""
    out = []
    for linha in _extract_key_lines(text, max_items=max_items * 3):
        if "[Fonte #" in linha or linha.lower().startswith(("fonte:", "fontes:", "referência")):
            continue
        out.append(linha)
        if len(out) >= max_items:
            break
    return out


def learn_from_mission(
    session: Session,
    mission_id: int,
    squad_id: str,
    objective: str,
    result_text: str,
    origin: str = "mission_execution",
) -> Optional[LearnedInsight]:
    """Guarda o que uma missão real ensinou, sem poluir a base.

    v2.5:
    - não aprende de missões de teste nem de respostas curtas (ex.: "Brasília.", "ok");
    - o aprendizado entra como NÃO validado e só para o próprio squad; vira coletivo
      quando uma revisão cruzada aprova (promote_mission_learning) ou quando vem de um
      handoff concluído pelo Claude/Antigravity;
    - uma missão gera um único item: novas respostas atualizam o mesmo item;
    - linhas que só citam fontes do contexto não contam como técnica aprendida.
    """
    if not result_text or len(result_text.strip()) < MIN_RESPOSTA:
        return None
    if TESTE_RE.match(objective or ""):
        return None
    if ultimo_feedback(session, mission_id) == "ruim":
        return None
    key_lines = _linhas_aprendidas(result_text, max_items=4)
    if not key_lines:
        return None
    squad = get_squad(squad_id)
    squad_name = squad.name if squad else squad_id
    technique = " | ".join(key_lines)[:1200]
    title = f"Aprendizado Missão #{mission_id}: {objective[:70]}"
    confiavel = origin == "handoff_completion"
    conteudo = f"Objetivo: {objective}\nSquad: {squad_name}\nTécnicas e padrões aprendidos:\n" + "\n".join(f"- {l}" for l in key_lines)

    prefixo = f"Aprendizado Missão #{mission_id}:"
    ins = session.exec(select(LearnedInsight).where(LearnedInsight.title.startswith(prefixo))).first()
    if ins:
        ins.technique = technique
        ins.origin = origin
    else:
        ins = LearnedInsight(domain=squad_id, title=title, technique=technique, origin=origin, source_count=1)
    session.add(ins)
    session.commit()
    session.refresh(ins)

    item = session.exec(
        select(KnowledgeItem).where(KnowledgeItem.source_type == "mission_learning", KnowledgeItem.title.startswith(prefixo))
    ).first()
    if item:
        from .memory import _sync_fts

        item.content = conteudo
        item.tags = f"auto_learning,{squad_id},{origin}"
        if confiavel:
            item.validated, item.scope, item.confidence = True, "collective", 0.85
        else:
            # o 👍 valeu para o texto de antes; o que a conversa trouxe depois volta a esperar validação
            item.validated, item.scope, item.confidence = False, "squad", 0.6
        session.add(item)
        session.commit()
        session.refresh(item)
        _sync_fts(session, item)
        session.commit()
    else:
        add_knowledge_item(
            session,
            KnowledgeItem(
                title=title,
                content=conteudo,
                source_type="mission_learning",
                domain=squad_id,
                scope="collective" if confiavel else "squad",
                confidence=0.85 if confiavel else 0.6,
                validated=confiavel,
                tags=f"auto_learning,{squad_id},{origin}",
            ),
        )
    return ins


def promote_mission_learning(session: Session, mission_id: int) -> int:
    """Revisão cruzada aprovou: o aprendizado da missão passa a valer para todos os squads."""
    itens = session.exec(
        select(KnowledgeItem).where(
            KnowledgeItem.source_type == "mission_learning",
            KnowledgeItem.title.startswith(f"Aprendizado Missão #{mission_id}:"),
        )
    ).all()
    for it in itens:
        it.validated, it.scope, it.confidence = True, "collective", 0.85
        session.add(it)
    session.commit()
    return len(itens)


FEEDBACK_EVENTOS = {"feedback_bom": "bom", "feedback_ruim": "ruim"}


def ultimo_feedback(session: Session, mission_id: int) -> Optional[str]:
    """Último voto do Hagy na missão (👍 = "bom", 👎 = "ruim"), guardado na trilha de auditoria."""
    from .db import AuditEvent

    ev = session.exec(
        select(AuditEvent)
        .where(AuditEvent.mission_id == mission_id, AuditEvent.event_type.in_(list(FEEDBACK_EVENTOS)))
        .order_by(AuditEvent.id.desc())
    ).first()
    return FEEDBACK_EVENTOS.get(ev.event_type) if ev else None


def descartar_aprendizado_missao(session: Session, mission_id: int) -> int:
    """👎: tira da memória o que a missão ensinou (item, busca por palavras e insight).

    O vetor do item some sozinho: o indexador apaga vetores de itens que não existem mais.
    """
    from sqlalchemy import text

    prefixo = f"Aprendizado Missão #{mission_id}:"
    itens = session.exec(
        select(KnowledgeItem).where(KnowledgeItem.source_type == "mission_learning", KnowledgeItem.title.startswith(prefixo))
    ).all()
    for it in itens:
        session.connection().execute(text("DELETE FROM knowledge_fts WHERE item_id = :id"), {"id": it.id})
        session.delete(it)
    for ins in session.exec(select(LearnedInsight).where(LearnedInsight.title.startswith(prefixo))).all():
        session.delete(ins)
    session.commit()
    return len(itens)
