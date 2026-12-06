"""v3.0: MASTER AI enxuto — 4 modos, prompt único, artigos à parte e memória pelo MCP."""
import asyncio

from sqlmodel import select

from app import mcp_server, vetores
from app import orchestrator as orq
from app.db import Mission
from app.memory import KnowledgeItem, add_knowledge_item, pede_pesquisa, search_knowledge
from tests.test_v2_5_aprendizado import sessao  # noqa: F401  (fixture)
from tests.test_v2_8_vetores import banco  # noqa: F401  (fixture)


def _artigo(s, titulo, texto):
    return add_knowledge_item(s, KnowledgeItem(
        title=titulo, content=texto, source_type="preprint", domain="ai_llm", scope="collective", validated=True))


def test_pede_pesquisa():
    assert pede_pesquisa("Ache artigos científicos recentes sobre RAG híbrido")
    assert pede_pesquisa("o que diz a pesquisa sobre quantização?")
    assert not pede_pesquisa("Qual é a placa de vídeo do PC do Hagy?")
    assert not pede_pesquisa("em que porta ficou o dashboard?")


def test_artigos_ficam_fora_da_busca_normal(sessao):
    nota = add_knowledge_item(sessao, KnowledgeItem(
        title="[Obsidian] Vídeo do clipe", source_type="obsidian_hagy", domain="memoria", scope="collective",
        validated=True, content="Origem: Obsidian\n\nO vídeo do clipe novo sai em março, editado no DaVinci."))
    art = _artigo(sessao, "PruneVid: Visual Token Pruning for Efficient Video LLMs", "video video video tokens pruning")
    ids = [r["id"] for r in search_knowledge(sessao, "vídeo", limit=5, modo="palavras")]
    assert nota.id in ids and art.id not in ids
    ids = [r["id"] for r in search_knowledge(sessao, "artigos sobre vídeo", limit=5, modo="palavras")]
    assert art.id in ids
    ids = [r["id"] for r in search_knowledge(sessao, "vídeo", limit=5, modo="palavras", pesquisa=True)]
    assert art.id in ids


def test_artigos_ficam_fora_da_busca_por_significado(banco):
    s, ids = banco
    art = _artigo(s, "GPU memory study", "rx 580 vram gpu placa de vídeo benchmark")
    vetores.indexar_pendentes(s)
    so_notas = [a[0] for a in vetores.busca_vetorial_partes(s, "placa de vídeo", k=10, excluir_fontes=("preprint",))]
    tudo = [a[0] for a in vetores.busca_vetorial_partes(s, "placa de vídeo", k=10)]
    assert art.id in tudo and art.id not in so_notas and ids["hw"] in so_notas


def test_missao_e_chat_usam_o_mesmo_contexto_sem_subagentes_nem_antigravity(sessao, monkeypatch):
    add_knowledge_item(sessao, KnowledgeItem(
        title="[Claude] Rumo - porta do painel", source_type="claude_session", domain="memoria",
        scope="collective", validated=True, content="Origem: Claude\n\nO painel do Rumo ficou na porta 8787."))
    vistos = []

    async def falso(system, prompt, **kw):
        vistos.append(system + "\n" + prompt)
        return "O painel ficou na porta 8787 [Fonte #1].", "ollama"

    monkeypatch.setattr(orq, "generate", falso)
    m = Mission(objective="Em qual porta ficou o painel do Rumo?", squad_id="memoria")
    sessao.add(m)
    sessao.commit()
    sessao.refresh(m)
    from app.squads import get_squad

    asyncio.run(orq.execute_mission_record(sessao, m, get_squad("memoria")))
    asyncio.run(orq.responder_sem_registrar(sessao, "Em qual porta ficou o painel do Rumo?"))
    assert len(vistos) == 2
    for p in vistos:
        assert "8787" in p and "Modo Memória" in p
        assert "Xquad" not in p and "Subagentes" not in p and "Antigravity" not in p
        assert "Especialistas:" not in p and "Líder:" not in p


def test_mcp_registra_atualiza_e_esquece(sessao):
    ferramentas = {t["name"] for t in mcp_server.MCP_TOOLS}
    assert {"master_ai_perguntar", "master_ai_registrar_memoria", "master_ai_esquecer_memoria"} <= ferramentas

    r = asyncio.run(mcp_server.call_mcp_tool("master_ai_registrar_memoria", {
        "titulo": "Porta do Núcleo", "conteudo": "O Núcleo abre em 127.0.0.1:8000.", "projeto": "master-ai-mvp"}))
    assert r["acao"] == "criado"
    achou = search_knowledge(sessao, "porta do Núcleo", limit=3, modo="palavras")
    assert achou and achou[0]["id"] == r["item_id"] and "127.0.0.1:8000" in achou[0]["snippet"]

    r2 = asyncio.run(mcp_server.call_mcp_tool("master_ai_registrar_memoria", {
        "titulo": "Porta do Núcleo", "conteudo": "O Núcleo abre em 127.0.0.1:9000 agora."}))
    assert r2["acao"] == "atualizado" and r2["item_id"] == r["item_id"]
    sessao.expire_all()
    assert "9000" in sessao.get(KnowledgeItem, r["item_id"]).content

    # nota do Obsidian não pode ser apagada por aqui
    nota = add_knowledge_item(sessao, KnowledgeItem(
        title="[Obsidian] x", source_type="obsidian_hagy", domain="memoria", scope="collective",
        validated=True, content="Origem: Obsidian\n\nnota"))
    assert asyncio.run(mcp_server.call_mcp_tool("master_ai_esquecer_memoria", {"item_id": nota.id}))["apagado"] is False
    assert asyncio.run(mcp_server.call_mcp_tool("master_ai_esquecer_memoria", {"item_id": r["item_id"]}))["apagado"]
    sessao.expire_all()
    assert sessao.get(KnowledgeItem, r["item_id"]) is None
    assert search_knowledge(sessao, "porta do Núcleo", limit=3, modo="palavras") == []


def test_ids_antigos_de_squad_seguem_funcionando_na_busca(sessao):
    # aprendizado antigo gravado com o squad "architecture" (escopo do squad) aparece no modo planejar
    it = add_knowledge_item(sessao, KnowledgeItem(
        title="Aprendizado Missão #9: fila", source_type="mission_learning", domain="architecture",
        scope="squad", validated=False, content="Objetivo: fila\n- usar SQLite WAL para a fila de missões"))
    assert it.id in [r["id"] for r in search_knowledge(sessao, "fila SQLite WAL", squad_id="planejar", modo="palavras")]
    assert it.id not in [r["id"] for r in search_knowledge(sessao, "fila SQLite WAL", squad_id="codigo", modo="palavras")]


def test_embed_roda_no_processador_e_fica_carregado(monkeypatch):
    from app.config import settings

    assert vetores._corpo_embed(["oi"]) == {"model": settings.embed_model, "input": ["oi"], "truncate": True,
                                            "options": {"num_gpu": 0}, "keep_alive": "30m"}
    monkeypatch.setattr(settings, "embed_num_gpu", None)
    monkeypatch.setattr(settings, "embed_keep_alive", None)
    assert vetores._corpo_embed(["oi"]) == {"model": settings.embed_model, "input": ["oi"], "truncate": True}
