"""v2.5: o MASTER AI precisa achar o que aprendeu e não pode aprender lixo.

Reproduz os problemas da auditoria de 05/12:
1. a busca usava só as 8 primeiras palavras (com "do", "em", "uma") e trazia a fonte errada;
2. o trecho das notas do Claude era só o cabeçalho;
3. toda resposta virava aprendizado validado, inclusive testes, eco e alucinação;
4. resposta simulada contava como concluída e destravava a próxima etapa da cadeia;
5. o worker ficava pausado por "pouca RAM" mesmo com o modelo já carregado.
"""
import tempfile
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

import app.db as db_module
from app import memory as mem
from app import resources
from app.db import DONE_STATUSES, Mission, get_next_eligible_mission
from app.learning_engine import LearnedInsight, learn_from_mission, promote_mission_learning
from app.memory import KnowledgeItem, add_knowledge_item, search_knowledge
from app.orchestrator import consulta_rag_chat

RESPOSTA_LONGA = (
    "Para reduzir a latência do pipeline de RAG local, divida os documentos em blocos de 900 caracteres "
    "com sobreposição de 120, indexe no FTS5 com peso maior no título e corte o contexto em 1800 caracteres.\n"
    "- Use bm25 com peso 5 no título e 1 no conteúdo para ranquear melhor as fontes.\n"
    "- Remova palavras vazias da consulta antes de montar o MATCH do FTS5.\n"
    "- Prefira notas validadas do Claude a aprendizados automáticos de missões.\n"
)


@pytest.fixture()
def sessao():
    with tempfile.TemporaryDirectory() as td:
        eng = create_engine(f"sqlite:///{Path(td) / 'v25.db'}", connect_args={"check_same_thread": False})
        orig = db_module.engine
        db_module.engine = eng
        from app import learning_engine, claude_sync  # noqa: F401  (registra as tabelas)
        SQLModel.metadata.create_all(eng)
        mem.init_memory_fts(eng)
        try:
            with Session(eng) as s:
                yield s
        finally:
            eng.dispose()
            db_module.engine = orig


def _base_do_teste(s):
    eco = add_knowledge_item(s, KnowledgeItem(
        title="Aprendizado Missão #48: Teste do Núcleo: responda em uma frase curta qual é a capital do Brasil",
        content="Objetivo: Teste do Núcleo: responda em uma frase curta qual é a capital do Brasil.\n- A capital do Brasil é Brasília.",
        source_type="mission_learning", domain="apis_prompting", scope="collective", validated=True, confidence=0.85,
        tags="auto_learning,apis_prompting,mission_execution",
    ))
    nota = add_knowledge_item(s, KnowledgeItem(
        title="[Claude] MASTER AI — Interface NÚCLEO (chat estilo ChatGPT + cubo 3D Matrix)",
        content=(
            "Origem: Claude (Obsidian: C04 Claude Obsidian/07 Decisoes e Historico/nucleo.md)\nProjeto: master-ai-mvp\n\n"
            "# MASTER AI — Interface NÚCLEO\n\n**Projeto:** `master-ai-mvp` | **Stack:** `HTML, CSS, Three.js` | **Data:** `2026-12-05`\n\n"
            "## Decisões\n- O cérebro central é um cubo 3D. As 12 arestas do cubo são os 12 squads.\n"
            "- Quando um squad trabalha, a aresta dele se solta do cubo e vira um mini terminal com a fala do agente.\n"
        ),
        source_type="claude_session", domain="ux_ui", scope="collective", validated=True, confidence=0.9,
        tags="claude,obsidian,master-ai-mvp,ux_ui",
    ))
    return eco, nota


def test_busca_ignora_palavras_vazias_e_acha_a_nota_certa(sessao):
    eco, nota = _base_do_teste(sessao)
    pergunta = "o que é a interface Núcleo do MASTER AI e o que acontece com as arestas do cubo quando um squad trabalha?"
    res = search_knowledge(sessao, pergunta, squad_id="apis_prompting", limit=3)
    assert res and res[0]["id"] == nota.id


def test_trecho_mostra_conteudo_e_nao_o_cabecalho(sessao):
    _, nota = _base_do_teste(sessao)
    res = search_knowledge(sessao, "arestas do cubo squad", limit=1)
    assert res[0]["id"] == nota.id
    assert "arestas" in res[0]["snippet"].lower()
    assert not res[0]["snippet"].startswith("Origem:")


def test_chat_busca_pela_mensagem_e_nao_pelo_objetivo_antigo():
    obj = "Teste do Núcleo: responda em uma frase curta qual é a capital do Brasil."
    msg = "o que acontece com as arestas do cubo quando um squad trabalha?"
    assert consulta_rag_chat(obj, msg) == msg
    # mensagem curta demais ("e agora?") ainda usa o objetivo como contexto
    assert obj in consulta_rag_chat(obj, "e agora?")


def test_nao_aprende_de_teste_nem_de_resposta_curta(sessao):
    assert learn_from_mission(sessao, 48, "apis_prompting", "Teste do Núcleo: capital do Brasil", RESPOSTA_LONGA) is None
    assert learn_from_mission(sessao, 49, "apis_prompting", "Testar evento SSE na simbiose", RESPOSTA_LONGA) is None
    assert learn_from_mission(sessao, 50, "apis_prompting", "Qual a capital do Brasil?", "Brasília.") is None
    assert sessao.exec(select(KnowledgeItem)).all() == []


def test_aprendizado_novo_nao_entra_validado_e_nao_duplica(sessao):
    ins = learn_from_mission(sessao, 60, "data_finetuning", "Otimizar o RAG local do MASTER AI", RESPOSTA_LONGA)
    assert ins is not None
    learn_from_mission(sessao, 60, "data_finetuning", "Otimizar o RAG local do MASTER AI", "- Mais um ajuste importante para a busca: limitar o MATCH a 12 termos.\n" + RESPOSTA_LONGA)
    itens = sessao.exec(select(KnowledgeItem).where(KnowledgeItem.source_type == "mission_learning")).all()
    assert len(itens) == 1
    assert itens[0].validated is False and itens[0].scope == "squad"
    assert "Mais um ajuste" in itens[0].content
    assert len(sessao.exec(select(LearnedInsight)).all()) == 1
    # linhas que só repetem fontes do contexto não viram "técnica aprendida"
    learn_from_mission(sessao, 61, "data_finetuning", "Resumir o projeto", RESPOSTA_LONGA + "\n- Conforme [Fonte #747: Rumo - Fase 1] o projeto usa SQLite.")
    it61 = sessao.exec(select(KnowledgeItem).where(KnowledgeItem.title.startswith("Aprendizado Missão #61:"))).one()
    assert "[Fonte #" not in it61.content


def test_revisao_aprovada_promove_e_handoff_do_claude_ja_entra_validado(sessao):
    learn_from_mission(sessao, 70, "architecture", "Desenhar a fila do worker", RESPOSTA_LONGA)
    assert promote_mission_learning(sessao, 70) == 1
    it = sessao.exec(select(KnowledgeItem).where(KnowledgeItem.title.startswith("Aprendizado Missão #70:"))).one()
    assert it.validated is True and it.scope == "collective"

    learn_from_mission(sessao, 71, "architecture", "Desenhar o cache", RESPOSTA_LONGA, origin="handoff_completion")
    it71 = sessao.exec(select(KnowledgeItem).where(KnowledgeItem.title.startswith("Aprendizado Missão #71:"))).one()
    assert it71.validated is True and it71.scope == "collective"


def test_simulada_nao_conta_como_concluida_nem_destrava_cadeia(sessao):
    assert "completed_simulated" not in DONE_STATUSES
    pai = Mission(objective="Etapa 1", status="completed_simulated", squad_id="agents")
    sessao.add(pai); sessao.commit(); sessao.refresh(pai)
    filho = Mission(objective="Etapa 2", status="queued", squad_id="agents", depends_on_id=pai.id)
    sessao.add(filho); sessao.commit()
    assert get_next_eligible_mission(sessao) is None


def test_gate_de_ram_libera_quando_o_modelo_ja_esta_carregado(monkeypatch):
    monkeypatch.setattr(resources, "get_resource_snapshot", lambda: {"ram_total_mb": 16000, "ram_available_mb": 1200, "ram_used_pct": 92.5, "cpu_used_pct": 5.0})
    monkeypatch.setattr(resources, "modelo_carregado", lambda nome=None: True)
    ok, motivo, _ = resources.can_run_llm_safely()
    assert ok and "carregado" in motivo
    monkeypatch.setattr(resources, "modelo_carregado", lambda nome=None: False)
    ok2, motivo2, _ = resources.can_run_llm_safely()
    assert not ok2 and "RAM" in motivo2
