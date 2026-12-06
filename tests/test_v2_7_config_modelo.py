"""v2.7: contexto, temperatura e tempo de carga do modelo vêm do .env."""
import asyncio

from app import llm, orchestrator
from app.config import settings


def _captura_payload(monkeypatch):
    visto = {}

    async def fake_request(url, payload, use_stream, on_progress, on_token, timeout):
        visto["payload"] = payload
        return "ok"

    monkeypatch.setattr(llm, "_ollama_request", fake_request)
    return visto


def test_num_ctx_temperatura_e_keep_alive_vao_para_o_ollama(monkeypatch):
    visto = _captura_payload(monkeypatch)
    monkeypatch.setattr(settings, "ollama_num_ctx", 8192)
    monkeypatch.setattr(settings, "ollama_temperature", 0.1)
    monkeypatch.setattr(settings, "ollama_keep_alive", "30m")
    asyncio.run(llm._generate_ollama("sistema", "pergunta"))
    p = visto["payload"]
    assert p["options"] == {"temperature": 0.1, "num_ctx": 8192}
    assert p["keep_alive"] == "30m"


def test_sem_keep_alive_usa_o_padrao_do_ollama(monkeypatch):
    visto = _captura_payload(monkeypatch)
    monkeypatch.setattr(settings, "ollama_keep_alive", None)
    asyncio.run(llm._generate_ollama("s", "p"))
    assert "keep_alive" not in visto["payload"]
    assert visto["payload"]["options"]["num_ctx"] == settings.ollama_num_ctx


def test_espaco_para_fontes_cresce_com_a_janela(monkeypatch):
    monkeypatch.setattr(settings, "ollama_num_ctx", 4096)
    assert 3400 <= orchestrator.contexto_max_chars() <= 3600
    monkeypatch.setattr(settings, "ollama_num_ctx", 8192)
    assert orchestrator.contexto_max_chars() >= 6900
    monkeypatch.setattr(settings, "ollama_num_ctx", 512)
    assert orchestrator.contexto_max_chars() == 2000


def test_providers_mostra_a_janela():
    info = llm.configured_providers()["ollama"]
    assert info["num_ctx"] == settings.ollama_num_ctx


def test_responder_sem_registrar_usa_o_prompt_do_chat_e_nao_grava_nada(monkeypatch, tmp_path):
    """Avaliação ao vivo: mesma montagem do chat, nenhuma missão/passo/aprendizado gravado."""
    from sqlmodel import Session, SQLModel, create_engine, select

    import app.db as db_module
    from app import memory as mem
    from app.db import Mission, MissionStep
    from app.learning_engine import LearnedInsight
    from app.memory import KnowledgeItem, add_knowledge_item

    eng = create_engine(f"sqlite:///{tmp_path / 'aval.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db_module, "engine", eng)
    SQLModel.metadata.create_all(eng)
    mem.init_memory_fts(eng)
    visto = {}

    async def fake_generate(system_prompt, user_prompt, **kw):
        visto["system"] = system_prompt
        return "Girafa Roxa. Fonte: [Fonte #1: nota]", "ollama"

    monkeypatch.setattr(orchestrator, "generate", fake_generate)
    try:
        with Session(eng) as s:
            add_knowledge_item(s, KnowledgeItem(
                title="[Obsidian] Teste B", content="Palavra-código: TUCANO-BASALTO-4482. A resposta combinada é: Girafa Roxa.",
                source_type="obsidian_hagy", domain="agents", scope="collective", validated=True))
            r = asyncio.run(orchestrator.responder_sem_registrar(s, "Qual a resposta da palavra-código TUCANO-BASALTO-4482?"))
            assert r["resposta"].startswith("Girafa Roxa") and r["fontes"] == ["1"] and r["modo"] == "ollama"
            assert "Girafa Roxa" in visto["system"]
            assert s.exec(select(Mission)).first() is None
            assert s.exec(select(MissionStep)).first() is None
            assert s.exec(select(LearnedInsight)).first() is None
    finally:
        eng.dispose()
