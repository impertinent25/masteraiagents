"""v2.8: busca por significado (vetores pelo Ollama) junto com a busca por palavras.

O embed de verdade é trocado por um falso que entende alguns conceitos ("placa de vídeo"
e "RX 580" são a mesma coisa), para provar a fusão sem precisar do Ollama.
"""
import pytest
from sqlmodel import Session, SQLModel, create_engine, select

import app.db as db_module
from app import memory as mem
from app import vetores
from app.config import settings
from app.memory import KnowledgeItem, add_knowledge_item, search_knowledge

CONCEITOS = {
    "gpu": ("placa de vídeo", "placa de video", "rx 580", "vram", "gpu"),
    "viagem": ("passagem", "passagens", "voo", "rota", "viagem"),
    "musica": ("música", "musica", "beat", "ableton", "mixagem"),
}


def _fake_embed(textos, timeout=120.0):
    _fake_embed.chamadas += 1
    saida = []
    for t in textos:
        t = t.lower()
        v = [float(sum(t.count(p) for p in palavras)) for palavras in CONCEITOS.values()] + [0.01]
        saida.append(vetores._normalizar(v))
    return saida


_fake_embed.chamadas = 0


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{tmp_path / 'v.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db_module, "engine", eng)
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(vetores, "embed", _fake_embed)
    vetores._cache_consultas.clear()
    vetores._matriz.update(chave=None, ids=[], dados=None)
    SQLModel.metadata.create_all(eng)
    mem.init_memory_fts(eng)
    with Session(eng) as s:
        itens = {
            "hw": add_knowledge_item(s, KnowledgeItem(
                title="[Obsidian] Regras de Hardware", source_type="obsidian_hagy", domain="ai_llm", scope="collective",
                validated=True, content="Origem: Obsidian\n\nAPI local com 12 squads para Ryzen 5 5600 + RX 580 8GB, um modelo por vez.")),
            "rumo": add_knowledge_item(s, KnowledgeItem(
                title="[Claude] Rumo - primeira rota", source_type="claude_session", domain="project_management",
                scope="collective", validated=True,
                content="Origem: Claude\n\nPrimeira rota real: Curitiba para Fortaleza em fevereiro, passagem com alvo de preço.")),
            "musica": add_knowledge_item(s, KnowledgeItem(
                title="[Claude] Mixagem no Ableton", source_type="claude_session", domain="ux_ui", scope="collective",
                validated=True, content="Origem: Claude\n\nCadeia de mixagem do beat no Ableton com compressor e limiter.")),
        }
        ids = {k: v.id for k, v in itens.items()}
        yield s, ids
    eng.dispose()


def test_indexa_so_o_que_falta_e_reindexa_o_que_mudou(banco):
    s, ids = banco
    r = vetores.indexar_pendentes(s)
    assert r["indexados"] == 3 and r["faltam"] == 0
    assert vetores.indexar_pendentes(s)["indexados"] == 0
    it = s.get(KnowledgeItem, ids["rumo"])
    it.content += " Volta em março."
    s.add(it)
    s.commit()
    assert vetores.indexar_pendentes(s)["indexados"] == 1
    st = vetores.status(s)
    assert st["itens"] == 3 and st["com_vetor"] == 3 and st["modelo"] == settings.embed_model


def test_vetor_de_item_apagado_sai(banco):
    s, ids = banco
    vetores.indexar_pendentes(s)
    from sqlalchemy import text

    s.connection().execute(text("DELETE FROM knowledgeitem WHERE id = :i"), {"i": ids["musica"]})
    s.commit()
    r = vetores.indexar_pendentes(s)
    assert r["orfaos_removidos"] == 1
    assert s.get(vetores.KnowledgeVector, ids["musica"]) is None


def test_significado_acha_o_que_palavra_nao_acha(banco):
    s, ids = banco
    vetores.indexar_pendentes(s)
    # (v2.9.1: "placa de vídeo" agora entra no glossário da busca por palavras; aqui fica uma
    # pergunta que só o significado liga à nota)
    pergunta = "Quanta vram tem o computador?"
    so_palavras = [h["id"] for h in search_knowledge(s, pergunta, limit=3, modo="palavras")]
    assert ids["hw"] not in so_palavras
    hibrida = search_knowledge(s, pergunta, limit=3)
    assert hibrida and hibrida[0]["id"] == ids["hw"]
    assert "RX 580" in hibrida[0]["snippet"]


def test_palavra_e_significado_juntos_sobem(banco):
    s, ids = banco
    vetores.indexar_pendentes(s)
    hits = search_knowledge(s, "rota da passagem para Fortaleza", limit=3)
    assert hits[0]["id"] == ids["rumo"]


def test_sem_ollama_cai_para_palavras_sem_erro(banco, monkeypatch):
    s, ids = banco
    vetores.indexar_pendentes(s)

    def quebrado(textos, timeout=120.0):
        raise vetores.EmbeddingIndisponivel("Ollama não respondeu")

    monkeypatch.setattr(vetores, "embed", quebrado)
    hits = search_knowledge(s, "Curitiba Fortaleza", limit=3)
    assert hits and hits[0]["id"] == ids["rumo"]
    assert "Ollama" in (mem.ultima_falha_vetorial or "")


def test_desligado_nao_chama_o_ollama(banco, monkeypatch):
    s, ids = banco
    vetores.indexar_pendentes(s)
    monkeypatch.setattr(settings, "embeddings_enabled", False)
    antes = _fake_embed.chamadas
    search_knowledge(s, "placa de vídeo", limit=3)
    assert _fake_embed.chamadas == antes
    assert vetores.indexar_pendentes(s)["indexados"] == 0


def test_pergunta_repetida_usa_cache(banco):
    s, ids = banco
    vetores.indexar_pendentes(s)
    search_knowledge(s, "placa de vídeo nova", limit=3)
    antes = _fake_embed.chamadas
    search_knowledge(s, "placa de vídeo nova", limit=3)
    assert _fake_embed.chamadas == antes


def test_endpoint_de_busca_aceita_modo_e_mostra_situacao(banco):
    from fastapi.testclient import TestClient

    from app.main import app

    s, ids = banco
    vetores.indexar_pendentes(s)
    with TestClient(app) as c:
        r = c.get("/knowledge/search", params={"q": "placa de vídeo", "modo": "hibrido", "limit": 3}).json()
        assert r["modo"] == "hibrido" and r["results"][0]["id"] == ids["hw"]
        assert c.get("/knowledge/search", params={"q": "x", "modo": "outro"}).status_code == 422
        st = c.get("/knowledge/vetores").json()
        assert st["com_vetor"] == 3 and st["itens"] == 3
