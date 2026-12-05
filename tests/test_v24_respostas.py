"""v2.4 — Respostas confiáveis.

Garante que:
- timeout do modelo vira falha clara (não uma "simulação" disfarçada de entrega);
- o chat manda histórico real (user/assistant) e a última mensagem do usuário por último;
- falha no chat não apaga a última resposta boa da missão;
- o bloco <think> do deepseek-r1 não aparece na resposta;
- o painel não liga a "Cadeia 3x" nem escolhe o deepseek sozinho.
"""
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import create_engine

import app.db as db_module
import app.orchestrator as orch
from app.config import settings
from app.llm import LocalModelTimeout, clean_answer
from app.main import app

INDEX = Path(__file__).resolve().parent.parent / "app" / "static" / "index.html"


class _Env:
    def __enter__(self):
        self.orig = (settings.ollama_base_url, settings.simulate_if_model_offline, settings.claude_sync_enabled, db_module.engine, orch.generate)
        settings.ollama_base_url = "http://127.0.0.1:59999"
        settings.simulate_if_model_offline = True
        settings.claude_sync_enabled = False
        self.td = tempfile.TemporaryDirectory()
        db_module.engine = create_engine(f"sqlite:///{Path(self.td.name) / 'v24.db'}", connect_args={"check_same_thread": False})
        return self

    def __exit__(self, *a):
        db_module.engine.dispose()
        settings.ollama_base_url, settings.simulate_if_model_offline, settings.claude_sync_enabled, db_module.engine, orch.generate = self.orig
        self.td.cleanup()


def _fake_ok(reply_text, calls):
    async def fake(system_prompt, user_prompt, provider=None, on_progress=None, ollama_model=None, on_token=None, history=None):
        calls.append({"system": system_prompt, "user": user_prompt, "history": history or []})
        return reply_text, "ollama"
    return fake


async def _fake_timeout(*a, **k):
    raise LocalModelTimeout("o modelo deepseek-r1:8b não respondeu em 120s")


def test_timeout_vira_falha_clara():
    with _Env():
        orch.generate = _fake_timeout
        with TestClient(app) as c:
            m = c.post("/missions", json={"objective": "Explique o que é RAG em uma frase", "risk": "low"}).json()
            r = c.post(f"/missions/{m['id']}/run").json()
            mission = c.get(f"/missions/{m['id']}").json()["mission"]
            assert mission["status"] == "failed", r
            assert "não respondeu" in mission["result"]
            assert "Simulação" not in mission["result"]


def test_chat_usa_historico_real_e_ultima_mensagem_por_ultimo():
    with _Env():
        calls = []
        orch.generate = _fake_ok("Primeira resposta do squad", calls)
        with TestClient(app) as c:
            m = c.post("/missions", json={"objective": "Quero um plano para estudar acústica", "risk": "low"}).json()
            c.post(f"/missions/{m['id']}/run")
            orch.generate = _fake_ok("Segunda resposta", calls)
            out = c.post(f"/missions/{m['id']}/chat", json={"message": "resume em 3 tópicos"}).json()
            assert out["reply"] == "Segunda resposta"
            last = calls[-1]
            assert last["user"] == "resume em 3 tópicos"
            roles = [h["role"] for h in last["history"]]
            assert "assistant" in roles
            assert any(h["role"] == "assistant" and "Primeira resposta" in h["content"] for h in last["history"])
            assert "Quero um plano para estudar acústica" in last["system"]


def test_falha_no_chat_nao_apaga_resposta_boa():
    with _Env():
        calls = []
        orch.generate = _fake_ok("Resposta boa", calls)
        with TestClient(app) as c:
            m = c.post("/missions", json={"objective": "Liste 3 tipos de microfone", "risk": "low"}).json()
            c.post(f"/missions/{m['id']}/run")
            orch.generate = _fake_timeout
            out = c.post(f"/missions/{m['id']}/chat", json={"message": "e qual o melhor para voz?"}).json()
            assert out["status"] == "failed"
            assert "não respondeu" in out["reply"]
            mission = c.get(f"/missions/{m['id']}").json()["mission"]
            assert mission["result"] == "Resposta boa"
            assert mission["status"] == "completed"
            # a falha não volta como "histórico" na próxima pergunta
            orch.generate = _fake_ok("ok", calls)
            c.post(f"/missions/{m['id']}/chat", json={"message": "tenta de novo"})
            assert not any("não respondeu" in h["content"] for h in calls[-1]["history"])


def test_remove_bloco_think_do_deepseek():
    assert clean_answer("<think>pensando muito...</think>\n\nBrasília.") == "Brasília."
    assert clean_answer("raciocínio solto</think>Resposta") == "Resposta"
    assert clean_answer("Sem think") == "Sem think"


def test_painel_nao_liga_cadeia_nem_escolhe_deepseek_sozinho():
    html = INDEX.read_text(encoding="utf-8")
    # Núcleo (v2.5): cadeia começa desligada e o modelo começa em "padrão" (o backend escolhe o qwen2.5:7b)
    assert 'id="chain-3x" type="checkbox" checked' not in html
    assert "cadeia:false" in html
    assert "padrão (qwen2.5:7b)" in html
