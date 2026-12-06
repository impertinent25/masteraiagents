from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import create_engine
import app.db as db_module
from app.main import app
from app.config import settings


def test_memory_rag_and_security():
    tmp_db = Path("test_phase3_tmp.db")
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
            # 1. Ingest knowledge item with provenance
            k = c.post("/knowledge", json={
                "title": "ReAct: Synergizing Reasoning and Acting",
                "content": "Padrao ReAct intercala raciocinio verbal e acoes em ferramentas com observacoes do ambiente.",
                "domain": "agents",
                "source_type": "peer_reviewed",
                "source_url": "https://arxiv.org/abs/2210.03629",
                "author": "Yao et al.",
                "tags": "react,agents",
            }).json()
            assert k["validated"] is False
            assert k["scope"] == "squad"

            # Unvalidated item should not appear when validated_only=true
            s0 = c.get("/knowledge/search", params={"q": "ReAct", "validated_only": "true", "pesquisa": "true"}).json()
            assert s0["count"] == 0

            # Validate and promote to collective
            kv = c.post(f"/knowledge/{k['id']}/validate", json={"confidence": 0.92, "promote_collective": True}).json()
            assert kv["validated"] is True
            assert kv["scope"] == "collective"

            # Now search returns it with citation
            s1 = c.get("/knowledge/search", params={"q": "ReAct", "validated_only": "true", "pesquisa": "true"}).json()
            assert s1["count"] == 1
            # v3.0: artigo científico fica fora da busca normal; entra quando a pergunta pede pesquisa
            assert c.get("/knowledge/search", params={"q": "ReAct"}).json()["count"] == 0
            assert c.get("/knowledge/search", params={"q": "artigos sobre ReAct"}).json()["count"] == 1
            assert "[Fonte #" in s1["results"][0]["citation"]

            # 2. Security allowlist: .env and path traversal must be blocked (403)
            b1 = c.post("/knowledge/ingest-file", json={"rel_path": ".env", "domain": "security_governance"})
            assert b1.status_code == 403
            b2 = c.post("/knowledge/ingest-file", json={"rel_path": "../secret.txt", "domain": "security_governance"})
            assert b2.status_code == 403

            # Safe workspace file ingestion works
            ok_file = c.post("/knowledge/ingest-file", json={"rel_path": "README.md", "domain": "architecture"}).json()
            assert ok_file["chunks_ingested"] >= 1

            # 3. Procedural memory + Episodic memory on mission run
            proc = c.post("/memory/procedural", json={
                "squad_id": "agents",
                "title": "Checklist ReAct",
                "checklist": "1. Definir limite de passos; 2. Validar ferramentas; 3. Registrar evidencias.",
            })
            assert proc.status_code == 200

            m = c.post("/missions", json={"objective": "Aplicar ReAct com seguranca", "risk": "low"}).json()
            r = c.post(f"/missions/{m['id']}/run").json()
            assert r["mission"]["status"] == "completed_simulated"

            eps = c.get("/memory/episodic", params={"squad_id": m["squad_id"]}).json()
            assert len(eps) >= 1
            assert eps[0]["mission_id"] == m["id"]
    finally:
        db_module.engine.dispose()
        db_module.engine = orig_engine
        settings.ollama_base_url = orig_url
        settings.simulate_if_model_offline = orig_sim
        if tmp_db.exists():
            tmp_db.unlink()
