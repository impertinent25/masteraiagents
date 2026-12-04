import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import app.db as db_module
from app.main import app


def test_providers_and_mcp():
    orig_engine = db_module.engine
    with tempfile.TemporaryDirectory() as td:
        tmp_db = Path(td) / "test_mcp.db"
        db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
        try:
            with TestClient(app) as c:
                p = c.get("/providers").json()
                assert p["default"] == "ollama"
                assert set(p["providers"].keys()) == {"ollama", "openai", "gemini", "anthropic"}

                init = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).json()
                assert init["result"]["serverInfo"]["name"] == "master-ai-mcp"

                tools = c.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}).json()
                names = [t["name"] for t in tools["result"]["tools"]]
                assert "master_ai_list_squads" in names
                assert "master_ai_search_knowledge" in names
                assert "master_ai_get_handoff" in names

                call = c.post("/mcp", json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "master_ai_list_squads", "arguments": {}},
                }).json()
                assert "isError" not in call["result"]
        finally:
            db_module.engine.dispose()
            db_module.engine = orig_engine
