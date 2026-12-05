"""Ponte Claude -> MASTER AI: aprende com o que é feito no Claude.

O Claude registra decisões, specs, logs e aprendizados no Segundo Cérebro (Obsidian).
Este módulo lê essas notas e as ingere no RAG FTS5 do MASTER AI (KnowledgeItem) e
como LearnedInsight (origin="claude_work"), para que as próximas missões dos squads
encontrem esse contexto.

Regras:
- Lê só notas do Claude: tudo em "C04 Claude Obsidian/" e qualquer nota com
  "origem: claude" no frontmatter.
- Ignora notas do próprio MASTER AI (stack com MASTER_AI, origem master_ai ou logs
  "Missão_"), para não aprender com o próprio eco.
- Só lê o Obsidian: nunca escreve nele (sem laço de retroalimentação).
- Incremental: guarda caminho + mtime; nota alterada atualiza o mesmo item.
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
EXTRA_FOLDERS = ("B01 Projects", "B03 Resources", "B05 Systems")
SKIP_PREFIXES = (".obsidian/", "_TEMPLATES/", "00_INDICE/")
MAX_CONTENT_CHARS = 6000
SOURCE_TYPE = "claude_session"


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
                if res.get("new") or res.get("updated"):
                    from .db import record_event

                    record_event(session, "claude_learning_synced", f"new={res['new']}; updated={res['updated']}")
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


def _is_claude_note(rel: str, meta: dict[str, str]) -> bool:
    origem = meta.get("origem", "").lower()
    if origem == "master_ai":
        return False
    if "MASTER_AI" in meta.get("stack", "").upper().replace(" ", "_"):
        return False
    if "missão_" in Path(rel).name.lower():
        return False
    if rel.startswith(CLAUDE_FOLDER + "/"):
        return True
    return origem == "claude"


def _candidate_files(root: Path) -> list[Path]:
    files: list[Path] = []
    claude_root = root / CLAUDE_FOLDER
    if claude_root.is_dir():
        files.extend(claude_root.rglob("*.md"))
    for folder in EXTRA_FOLDERS:
        d = root / folder
        if d.is_dir():
            files.extend(d.rglob("*.md"))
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


def sync_claude_notes(session: Session, root: Optional[Path] = None, limit: int = 500) -> dict:
    """Ingere no RAG do MASTER AI as notas novas ou alteradas do Claude no Obsidian."""
    from .learning_engine import LearnedInsight

    root = root or vault_dir()
    if not root.is_dir():
        return {"ok": False, "reason": f"Cofre do Obsidian não encontrado: {root}", "new": 0, "updated": 0}

    new = updated = skipped = 0
    learned: list[str] = []
    for path in _candidate_files(root):
        if new + updated >= limit:
            break
        rel = path.relative_to(root).as_posix()
        if rel.startswith(SKIP_PREFIXES):
            continue
        try:
            mtime = path.stat().st_mtime
            prev = session.get(ClaudeSyncedNote, rel)
            if prev and abs(prev.mtime - mtime) < 1e-6:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped += 1
            continue

        meta, body = _parse_frontmatter(text)
        if not _is_claude_note(rel, meta) or len(body.strip()) < 40:
            skipped += 1
            session.merge(ClaudeSyncedNote(rel_path=rel, mtime=mtime))
            session.commit()
            continue

        title = _title(path, meta, body)
        project = meta.get("projeto") or meta.get("project") or "Geral"
        squad = route_objective(f"{title} {project} {body[:600]}")
        content = (
            f"Origem: Claude (Obsidian: {rel})\nProjeto: {project}\n\n" + body[:MAX_CONTENT_CHARS]
        )
        tags = ",".join(
            t for t in ["claude", "obsidian", re.sub(r"[^\w-]+", "_", project).strip("_"), squad.id] if t
        )

        item = session.get(KnowledgeItem, prev.knowledge_item_id) if prev and prev.knowledge_item_id else None
        if item:
            item.title = f"[Claude] {title}"[:200]
            item.content = content
            item.tags = tags
            item.domain = squad.id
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
                    title=f"[Claude] {title}"[:200],
                    content=content,
                    source_type=SOURCE_TYPE,
                    source_url=f"obsidian://{rel}",
                    domain=squad.id,
                    scope="collective",
                    confidence=0.9,
                    validated=True,
                    tags=tags,
                ),
            )
            ins = LearnedInsight(
                domain=squad.id,
                title=f"Aprendido com o Claude: {title}"[:200],
                technique=(" | ".join(_key_lines(body)) or body[:400])[:1200],
                origin="claude_work",
                source_count=1,
            )
            session.add(ins)
            session.commit()
            session.refresh(ins)
            insight_id = ins.id
            new += 1
            learned.append(title)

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

    total = len(session.exec(select(ClaudeSyncedNote).where(ClaudeSyncedNote.knowledge_item_id != None)).all())  # noqa: E711
    return {
        "ok": True,
        "vault": str(root),
        "new": new,
        "updated": updated,
        "skipped": skipped,
        "total_claude_notes": total,
        "learned_titles": learned[:20],
    }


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
        "total_claude_notes": len(rows),
        "recent": [{"note": r.rel_path, "synced_at": r.synced_at.isoformat()} for r in rows[:limit]],
    }
