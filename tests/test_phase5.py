from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import app.db as db_module
from app.main import app
from app.config import settings


def test_autonomy_worker_resources_and_reports():
    tmp_db = Path("test_phase5_tmp.db")
    if tmp_db.exists():
        tmp_db.unlink()

    orig_engine = db_module.engine
    orig_url = settings.ollama_base_url
    orig_sim = settings.simulate_if_model_offline
    orig_ram = settings.min_free_ram_mb

    db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    try:
        with TestClient(app) as c:
            res = c.get("/system/resources").json()
            assert res["resources"]["ram_total_mb"] > 0
            assert "safe_for_llm" in res

            # Create a queued mission
            m = c.post("/missions", json={"objective": "Testar execucao autonoma em fila", "risk": "low"}).json()
            assert m["status"] == "queued"

            # Force resource policy block
            settings.min_free_ram_mb = 999999
            paused = c.post("/worker/tick").json()
            assert paused["processed"] is False
            assert "RAM" in paused["reason"]

            # Allow resource policy and run tick
            settings.min_free_ram_mb = 256
            ran = c.post("/worker/tick").json()
            assert ran["processed"] is True
            assert ran["mission_id"] == m["id"]
            assert ran["status"] == "completed_simulated"

            # Start & stop background worker
            st_start = c.post("/worker/start", json={"interval_seconds": 60}).json()
            assert st_start["running"] is True
            st_get = c.get("/worker/status").json()
            assert st_get["running"] is True
            st_stop = c.post("/worker/stop").json()
            assert st_stop["running"] is False

            # Consolidated report
            rep = c.get("/reports/summary").json()
            assert rep["missions_total"] == 1
            assert rep["audit_events_total"] >= 3
            assert rep["research"]["target_total"] == 120
    finally:
        db_module.engine.dispose()
        db_module.engine = orig_engine
        settings.ollama_base_url = orig_url
        settings.simulate_if_model_offline = orig_sim
        settings.min_free_ram_mb = orig_ram
        if tmp_db.exists():
            tmp_db.unlink()
