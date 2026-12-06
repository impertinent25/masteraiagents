"""v2.7: o script de avaliação mede busca e resposta sem gravar nada na memória."""
import importlib.util
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine, select

import app.db as db_module
from app import memory as mem
from app.memory import KnowledgeItem, add_knowledge_item

RAIZ = Path(__file__).resolve().parent.parent


def _script():
    spec = importlib.util.spec_from_file_location("avaliar", RAIZ / "scripts" / "avaliar_memoria.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _banco(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{tmp_path / 'a.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db_module, "engine", eng)
    SQLModel.metadata.create_all(eng)
    mem.init_memory_fts(eng)
    return eng


def test_busca_mede_nota_certa_e_trecho(tmp_path, monkeypatch):
    av = _script()
    eng = _banco(tmp_path, monkeypatch)
    try:
        with Session(eng) as s:
            a = add_knowledge_item(s, KnowledgeItem(
                title="[Claude] Rumo - primeira rota real", source_type="claude_session", domain="project_management",
                scope="collective", validated=True,
                content="Origem: Claude\n\n## Resumo\nPrimeira rota real na lista de desejos: Curitiba para Fortaleza, "
                        "ida 15/02/2027, alvo provisório de mil e duzentos reais. Robô não vai burlar detecção."))
            add_knowledge_item(s, KnowledgeItem(
                title="[Obsidian] Projeto gravador", source_type="obsidian_hagy", domain="ux_ui", scope="collective",
                validated=True, content="Origem: Obsidian\n\nAplicativo local que grava a tela em trinta quadros com áudio estéreo."))
            perguntas = av.perguntas_automaticas(s)
            assert perguntas and all(p["tipo"] == "automática" for p in perguntas)
            suas = [{"q": "Qual a data de ida da primeira rota real do Rumo?", "esperado": "15/02/2027", "id": a.id, "tipo": "sua"},
                    {"q": "Qual a cor do pedal?", "esperado": "verde neon", "tipo": "sua"}]
            r = av.avaliar_busca(s, perguntas + suas)
            sua = r["por_tipo"]["sua"]
            assert sua["n"] == 2 and sua["trecho"] == 1 and sua["nota"] == 1 and sua["n_nota"] == 1
            assert [f["esperado"] for f in r["falhas"]] == ["verde neon"]
    finally:
        eng.dispose()


def test_vivo_confere_resposta_e_nao_sei_sem_fonte(tmp_path, monkeypatch):
    av = _script()
    eng = _banco(tmp_path, monkeypatch)
    from app import orchestrator

    respostas = {
        "data": "A ida é 15/02/2027. Fonte: [Fonte #3: x]",
        "panda": "Não sei.",
        "cachorro": "Não sei. Fonte: [Fonte #9: inventada]",
    }

    async def fake(session, pergunta, ollama_model=None):
        chave = next(k for k in respostas if k in pergunta)
        import re
        return {"squad": "agents", "modo": "ollama", "duracao_ms": 1000, "resposta": respostas[chave],
                "fontes": re.findall(r"Fonte #(\d+)", respostas[chave])}

    monkeypatch.setattr(orchestrator, "responder_sem_registrar", fake)
    try:
        with Session(eng) as s:
            r = av.avaliar_vivo(s, [
                {"q": "qual a data?", "esperado": "15/02/2027"},
                {"q": "código panda?", "nao_sei": True},
                {"q": "nome do cachorro?", "nao_sei": True},
            ], None)
        assert [l["ok"] for l in r["linhas"]] == [True, True, False]  # "não sei" com fonte inventada é falha
    finally:
        eng.dispose()


def test_confere_aceita_lista_e_ignora_acento():
    av = _script()
    assert av._confere(["Monk"], "A vocação é o monk.")
    assert av._confere(["10013", "reservada"], "erro de porta RESERVADA no Windows")
    assert av._confere("acústica", "Plano de estudo de acustica")
    assert not av._confere(["Monk"], "É o Knight.")


def test_prompt_do_chat_proibe_inventar_dados_do_usuario(monkeypatch, tmp_path):
    from sqlmodel import Session, SQLModel, create_engine

    import app.db as db_module
    from app import memory as mem
    from app import orchestrator
    from app.squads import route_objective

    eng = create_engine(f"sqlite:///{tmp_path / 'p.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(db_module, "engine", eng)
    SQLModel.metadata.create_all(eng)
    mem.init_memory_fts(eng)
    try:
        from app.memory import KnowledgeItem, add_knowledge_item

        with Session(eng) as s:
            add_knowledge_item(s, KnowledgeItem(title="nota", content="Rumo porta 8787 painel", source_type="claude_session",
                                                scope="collective", validated=True))
            p = orchestrator.montar_prompt_chat(s, "porta do painel do Rumo", 1, route_objective("x"), "porta do painel do Rumo")
        assert "nunca invente nomes, números, códigos" in p
    finally:
        eng.dispose()
