"""v2.9.1: glossário PT -> termos técnicos na busca por palavras.

No PC (06/12) as duas perguntas que nem palavras nem significado acertavam:
"placa de vídeo" (a nota diz "RX 580") e "configuração de MCP" (a nota diz "mcp_config.json").
"""
from app.memory import KnowledgeItem, add_knowledge_item, search_knowledge, termos_de_busca
from tests.test_v2_5_aprendizado import sessao  # noqa: F401  (fixture)


def test_glossario_acrescenta_sem_tirar_termos_da_pergunta():
    t = termos_de_busca("Qual é a placa de vídeo do PC do Hagy?")
    assert "placa" in t and "vídeo" in t and "rx" in t and "gpu" in t
    t = termos_de_busca("Em que arquivo fica a configuração de MCP do Antigravity?")
    assert "config" in t and "configuração" in t and "antigravity" in t
    # só a expressão inteira: "placa" sozinha (placa de rede) não puxa termos de GPU
    assert "gpu" not in termos_de_busca("qual a placa de rede?")
    assert termos_de_busca("receita de bolo") == ["receita", "bolo"]


def test_palavras_acham_rx580_e_mcp_config(sessao):
    hw = add_knowledge_item(sessao, KnowledgeItem(
        title="[Obsidian] Regras de Hardware e Arquitetura", source_type="obsidian_hagy", domain="ai_llm",
        scope="collective", validated=True,
        content="Origem: Obsidian\n\nAPI local com 12 squads para Ryzen 5 5600 + RX 580 8GB, um modelo por vez."))
    cfg = add_knowledge_item(sessao, KnowledgeItem(
        title="[Claude] Dossiê — Antigravity", source_type="claude_session", domain="mcp", scope="collective",
        validated=True, content="Origem: Claude\n\nOs servidores MCP do Antigravity ficam em ~/.gemini/antigravity/mcp_config.json."))
    add_knowledge_item(sessao, KnowledgeItem(
        title="[Claude] PC Sentinel", source_type="claude_session", domain="devops_aiops", scope="collective",
        validated=True, content="Origem: Claude\n\nMonitor do PC do Hagy: temperatura, disco e processos."))
    # como na base real: "Hagy" e "PC" aparecem em muitas notas (termos comuns pesam pouco)
    for i in range(8):
        add_knowledge_item(sessao, KnowledgeItem(
            title=f"[Claude] Sessão {i}", source_type="claude_session", domain="agents", scope="collective",
            validated=True, content=f"Origem: Claude\n\nO Hagy pediu ajuste {i} no PC e no projeto."))
    r = search_knowledge(sessao, "Qual é a placa de vídeo do PC do Hagy?", limit=3, modo="palavras")
    assert r[0]["id"] == hw.id and "RX 580" in r[0]["snippet"]
    r = search_knowledge(sessao, "Em que arquivo fica a configuração de MCP do Antigravity?", limit=3, modo="palavras")
    assert r[0]["id"] == cfg.id and "mcp_config.json" in r[0]["snippet"]
