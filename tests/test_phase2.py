from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine
import app.db as db_module
from app.squads import SQUADS
from app.main import app
from app.config import settings
from app.db import Mission, recover_interrupted_missions


def test_squads_have_phase2_structure():
    # v3.0: 4 modos (eram 12 squads); cada um com instrução própria e um revisor
    assert len(SQUADS) == 4
    for s in SQUADS:
        assert s.leader and s.system_prompt
        assert s.review_squad_id in {x.id for x in SQUADS} and s.review_squad_id != s.id


def test_queue_priority_dependency_and_approval():
    tmp_db = Path("test_phase2_tmp.db")
    if tmp_db.exists():
        tmp_db.unlink()

    orig_engine = db_module.engine
    orig_url = settings.ollama_base_url
    orig_sim = settings.simulate_if_model_offline

    db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    try:
        with TestClient(app) as c:
            p = c.post("/missions", json={"objective": "Definir requisitos de arquitetura RAG", "priority": "normal"}).json()
            ch = c.post("/missions", json={
                "objective": "Implementar pipeline RAG com base nos requisitos",
                "priority": "urgent",
                "depends_on_id": p["id"],
                "require_review": True,
            }).json()

            q1 = c.post("/queue/next").json()
            assert q1["processed"] is True
            assert q1["mission"]["id"] == p["id"]
            assert q1["mission"]["status"] == "completed_simulated"

            # v2.5: resposta simulada não conta como concluída, então o filho continua bloqueado
            q2 = c.post("/queue/next").json()
            assert q2["processed"] is False
            filho = c.get(f"/missions/{ch['id']}").json()["mission"]
            assert filho["status"] == "queued" and filho["review_status"] == "pending"

            # revisão de entrega simulada é pulada (não há o que revisar)
            rev = c.post(f"/missions/{p['id']}/review").json()
            assert rev["review"]["review_status"] == "skipped"

            hr = c.post("/missions", json={"objective": "Executar deploy em producao no cluster", "risk": "high"}).json()
            r_blocked = c.post(f"/missions/{hr['id']}/run").json()
            assert r_blocked["mission"]["status"] == "awaiting_approval"

            approved = c.post(f"/missions/{hr['id']}/approve", json={"note": "Aprovado para teste"}).json()
            assert approved["approved"] is True
            assert approved["status"] == "queued"

            r_ok = c.post(f"/missions/{hr['id']}/run").json()
            assert r_ok["mission"]["status"] == "completed_simulated"

            with Session(db_module.engine) as s:
                m = s.get(Mission, hr["id"])
                m.status = "running"
                s.add(m)
                s.commit()
            recovered = recover_interrupted_missions()
            assert recovered == 1
            with Session(db_module.engine) as s:
                m = s.get(Mission, hr["id"])
                assert m.status == "queued"
    finally:
        db_module.engine.dispose()
        db_module.engine = orig_engine
        settings.ollama_base_url = orig_url
        settings.simulate_if_model_offline = orig_sim
        if tmp_db.exists():
            tmp_db.unlink()
