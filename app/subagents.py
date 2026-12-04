"""Catálogo e roteamento dos 183 subagentes Xquads integrados aos 12 squads do MASTER AI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SUBAGENTS_DIR = Path(__file__).resolve().parent.parent / "subagents"
CATALOG_PATH = SUBAGENTS_DIR / "catalog.json"


def load_subagent_catalog() -> list[dict[str, Any]]:
    if not CATALOG_PATH.exists():
        return []
    try:
        return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def list_subagents_for_squad(squad_id: str | None = None) -> list[dict[str, Any]]:
    cat = load_subagent_catalog()
    if squad_id:
        return [c for c in cat if c.get("parent_squad_id") == squad_id]
    return cat


def select_subagent_context(squad_id: str, objective: str) -> str:
    """Seleciona subagentes Xquads relevantes para o squad e objetivo da missão."""
    groups = list_subagents_for_squad(squad_id)
    if not groups:
        return ""
    lines = ["[Subagentes Xquads Disponíveis para este Squad]"]
    obj_low = (objective or "").lower()
    for g in groups:
        agents = g.get("agents") or []
        matched = [a for a in agents if a.replace("-", " ") in obj_low or a in obj_low]
        shown = matched[:5] if matched else agents[:6]
        lines.append(f"- Xquad `{g['id']}` ({g['agents_count']} subagentes): {', '.join(shown)}")
        skill_md = SUBAGENTS_DIR / g["id"] / "SKILL.md"
        if skill_md.exists():
            for line in skill_md.read_text(encoding="utf-8", errors="replace").splitlines()[:15]:
                if line.lower().startswith("description:"):
                    desc = line.split(":", 1)[1].strip().strip(">-'\" ")
                    if desc:
                        lines.append(f"  Especialidade: {desc[:180]}")
                    break
    return "\n".join(lines)
