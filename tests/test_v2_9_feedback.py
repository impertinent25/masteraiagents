"""v2.9: 👍/👎 do Hagy decide o que uma missão ensina ao MASTER AI.

- 👍 valida o aprendizado da missão e ele passa a valer para todos os squads;
- 👎 tira o aprendizado da memória e a missão não volta a aprender sozinha;
- texto novo da conversa depois do 👍 volta a esperar validação.
"""
import tempfile
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine, select

import app.db as db_module
from app import memory as mem
from app.db import Mission, record_event
from app.learning_engine import (
    LearnedInsight,
    descartar_aprendizado_missao,
    learn_from_mission,
    ultimo_feedback,
)
from app.memory import KnowledgeItem, search_knowledge

RESPOSTA = (
    "Para guardar vetores no SQLite use uma coluna BLOB com float32 e normalize antes de salvar.\n"
    "- Refaça o vetor só quando o hash do texto mudar.\n"
    "- Apague o vetor quando o item da memória for removido.\n"
    "- Faça a busca por significado e a busca por palavras e junte as duas listas por posição.\n"
)


@pytest.fixture()
def sessao():
    with tempfile.TemporaryDirectory() as td:
        eng = create_engine(f"sqlite:///{Path(td) / 'v29.db'}", connect_args={"check_same_thread": False})
        orig = db_module.engine
        db_module.engine = eng
        from app import learning_engine, claude_sync, vetores  # noqa: F401  (registra as tabelas)
        SQLModel.metadata.create_all(eng)
        mem.init_memory_fts(eng)
        try:
            with Session(eng) as s:
                yield s
        finally:
            eng.dispose()
            db_module.engine = orig


def _itens(s, mid):
    return s.exec(select(KnowledgeItem).where(KnowledgeItem.title.startswith(f"Aprendizado Missão #{mid}:"))).all()


def test_descartar_tira_item_busca_e_insight(sessao):
    learn_from_mission(sessao, 80, "data_finetuning", "Guardar vetores no SQLite", RESPOSTA)
    assert len(_itens(sessao, 80)) == 1
    assert search_knowledge(sessao, "vetores BLOB float32", limit=3, modo="palavras")
    assert descartar_aprendizado_missao(sessao, 80) == 1
    assert _itens(sessao, 80) == []
    assert sessao.exec(select(LearnedInsight)).all() == []
    fts = sessao.connection().execute(text("SELECT count(*) FROM knowledge_fts")).scalar()
    assert fts == 0
    assert search_knowledge(sessao, "vetores BLOB float32", limit=3, modo="palavras") == []


def test_depois_do_polegar_para_baixo_nao_reaprende(sessao):
    learn_from_mission(sessao, 81, "data_finetuning", "Guardar vetores no SQLite", RESPOSTA)
    record_event(sessao, "feedback_ruim", "voto=ruim", 81)
    descartar_aprendizado_missao(sessao, 81)
    assert ultimo_feedback(sessao, 81) == "ruim"
    assert learn_from_mission(sessao, 81, "data_finetuning", "Guardar vetores no SQLite | mais", RESPOSTA) is None
    assert _itens(sessao, 81) == []
    # mudou de ideia: o último voto é o que vale
    record_event(sessao, "feedback_bom", "voto=bom", 81)
    assert ultimo_feedback(sessao, 81) == "bom"
    assert learn_from_mission(sessao, 81, "data_finetuning", "Guardar vetores no SQLite", RESPOSTA) is not None


def test_texto_novo_depois_do_polegar_para_cima_volta_a_pedir_validacao(sessao):
    from app.learning_engine import promote_mission_learning

    learn_from_mission(sessao, 82, "data_finetuning", "Guardar vetores no SQLite", RESPOSTA)
    promote_mission_learning(sessao, 82)
    assert _itens(sessao, 82)[0].validated is True
    learn_from_mission(sessao, 82, "data_finetuning", "Guardar vetores | outra", "- Use numpy para a similaridade quando tiver.\n" + RESPOSTA, origin="mission_chat")
    it = _itens(sessao, 82)[0]
    assert it.validated is False and it.scope == "squad"


def test_endpoint_de_feedback(sessao):
    from fastapi.testclient import TestClient

    from app.main import app

    m = Mission(objective="Guardar vetores no SQLite", squad_id="data_finetuning", status="completed", result=RESPOSTA)
    sessao.add(m)
    sessao.commit()
    sessao.refresh(m)
    with TestClient(app) as c:
        assert c.post(f"/missions/{m.id}/feedback", json={"voto": "talvez"}).status_code == 422
        assert c.post("/missions/99999/feedback", json={"voto": "bom"}).status_code == 404

        r = c.post(f"/missions/{m.id}/feedback", json={"voto": "bom"}).json()
        assert r["validados"] == 1
        sessao.expire_all()
        it = _itens(sessao, m.id)[0]
        assert it.validated is True and it.scope == "collective"

        r = c.post(f"/missions/{m.id}/feedback", json={"voto": "ruim", "nota": "resposta errada"}).json()
        assert r["descartados"] == 1
        sessao.expire_all()
        assert _itens(sessao, m.id) == []

        # 👍 de novo depois do 👎: aprende outra vez a partir do resultado da missão
        r = c.post(f"/missions/{m.id}/feedback", json={"voto": "bom"}).json()
        assert r["validados"] == 1

        audit = c.get(f"/missions/{m.id}").json()["audit"]
        tipos = [a["event_type"] for a in audit]
        assert tipos.count("feedback_bom") == 2 and tipos.count("feedback_ruim") == 1
        assert any("resposta errada" in a["detail"] for a in audit)
