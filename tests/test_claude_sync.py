import os
import tempfile
import time
from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select
import app.db as db_module
from app.main import app
from app.config import settings
from app.learning_engine import LearnedInsight
from app.memory import search_knowledge


def _note(path: Path, front: str, body: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{front}\n---\n{body}\n", encoding="utf-8")


def test_master_ai_learns_from_claude_notes():
    orig_engine = db_module.engine
    orig_vault = settings.obsidian_vault
    orig_sync = settings.claude_sync_enabled
    settings.claude_sync_enabled = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        vault = Path(td) / "vault"
        claude = vault / "C04 Claude Obsidian"
        _note(claude / "07 Decisoes e Historico" / "2026-12-05_Decisao_Zodiac.md",
              "title: Zodiac usa Phaser 3 com pixel art 32-bit\nprojeto: astrofun",
              "# Zodiac usa Phaser 3\n\nDecidimos manter o motor Phaser 3 e sprites proprios de 32 bits para o Zodiac Arena.")
        _note(claude / "03 Logs e Memoria" / "2026-12-04_master-ai-mvp_Missão_9_Teste.md",
              "title: Missao 9\nstack: [Python,FastAPI,MASTER_AI]",
              "# Missao 9\n\nEste log veio do proprio MASTER AI e nao deve voltar para ele como aprendizado.")
        _note(vault / "B03 Resources" / "nota_do_hagy.md",
              "title: Nota pessoal",
              "# Nota pessoal\n\nTexto autoral do Hagy, sem origem claude. Desde a v2.6 entra como nota do Hagy.")
        _note(vault / "B03 Resources" / "aprendizado_claude.md",
              "title: Ollama com Ableton aberto\norigem: claude",
              "# Ollama com Ableton aberto\n\nCom o Ableton aberto sobra pouca RAM; usar qwen2.5:7b e fechar o Ableton antes de missoes longas.")

        settings.obsidian_vault = str(vault)
        db_module.engine = create_engine(f"sqlite:///{Path(td) / 't.db'}", connect_args={"check_same_thread": False})
        try:
            with TestClient(app) as c:
                r = c.post("/learning/sync-claude").json()
                # 2 do Claude + 1 do Hagy (v2.6); o log da Missão 9 é eco e fica de fora
                assert r["ok"] and r["new"] == 3, r
                assert r["total_claude_notes"] == 2 and r["total_hagy_notes"] == 1, r
                assert r["updated"] == 0

                # incremental: nada muda, nada novo
                assert c.post("/learning/sync-claude").json()["new"] == 0

                # nota alterada atualiza o mesmo item
                p = claude / "07 Decisoes e Historico" / "2026-12-05_Decisao_Zodiac.md"
                time.sleep(0.05)
                _note(p, "title: Zodiac usa Phaser 3 com pixel art 32-bit\nprojeto: astrofun",
                      "# Zodiac usa Phaser 3\n\nAtualizado: o Zodiac Arena agora usa Vite junto com Phaser 3 e sprites proprios.")
                os.utime(p, (time.time() + 5, time.time() + 5))
                r3 = c.post("/learning/sync-claude").json()
                assert r3["new"] == 0 and r3["updated"] == 1, r3

                st = c.get("/learning/claude-status").json()
                assert st["total_claude_notes"] == 2

                # via MCP tambem
                mcp = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": "master_ai_learn_from_claude", "arguments": {}}}).json()
                assert "isError" not in mcp["result"]

            with Session(db_module.engine) as s:
                hits = search_knowledge(s, "Zodiac Vite Phaser", limit=5)
                assert any("[Claude]" in h["title"] and "Vite" in h["snippet"] for h in hits)
                assert not any("Missao 9" in h["title"] for h in search_knowledge(s, "Missao 9 log", limit=10))
                pessoal = [h for h in search_knowledge(s, "Nota pessoal autoral", limit=10) if "Nota pessoal" in h["title"]]
                assert pessoal and pessoal[0]["title"].startswith("[Obsidian]")
                assert pessoal[0]["source_type"] == "obsidian_hagy"
                origins = [i.origin for i in s.exec(select(LearnedInsight)).all()]
                assert origins.count("claude_work") == 2
        finally:
            db_module.engine.dispose()  # Windows: solta o arquivo .db antes de apagar a pasta
            db_module.engine = orig_engine
            settings.obsidian_vault = orig_vault
            settings.claude_sync_enabled = orig_sync
