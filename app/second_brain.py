"""Integração opcional com o Segundo Cérebro (Obsidian) em ~/.segundo-cerebro/brain.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Optional

BRAIN_SCRIPT = Path.home() / ".segundo-cerebro" / "brain.py"


def _load_brain_module():
    if not BRAIN_SCRIPT.exists():
        return None
    spec = importlib.util.spec_from_file_location("segundo_cerebro_brain", BRAIN_SCRIPT)
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def search_second_brain(query: str, limit: int = 3) -> str:
    """Retorna contexto resumido de notas relacionadas no Obsidian, ou string vazia."""
    try:
        mod = _load_brain_module()
        if mod is None:
            return ""
        hits = mod.search_notes(query, limit=limit)
        if not hits:
            return ""
        lines = ["[Segundo Cérebro (Obsidian)]"]
        for h in hits:
            lines.append(f"- {h['title']} ({h['rel_path']} | Projeto: {h['project']}): {h['snip']}")
        return "\n".join(lines)
    except Exception:
        return ""


def log_mission_to_second_brain(
    title: str,
    squad_id: str,
    summary: str,
    details: str,
    deliverable_path: Optional[str] = None,
) -> Optional[str]:
    """Registra uma missão concluída do MASTER AI no Segundo Cérebro."""
    try:
        mod = _load_brain_module()
        if mod is None:
            return None
        full_details = details.strip()
        if deliverable_path:
            full_details += f"\n\nEntregável local: `{deliverable_path}`"
        kwargs = dict(
            title=title[:80],
            project="master-ai-mvp",
            category="Aprendizados",
            tags=f"Aprendizados,{squad_id}",
            stack="Python,FastAPI,MASTER_AI",
            summary=summary[:400],
            details=full_details[:2000],
        )
        try:
            created = mod.log_note(**kwargs, origem="master_ai")
        except TypeError:  # brain.py antigo, sem o campo origem
            created = mod.log_note(**kwargs)
        return str(created)
    except Exception:
        return None
