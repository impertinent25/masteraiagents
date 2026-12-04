from fastapi.testclient import TestClient
from app.main import app
from app.config import settings


def test_dashboard_served():
    orig_url = settings.ollama_base_url
    orig_sim = settings.simulate_if_model_offline
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    try:
        with TestClient(app) as c:
            r = c.get("/")
            assert r.status_code == 200
            assert "Neural Symbiosis Command Center" in r.text
            assert "symbiosis-canvas" in r.text

            m = c.post("/missions", json={"objective": "Testar evento SSE na simbiose", "risk": "low"}).json()
            c.post(f"/missions/{m['id']}/run")
            ev = c.get("/events/recent").json()
            assert len(ev["events"]) >= 2
            types = [e["type"] for e in ev["events"]]
            assert "mind_routing" in types
            assert "mind_completed" in types
    finally:
        settings.ollama_base_url = orig_url
        settings.simulate_if_model_offline = orig_sim
