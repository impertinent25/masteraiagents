import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine
import app.db as db_module
from app.main import app
from app.config import settings
from app.memory import KnowledgeItem



def test_v13_v15_security_retry_validation_and_handoff():
    orig_url = settings.ollama_base_url
    orig_sim = settings.simulate_if_model_offline
    orig_engine = db_module.engine
    settings.ollama_base_url = "http://127.0.0.1:59999"
    settings.simulate_if_model_offline = True
    with tempfile.TemporaryDirectory() as td:
        tmp_db = Path(td) / "test_v15.db"
        db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
        try:
            with TestClient(app) as c:
                # 1. Host / Origin guard
                assert c.get("/health", headers={"host": "evil.example.com"}).status_code == 403
                assert c.post("/missions", json={"objective": "Teste bloqueio CSRF"}, headers={"origin": "https://evil.com"}).status_code == 403

                # 2. Create, run, retry, and complete-handoff
                m = c.post("/missions", json={"objective": "Teste completo retry e handoff", "risk": "low"}).json()
                r1 = c.post(f"/missions/{m['id']}/run").json()
                assert r1["execution"]["status"] == "completed_simulated"

                ret = c.post(f"/missions/{m['id']}/retry?run_now=true")
                assert ret.status_code == 200 and ret.json()["retried"] is True

                done = c.post(f"/missions/{m['id']}/complete-handoff", json={"summary": "Concluído via Antigravity.", "executor": "antigravity"})
                assert done.status_code == 200 and done.json()["status"] == "completed"

                # 3. Validate batch for verifiable academic sources
                with Session(db_module.engine) as s:
                    s.add(KnowledgeItem(
                        title="Paper Verificável arXiv",
                        content="Conteúdo de teste sobre agentes.",
                        source_type="scientific",
                        domain="agents",
                        source_url="https://arxiv.org/abs/2501.00001",
                        doi="10.48550/arXiv.2501.00001",
                    ))
                    s.commit()
                vb = c.post("/research/validate-batch")
                assert vb.status_code == 200 and vb.json()["newly_validated"] >= 1

                # 4. Auto-chain 3-step decomposition
                ch = c.post("/missions/chain?run_now=true", json={"objective": "Criar módulo de métricas locais", "risk": "low"})
                assert ch.status_code == 200
                chain = ch.json()["chain"]
                assert len(chain) == 3
                assert chain[1]["depends_on_id"] == chain[0]["id"]
                assert chain[2]["depends_on_id"] == chain[1]["id"]
                # v2.5: etapa 1 simulada não destrava as etapas 2 e 3
                assert chain[0]["status"] == "completed_simulated"
                assert chain[1]["status"] == "queued" and chain[2]["status"] == "queued"

                # 5. Continuous mission chat endpoint
                chat = c.post(f"/missions/{m['id']}/chat", json={"message": "Detalhe o passo 1 por favor"})
                assert chat.status_code == 200 and chat.json()["mission_id"] == m["id"]
        finally:
            db_module.engine.dispose()
            db_module.engine = orig_engine
            settings.ollama_base_url = orig_url
            settings.simulate_if_model_offline = orig_sim
