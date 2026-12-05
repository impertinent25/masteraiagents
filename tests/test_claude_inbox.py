import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import app.db as db_module
import app.antigravity_bridge as bridge
from app.main import app
from app.config import settings


def test_claude_inbox_lists_and_clears_handoffs():
    orig_engine, orig_dir = db_module.engine, bridge.DELIVERABLES_DIR
    orig_url, orig_sim, orig_sync = settings.ollama_base_url, settings.simulate_if_model_offline, settings.claude_sync_enabled
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    settings.claude_sync_enabled = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        db_module.engine = create_engine(f"sqlite:///{Path(td) / 'i.db'}", connect_args={"check_same_thread": False})
        bridge.DELIVERABLES_DIR = Path(td) / "deliverables"
        try:
            with TestClient(app) as c:
                m = c.post("/missions", json={"objective": "Planejar app de busca de passagens", "target_executor": "master_ai"}).json()
                c.post(f"/missions/{m['id']}/run")
                c.post(f"/missions/{m['id']}/chat", json={"message": "quero sem depender de API"})
                h = c.post(f"/missions/{m['id']}/dispatch", json={"target": "claude", "launch": False}).json()
                assert "quero sem depender de API" in h["prompt"]
                assert "caixa de entrada do Claude" in h["detail"]

                inbox = c.get("/handoffs/pending").json()
                assert inbox["count"] == 1 and inbox["pending"][0]["mission_id"] == m["id"]
                mcp = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": "master_ai_list_pending_handoffs", "arguments": {}}}).json()
                assert '"count": 1' in mcp["result"]["content"][0]["text"]

                done = c.post(f"/missions/{m['id']}/complete-handoff", json={"summary": "Executado no Claude.", "executor": "claude"})
                assert done.status_code == 200
                assert c.get("/handoffs/pending").json()["count"] == 0
        finally:
            db_module.engine.dispose()  # Windows: solta o arquivo .db antes de apagar a pasta
            db_module.engine, bridge.DELIVERABLES_DIR = orig_engine, orig_dir
            settings.ollama_base_url, settings.simulate_if_model_offline, settings.claude_sync_enabled = orig_url, orig_sim, orig_sync
