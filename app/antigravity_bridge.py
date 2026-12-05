"""Ponte somente-leitura entre o MASTER AI e o ecossistema local do Antigravity."""

from __future__ import annotations

import json
import sqlite3
import os
from pathlib import Path
from typing import Any
from urllib.parse import unquote

GEMINI_DIR = Path.home() / ".gemini"
AGENTS_DIR = Path.home() / ".agents"
PROJECTS_DIR = GEMINI_DIR / "config" / "projects"
MCP_CONFIG = GEMINI_DIR / "config" / "mcp_config.json"
CONV_DB = GEMINI_DIR / "antigravity" / "conversation_summaries.db"

INTERNAL_PREFIXES = (
    "android-cli-plugin/",
    "scientific-literature/",
    "structural-biology/",
    "swarm/",
)


def _decode_ws_uri(raw: str) -> str:
    try:
        items = json.loads(raw) if raw.startswith("[") else [raw]
        if not items:
            return ""
        uri = unquote(str(items[0]))
        if uri.startswith("file:///"):
            uri = uri[8:].replace("/", "\\")
        return uri
    except Exception:
        return ""


def list_antigravity_projects() -> list[dict[str, Any]]:
    projects: list[dict[str, Any]] = []
    if not PROJECTS_DIR.exists():
        return projects
    for p in sorted(PROJECTS_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            name = str(data.get("name") or "").strip()
            if not name or name.startswith(INTERNAL_PREFIXES):
                continue
            projects.append({"id": data.get("id", p.stem), "name": name, "workspace": "", "recent_titles": []})
        except Exception:
            continue

    if CONV_DB.exists():
        try:
            conn = sqlite3.connect(f"file:{CONV_DB}?mode=ro", uri=True)
            rows = conn.execute(
                """
                SELECT workspace_uris, title, last_modified_time
                FROM conversation_summaries
                WHERE workspace_uris != '' AND title != ''
                ORDER BY last_modified_time DESC
                LIMIT 60
                """
            ).fetchall()
            conn.close()
            for ws_raw, title, _ in rows:
                ws_path = _decode_ws_uri(ws_raw)
                ws_low = ws_path.lower()
                for proj in projects:
                    pname = proj["name"].lower()
                    if pname in ws_low or pname.replace("-", " ") in ws_low:
                        if not proj["workspace"]:
                            proj["workspace"] = ws_path
                        if title not in proj["recent_titles"] and len(proj["recent_titles"]) < 5:
                            proj["recent_titles"].append(title)
        except Exception:
            pass
    return projects


def list_antigravity_skills() -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    seen: set[str] = set()
    for base in (AGENTS_DIR / "skills", GEMINI_DIR / "skills"):
        if not base.exists():
            continue
        for skill_dir in sorted(base.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists() or skill_dir.name in seen:
                continue
            seen.add(skill_dir.name)
            desc = ""
            try:
                lines = skill_md.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines[:20]:
                    if line.lower().startswith("description:"):
                        desc = line.split(":", 1)[1].strip().strip(">-'\" ")
                        break
            except Exception:
                pass
            skills.append({"name": skill_dir.name, "description": desc[:160]})
    return skills


def list_antigravity_mcps() -> list[dict[str, str]]:
    if not MCP_CONFIG.exists():
        return []
    try:
        cfg = json.loads(MCP_CONFIG.read_text(encoding="utf-8-sig"))
        servers = cfg.get("mcpServers") or {}
        out: list[dict[str, str]] = []
        for name, spec in servers.items():
            transport = "http" if "serverUrl" in spec else "stdio"
            out.append({"name": name, "transport": transport})
        return out
    except Exception:
        return []


def get_antigravity_status() -> dict[str, Any]:
    return {
        "installed": GEMINI_DIR.exists(),
        "projects": list_antigravity_projects(),
        "skills": list_antigravity_skills(),
        "mcps": list_antigravity_mcps(),
    }


def build_antigravity_context(objective: str) -> str:
    obj_low = (objective or "").lower()
    if not obj_low:
        return ""
    matched_lines: list[str] = []
    for proj in list_antigravity_projects():
        if proj["name"].lower() in obj_low:
            ws = proj["workspace"] or "workspace local"
            titles = ", ".join(proj["recent_titles"][:3])
            matched_lines.append(f"- Projeto Antigravity `{proj['name']}` ({ws})" + (f" | Histórico: {titles}" if titles else ""))
    if "antigravity" in obj_low or "xquads" in obj_low or "skill" in obj_low:
        skills = [s["name"] for s in list_antigravity_skills()[:15]]
        if skills:
            matched_lines.append(f"- Skills Antigravity instaladas: {', '.join(skills)}")
    if not matched_lines:
        return ""
    return "[Contexto Antigravity]\n" + "\n".join(matched_lines)


ANTIGRAVITY_EXE = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Programs" / "antigravity" / "Antigravity.exe"
DELIVERABLES_DIR = Path(__file__).resolve().parent.parent / "deliverables"


def _match_workspace(text: str) -> str:
    low = (text or "").lower()
    for proj in list_antigravity_projects():
        if proj["name"].lower() in low and proj.get("workspace"):
            return proj["workspace"]
    return str(Path(__file__).resolve().parent.parent)


def dispatch_mission_handoff(
    mission_id: int,
    objective: str,
    squad_name: str,
    squad_leader: str,
    plan_result: str,
    target: str,
    launch: bool = False,
) -> dict[str, Any]:
    import shutil
    import subprocess

    target = (target or "claude").lower()
    if target not in {"antigravity", "claude"}:
        raise ValueError(f"Executor inválido: {target}")

    workspace = _match_workspace(objective)
    handoffs_dir = DELIVERABLES_DIR / "handoffs"
    handoffs_dir.mkdir(parents=True, exist_ok=True)
    handoff_file = handoffs_dir / f"handoff_mission_{mission_id}_{target}.md"

    prompt_text = (
        f"# Handoff MASTER AI → {target.upper()} (Missão #{mission_id})\n\n"
        f"**Squad:** {squad_name} ({squad_leader})\n"
        f"**Workspace Alvo:** `{workspace}`\n\n"
        f"## Objetivo Original\n{objective}\n\n"
        f"## Plano e Análise Inicial do MASTER AI\n{plan_result}\n\n"
        f"## Instrução de Execução\n"
        f"Execute este plano no workspace acima seguindo o fluxo do Segundo Cérebro (Obsidian) "
        f"e registrando aprendizados/decisões ao concluir.\n"
    )
    handoff_file.write_text(prompt_text, encoding="utf-8")

    launched = False
    detail = (
        f"Enviado para a caixa de entrada do Claude ({handoff_file.name})."
        if target == "claude"
        else f"Handoff salvo em {handoff_file.name}"
    )

    if launch:
        try:
            subprocess.run(["clip.exe"], input=prompt_text.encode("utf-16-le"), check=False)
        except Exception:
            pass
        if target == "antigravity" and ANTIGRAVITY_EXE.exists():
            subprocess.Popen([str(ANTIGRAVITY_EXE), workspace, str(handoff_file)])
            launched = True
            detail = f"Antigravity aberto em {workspace} com {handoff_file.name}. O prompt foi copiado: cole (Ctrl+V) no chat do Antigravity para executar."
        elif target == "claude":
            claude_bin = shutil.which("claude")
            if claude_bin:
                subprocess.Popen(["cmd", "/c", "start", "cmd", "/k", claude_bin, prompt_text[:1500]], cwd=workspace)
                launched = True
                detail = f"Claude CLI iniciado em {workspace}"
            else:
                detail = (
                    f"Enviado para a caixa de entrada do Claude ({handoff_file.name}). "
                    "No app do Claude, peça: \"pegue os handoffs do MASTER AI\"."
                )

    return {
        "target": target,
        "workspace": workspace,
        "handoff_file": f"deliverables/handoffs/{handoff_file.name}",
        "launched": launched,
        "detail": detail,
        "prompt": prompt_text,
    }
