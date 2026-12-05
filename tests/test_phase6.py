import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import app.db as db_module
from app.main import app
from app.config import settings


def test_dashboard_served():
    orig_url = settings.ollama_base_url
    orig_sim = settings.simulate_if_model_offline
    orig_engine = db_module.engine
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    with tempfile.TemporaryDirectory() as td:
        tmp_db = Path(td) / "test6.db"
        db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
        try:
            with TestClient(app) as c:
                r = c.get("/")
                assert r.status_code == 200
                assert "MASTER AI — Núcleo" in r.text
                assert 'id="cubo"' in r.text and "/events/stream" in r.text

                m = c.post("/missions", json={"objective": "Testar evento SSE na simbiose", "risk": "low"}).json()
                c.post(f"/missions/{m['id']}/run")
                ev = c.get("/events/recent").json()
                assert len(ev["events"]) >= 2
                types = [e["type"] for e in ev["events"]]
                assert "mind_routing" in types
                assert "mind_completed" in types
        finally:
            db_module.engine.dispose()
            db_module.engine = orig_engine
            settings.ollama_base_url = orig_url
            settings.simulate_if_model_offline = orig_sim
