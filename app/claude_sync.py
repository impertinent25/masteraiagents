"""Ponte Obsidian -> MASTER AI: aprende com o Claude e com as notas do Hagy.

O Claude registra decisões, specs, logs e aprendizados no Segundo Cérebro (Obsidian), e o
Hagy escreve as notas dele nas pastas pessoais (A00 Inbox, A04 Daily Notes, B01 Projects...).
Este módulo lê o cofre inteiro e ingere as notas no RAG FTS5 do MASTER AI (KnowledgeItem)
e como LearnedInsight, para que o chat e as missões dos squads encontrem esse contexto.

Regras:
- Nota do Claude: tudo em "C04 Claude Obsidian/" e qualquer nota com "origem: claude".
  Vira fonte "claude_session".
- Nota do Hagy: qualquer outra nota .md do cofre. Vira fonte "obsidian_hagy" (v2.6).
- Ignora notas do próprio MASTER AI (stack com MASTER_AI, origem master_ai ou logs
  "Missão_"), índices, templates e a base gerada em 06_APRENDIZADOS, para não aprender
  com o próprio eco.
- Só lê o Obsidian: nunca escreve nele (sem laço de retroalimentação).
- Incremental: guarda caminho + mtime; nota alterada atualiza o mesmo item e nota apagada
  sai da memória.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlmodel import SQLModel, Field, Session, select

from .memory import KnowledgeItem, add_knowledge_item, _sync_fts
from .squads import route_objective

CLAUDE_FOLDER = "C04 Claude Obsidian"
SKIP_PREFIXES = (".obsidian/", ".trash/", "_TEMPLATES/", "00_INDICE/", "06_APRENDIZADOS/")
SKIP_SUFFIXES = (".excalidraw.md",)
# Arquivos de instrução para IA (o cofre tem um CLAUDE.md que fala direto com a IA:
# "Você está operando dentro do cofre..."). Não são conhecimento e, no contexto do
# modelo, viram ordens fora de lugar.
SKIP_NAMES = {"claude.md", "agents.md", "gemini.md"}
# Espaço do Hagy no cofre (A00 Inbox ... A05 Backlog). O resto sem marca do Claude é
# só "Obsidian": muita coisa ali foi escrita pelo Antigravity, não pelo Hagy.
PASTAS_DO_HAGY = ("A0",)
MAX_CONTENT_CHARS = 20000
SOURCE_TYPE = "claude_session"
SOURCE_TYPE_HAGY = "obsidian_hagy"


class ClaudeSyncedNote(SQLModel, table=True):
    rel_path: str = Field(primary_key=True)
    mtime: float
    knowledge_item_id: Optional[int] = None
    insight_id: Optional[int] = None
    synced_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def vault_dir() -> Path:
    from .config import settings

    configured = settings.obsidian_vault or os.environ.get("SEGUNDO_CEREBRO_VAULT")
    return Path(configured) if configured else Path.home() / "Documents" / "SegundoCerebro"


class ClaudeSyncLoop:
    """Sincroniza em segundo plano enquanto o MASTER AI estiver ligado (não usa LLM)."""

    def __init__(self):
        self.running = False
        self._task = None
        self.last_result: Optional[dict] = None
        self.last_run_at: Optional[str] = None

    def run_once(self) -> dict:
        import app.db as db_module

        try:
            with Session(db_module.engine) as session:
                res = sync_claude_notes(session)
                if res.get("new") or res.get("updated") or res.get("removed"):
                    from .db import record_event

                    record_event(
                        session,
                        "claude_learning_synced",
                        f"new={res['new']}; updated={res['updated']}; removed={res.get('removed', 0)}",
                    )
                    # o índice do Segundo Cérebro (usado na busca ao vivo) só se atualizava
                    # quando alguém registrava nota; nota escrita à mão ficava de fora
                    from .second_brain import reindex_second_brain

                    res["reindexed"] = reindex_second_brain(vault_dir())
        except Exception as exc:  # nunca derruba o servidor
            res = {"ok": False, "error": str(exc)}
        self.last_result = res
        self.last_run_at = datetime.now(timezone.utc).isoformat()
        return res

    async def _loop(self, interval_seconds: int):
        import asyncio

        while self.running:
            await asyncio.to_thread(self.run_once)
            await asyncio.sleep(interval_seconds)

    def start(self, interval_minutes: int) -> None:
        import asyncio

        if self.running:
            return
        self.running = True
        self._task = asyncio.create_task(self._loop(max(60, int(interval_minutes) * 60)))

    async def stop(self) -> None:
        import asyncio

        self.running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    def status(self) -> dict:
        return {"running": self.running, "last_run_at": self.last_run_at, "last_result": self.last_result}


claude_sync_loop = ClaudeSyncLoop()


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    for i in range(1, min(len(lines), 60)):
        if lines[i].strip() == "---":
            meta: dict[str, str] = {}
            for line in lines[1:i]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip().strip("'\"")
            return meta, "\n".join(lines[i + 1 :]).strip()
    return {}, text


def _classify(rel: str, meta: dict[str, str]) -> str:
    """'eco' (do próprio MASTER AI, ignorar), 'claude' ou 'hagy'."""
    origem = meta.get("origem", "").lower()
    if origem == "master_ai":
        return "eco"
    if "MASTER_AI" in meta.get("stack", "").upper().replace(" ", "_"):
        return "eco"
    if "missão_" in Path(rel).name.lower():
        return "eco"
    if rel.startswith(CLAUDE_FOLDER + "/") or origem == "claude":
        return "claude"
    return "hagy"


def _is_claude_note(rel: str, meta: dict[str, str]) -> bool:
    return _classify(rel, meta) == "claude"


def _excluded(rel: str) -> bool:
    return (
        rel.startswith(SKIP_PREFIXES)
        or rel.lower().endswith(SKIP_SUFFIXES)
        or Path(rel).name.lower() in SKIP_NAMES
    )


def _candidate_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.md"):
        if _excluded(path.relative_to(root).as_posix()):
            continue
        files.append(path)
    return sorted(set(files))


def _title(path: Path, meta: dict[str, str], body: str) -> str:
    if meta.get("title"):
        return meta["title"]
    m = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
    return m.group(1).strip() if m else path.stem.replace("_", " ")


def _key_lines(body: str, max_items: int = 4) -> list[str]:
    out: list[str] = []
    for raw in body.splitlines():
        s = raw.strip(" -*•\t>")
        if len(s) >= 24 and not s.startswith("#") and not s.startswith("**Projeto:**") and not s.startswith("**Tags:**"):
            out.append(s[:220])
        if len(out) >= max_items:
            break
    return out


def _remove_note(session: Session, row: "ClaudeSyncedNote") -> None:
    """Nota apagada do Obsidian: tira da memória do MASTER AI (item, FTS e insight)."""
    from sqlalchemy import text

    from .learning_engine import LearnedInsight

    if row.knowledge_item_id:
        session.connection().execute(
            text("DELETE FROM knowledge_fts WHERE item_id = :id"), {"id": row.knowledge_item_id}
        )
        item = session.get(KnowledgeItem, row.knowledge_item_id)
        if item:
            session.delete(item)
    if row.insight_id:
        ins = session.get(LearnedInsight, row.insight_id)
        if ins:
            session.delete(ins)
    session.delete(row)
    session.commit()


def sync_claude_notes(session: Session, root: Optional[Path] = None, limit: int = 500) -> dict:
    """Ingere no RAG do MASTER AI as notas novas ou alteradas do Obsidian (Claude e Hagy)."""
    from .learning_engine import LearnedInsight

    root = root or vault_dir()
    if not root.is_dir():
        return {"ok": False, "reason": f"Cofre do Obsidian não encontrado: {root}", "new": 0, "updated": 0}

    new = updated = skipped = removed = 0
    learned: list[str] = []
    candidates = _candidate_files(root)
    seen: set[str] = set()
    for path in candidates:
        if new + updated >= limit:
            break
        rel = path.relative_to(root).as_posix()
        seen.add(rel)
        try:
            mtime = path.stat().st_mtime
            prev = session.get(ClaudeSyncedNote, rel)
            # nota já aprendida e sem mudança: pula. Nota que antes foi ignorada é relida,
            # porque a regra pode ter mudado (ex.: v2.6 passou a aprender as notas do Hagy).
            if prev and prev.knowledge_item_id and abs(prev.mtime - mtime) < 1e-6:
                continue
            text_ = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped += 1
            continue

        meta, body = _parse_frontmatter(text_)
        kind = _classify(rel, meta)
        if kind == "eco" or len(body.strip()) < 40:
            skipped += 1
            was_learned = bool(prev and prev.knowledge_item_id)
            if was_learned:
                # virou eco ou ficou vazia: sai da memória
                _remove_note(session, prev)
                removed += 1
            if was_learned or not prev or abs(prev.mtime - mtime) >= 1e-6:
                session.merge(ClaudeSyncedNote(rel_path=rel, mtime=mtime))
                session.commit()
            continue

        is_claude = kind == "claude"
        prefix = "[Claude]" if is_claude else "[Obsidian]"
        title = _title(path, meta, body)
        project = meta.get("projeto") or meta.get("project") or "Geral"
        squad = route_objective(f"{title} {project} {body[:600]}")
        origem_meta = meta.get("origem", "").strip()
        if is_claude:
            origem_txt = "Claude"
        elif origem_meta:
            origem_txt = f"Obsidian ({origem_meta})"
        elif rel.startswith(PASTAS_DO_HAGY):
            origem_txt = "notas do Hagy"
        else:
            origem_txt = "Obsidian"
        content = f"Origem: {origem_txt} (Obsidian: {rel})\nProjeto: {project}\n\n" + body[:MAX_CONTENT_CHARS]
        tags = ",".join(
            t
            for t in [
                "claude" if is_claude else "hagy",
                "obsidian",
                re.sub(r"[^\w-]+", "_", project).strip("_"),
                squad.id,
            ]
            if t
        )

        item = session.get(KnowledgeItem, prev.knowledge_item_id) if prev and prev.knowledge_item_id else None
        if item:
            item.title = f"{prefix} {title}"[:200]
            item.content = content
            item.tags = tags
            item.domain = squad.id
            item.source_type = SOURCE_TYPE if is_claude else SOURCE_TYPE_HAGY
            session.add(item)
            session.commit()
            session.refresh(item)
            _sync_fts(session, item)
            session.commit()
            updated += 1
            insight_id = prev.insight_id
        else:
            item = add_knowledge_item(
                session,
                KnowledgeItem(
                    title=f"{prefix} {title}"[:200],
                    content=content,
                    source_type=SOURCE_TYPE if is_claude else SOURCE_TYPE_HAGY,
                    source_url=f"obsidian://{rel}",
                    domain=squad.id,
                    scope="collective",
                    confidence=0.9 if is_claude else 0.85,
                    validated=True,
                    tags=tags,
                ),
            )
            ins = LearnedInsight(
                domain=squad.id,
                title=(f"Aprendido com o Claude: {title}" if is_claude else f"Aprendido do Obsidian: {title}")[:200],
                technique=(" | ".join(_key_lines(body)) or body[:400])[:1200],
                origin="claude_work" if is_claude else "obsidian_hagy",
                source_count=1,
            )
            session.add(ins)
            session.commit()
            session.refresh(ins)
            insight_id = ins.id
            new += 1
            learned.append(f"{prefix} {title}")

        session.merge(
            ClaudeSyncedNote(
                rel_path=rel,
                mtime=mtime,
                knowledge_item_id=item.id,
                insight_id=insight_id,
                synced_at=datetime.now(timezone.utc),
            )
        )
        session.commit()

    # notas apagadas (ou movidas) do cofre saem da memória. Só quando a varredura achou
    # notas: cofre vazio/offline (ex.: OneDrive sincronizando) não apaga nada.
    if candidates and new + updated < limit:
        for row in list(session.exec(select(ClaudeSyncedNote)).all()):
            if row.rel_path in seen:
                continue
            # apagada do cofre, ou passou a ser excluída por regra (ex.: CLAUDE.md)
            if _excluded(row.rel_path) or not (root / row.rel_path).exists():
                if row.knowledge_item_id:
                    removed += 1
                _remove_note(session, row)

    return {
        "ok": True,
        "vault": str(root),
        "new": new,
        "updated": updated,
        "removed": removed,
        "skipped": skipped,
        **_totais(session),
        "learned_titles": learned[:20],
    }


def _totais(session: Session) -> dict:
    rows = session.exec(
        select(ClaudeSyncedNote.rel_path, KnowledgeItem.source_type)
        .join(KnowledgeItem, KnowledgeItem.id == ClaudeSyncedNote.knowledge_item_id)
    ).all()
    claude = sum(1 for _, st in rows if st == SOURCE_TYPE)
    hagy = sum(1 for _, st in rows if st == SOURCE_TYPE_HAGY)
    return {"total_claude_notes": claude, "total_hagy_notes": hagy, "total_notes": claude + hagy}


def claude_sync_status(session: Session, limit: int = 10) -> dict:
    rows = list(
        session.exec(
            select(ClaudeSyncedNote)
            .where(ClaudeSyncedNote.knowledge_item_id != None)  # noqa: E711
            .order_by(ClaudeSyncedNote.synced_at.desc())
        ).all()
    )
    return {
        "vault": str(vault_dir()),
        **_totais(session),
        "recent": [{"note": r.rel_path, "synced_at": r.synced_at.isoformat()} for r in rows[:limit]],
    }
