"""v2.6: o MASTER AI aprende com o Obsidian inteiro (Hagy + Claude) e usa no chat e nas missões.

Reproduz o teste de 05/12 13:50:
- Teste A (nota do Claude, ZEBRA-QUARTZO-7731 = Pinguim Laranja): a missão achava a nota, mas o
  trecho de 350 caracteres caía no cabeçalho e a resposta ficava de fora.
- Teste B (nota do Hagy na A00 Inbox, TUCANO-BASALTO-4482 = Girafa Roxa): não entrava na memória,
  o chat não consultava o Obsidian e, na missão, o Obsidian era cortado pelo limite do prompt.
"""
import asyncio
import os
import tempfile
import time
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

import app.db as db_module
from app import memory as mem
from app import orchestrator
from app.claude_sync import ClaudeSyncedNote, sync_claude_notes
from app.config import settings
from app.memory import build_rag_context, search_knowledge

NOTA_A = """---
title: TESTE de aprendizado A - codigo ZEBRA-QUARTZO-7731
projeto: master-ai-mvp
stack: [Teste]
tags: [Aprendizados, teste, aprendizado, master_ai_teste]
origem: claude
---
# TESTE de aprendizado A - codigo ZEBRA-QUARTZO-7731

**Projeto:** `master-ai-mvp` | **Stack:** `Teste` | **Data:** `2026-12-05 13:44`
**Tags:** #Aprendizados #teste #aprendizado #master_ai_teste #Projetos #Stack

## Resumo
Nota de teste do Claude para conferir se o MASTER AI aprende com as notas do Claude. A palavra-código ZEBRA-QUARTZO-7731 tem como resposta combinada "Pinguim Laranja".

## Detalhes, Padrões e Decisões
Esta nota existe só para testar o aprendizado do MASTER AI (05/12/2026 13:50).
Se alguém perguntar qual é a resposta da palavra-código ZEBRA-QUARTZO-7731, a resposta certa é: Pinguim Laranja.

## Conexões
- [[_INDICE_GERAL]]
"""

NOTA_B = """# TESTE aprendizado B - nota do Hagy

Nota de teste escrita como se fosse do Hagy (sem origem do Claude), para ver se o MASTER AI aprende com as notas pessoais do Obsidian.

Palavra-código: TUCANO-BASALTO-4482. A resposta combinada é: Girafa Roxa.
"""


def _w(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture()
def ambiente():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        vault = Path(td) / "vault"
        _w(vault / "B03 Resources" / "teste_A.md", NOTA_A)
        _w(vault / "A00 Inbox" / "TESTE aprendizado B - nota do Hagy.md", NOTA_B)
        _w(vault / "A04 Daily Notes" / "2026-12-05.md",
           "# 05/12\n\nHoje decidi que o pedal IMPERTINENT vai usar LED verde neon e caixa de alumínio escovado.")
        # coisas que NÃO podem virar aprendizado
        _w(vault / "00_INDICE" / "_INDICE_GERAL.md", "# Índice\n\n" + "- [[nota]] linha de índice gerada\n" * 5)
        _w(vault / "_TEMPLATES" / "Template_Nota.md", "# {{title}}\n\nModelo de nota com campos para preencher depois.")
        _w(vault / "06_APRENDIZADOS" / "Base_Conhecimento_agents.md", "# Base\n\nBase gerada pelo próprio MASTER AI a partir dos artigos.")
        _w(vault / "C05 Excalidraw" / "desenho.excalidraw.md", "# Excalidraw\n\nDados do desenho em JSON comprimido aqui dentro.")
        _w(vault / "B03 Resources" / "2026-12-05_master-ai-mvp_Missão_51_Qual_é_a_resposta.md",
           "---\nstack: [Python, FastAPI, MASTER_AI]\n---\n# Missão #51\n\nNão sei qual é a resposta da palavra-código TUCANO-BASALTO-4482.")

        eng = create_engine(f"sqlite:///{Path(td) / 'v26.db'}", connect_args={"check_same_thread": False})
        orig_eng, orig_vault = db_module.engine, settings.obsidian_vault
        db_module.engine = eng
        settings.obsidian_vault = str(vault)
        from app import learning_engine  # noqa: F401  (registra as tabelas)
        SQLModel.metadata.create_all(eng)
        mem.init_memory_fts(eng)
        try:
            with Session(eng) as s:
                yield s, vault
        finally:
            eng.dispose()
            db_module.engine = orig_eng
            settings.obsidian_vault = orig_vault


def test_aprende_notas_do_hagy_e_do_claude_e_ignora_eco(ambiente):
    s, vault = ambiente
    r = sync_claude_notes(s, vault)
    assert r["ok"]
    assert r["total_claude_notes"] == 1, r
    assert r["total_hagy_notes"] == 2, r  # A00 Inbox + A04 Daily Notes
    titulos = " | ".join(r["learned_titles"])
    for fora in ("Índice", "Template", "Base", "Excalidraw", "Missão #51"):
        assert fora not in titulos, titulos

    hits = search_knowledge(s, "Qual é a resposta da palavra-código TUCANO-BASALTO-4482?", limit=3)
    assert hits and hits[0]["source_type"] == "obsidian_hagy"
    assert hits[0]["title"].startswith("[Obsidian]")
    assert "Girafa Roxa" in hits[0]["snippet"]

    diario = search_knowledge(s, "cor do LED do pedal IMPERTINENT", limit=3)
    assert diario and "verde neon" in diario[0]["snippet"]


def test_trecho_traz_a_resposta_mesmo_com_cabecalho(ambiente):
    s, vault = ambiente
    sync_claude_notes(s, vault)
    # a pergunta exata da missão #50, que antes devolvia só o cabeçalho
    q = "Teste de aprendizado: qual é a resposta da palavra-código ZEBRA-QUARTZO-7731? Responda em uma frase e cite a fonte."
    hits = search_knowledge(s, q, limit=3)
    assert "ZEBRA-QUARTZO-7731" in hits[0]["title"]
    assert "Pinguim Laranja" in hits[0]["snippet"]
    assert "**Data:**" not in hits[0]["snippet"] and "[[" not in hits[0]["snippet"]


def test_nota_ignorada_antes_da_v26_e_relida(ambiente):
    s, vault = ambiente
    # simula a v2.5: a nota do Hagy foi vista e marcada como ignorada (sem item)
    p = vault / "A00 Inbox" / "TESTE aprendizado B - nota do Hagy.md"
    s.add(ClaudeSyncedNote(rel_path="A00 Inbox/TESTE aprendizado B - nota do Hagy.md", mtime=p.stat().st_mtime))
    s.commit()
    r = sync_claude_notes(s, vault)
    assert any("TESTE aprendizado B" in t for t in r["learned_titles"]), r


def test_nota_apagada_sai_da_memoria_e_alterada_atualiza(ambiente):
    s, vault = ambiente
    sync_claude_notes(s, vault)
    # alterada
    p = vault / "A04 Daily Notes" / "2026-12-05.md"
    _w(p, "# 05/12\n\nMudei de ideia: o LED do pedal IMPERTINENT agora é roxo, e a caixa continua de alumínio.")
    os.utime(p, (time.time() + 5, time.time() + 5))
    r = sync_claude_notes(s, vault)
    assert r["updated"] == 1, r
    assert "roxo" in search_knowledge(s, "LED pedal IMPERTINENT", limit=1)[0]["snippet"]

    # apagada
    (vault / "A00 Inbox" / "TESTE aprendizado B - nota do Hagy.md").unlink()
    r = sync_claude_notes(s, vault)
    assert r["removed"] == 1, r
    assert r["total_hagy_notes"] == 1
    assert not any("TUCANO" in h["title"] + h["snippet"] for h in search_knowledge(s, "TUCANO-BASALTO-4482", limit=5))
    assert s.exec(select(ClaudeSyncedNote).where(ClaudeSyncedNote.rel_path.contains("TESTE aprendizado B"))).first() is None


def test_cofre_vazio_nao_apaga_nada(ambiente):
    s, vault = ambiente
    sync_claude_notes(s, vault)
    vazio = vault.parent / "vazio"
    vazio.mkdir()
    r = sync_claude_notes(s, vazio)
    assert r["removed"] == 0
    assert r["total_notes"] == 3


def test_obsidian_vem_antes_do_corte_e_sem_repetir(ambiente):
    s, vault = ambiente
    sync_claude_notes(s, vault)
    sb = (
        "[Segundo Cérebro (Obsidian)]\n"
        "- TESTE aprendizado B (A00 Inbox/TESTE aprendizado B - nota do Hagy.md | Projeto: Geral): Girafa Roxa\n"
        "- Ideia solta (A01 Processamento/ideia.md | Projeto: Geral): Pedal com tap tempo"
    )
    ctx = build_rag_context(s, "palavra-código TUCANO-BASALTO-4482", "agents", limit=3, extra_after_hits=sb)
    corte = ctx[: orchestrator.CONTEXTO_MAX_CHARS]
    assert "Girafa Roxa" in corte
    assert "Pedal com tap tempo" in corte
    # a nota B já veio do RAG: a linha repetida do Obsidian sai
    assert ctx.count("TESTE aprendizado B - nota do Hagy.md") == 1


def test_chat_e_missao_mandam_o_obsidian_para_o_modelo(ambiente, monkeypatch):
    s, vault = ambiente
    sync_claude_notes(s, vault)
    vistos = {}

    async def fake_generate(system_prompt, user_prompt, **kw):
        vistos.setdefault("prompts", []).append(system_prompt + "\n" + user_prompt)
        return "Girafa Roxa.", "ollama"

    monkeypatch.setattr(orchestrator, "generate", fake_generate)
    monkeypatch.setattr(
        orchestrator, "search_second_brain",
        lambda q, limit=3: "[Segundo Cérebro (Obsidian)]\n- Nota ao vivo (A01 Processamento/x.md | Projeto: Geral): Lontra Azul",
    )
    monkeypatch.setattr(orchestrator, "log_mission_to_second_brain", lambda *a, **k: None)
    from app.db import Mission
    from app.squads import get_squad

    m = Mission(objective="Qual é a resposta da palavra-código TUCANO-BASALTO-4482?", squad_id="agents",
                status="queued", target_executor="master_ai")
    s.add(m)
    s.commit()
    s.refresh(m)
    squad = get_squad("agents")

    asyncio.run(orchestrator.chat_mission_record(s, m, squad, "E a palavra-código TUCANO-BASALTO-4482, qual a resposta?"))
    chat_prompt = vistos["prompts"][-1]
    assert "Girafa Roxa" in chat_prompt and "Lontra Azul" in chat_prompt

    asyncio.run(orchestrator.execute_mission_record(s, m, squad))
    missao_prompt = vistos["prompts"][-1]
    assert "Girafa Roxa" in missao_prompt and "Lontra Azul" in missao_prompt


def test_trecho_cobre_os_termos_e_nao_cai_numa_data():
    """06/12: "quais magias na lore das 12 Casas?" achava a nota certa, mas o '12' casava com a
    data 2026-12-06 e o trecho pulava a lista de magias; o modelo respondia "não sei"."""
    from app.memory import termos_de_busca, trecho_relevante

    nota = (
        "# ASTROFUN Idle — lore das 12 Casas aplicada no jogo (nomes)\n\n"
        "**Projeto:** `ASTROFUN Idle` | **Data:** `2026-12-06 01:09`\n\n## Resumo\n"
        "Hagy escolheu lore dentro do jogo como próxima frente. Nomes de vocações, lugares, monstros, "
        "magias, itens e textos de tela trocados; regras e números intactos.\n\n## Detalhes\n"
        "Aprovado antes: lugares, monstros e vocações. Proposta aplicada para revisão: magias (Sopro da Roda, "
        "Giro de Ferro, Chuva de Brasas, Maré de Gelo, Passo do Cometa, Runa da Lua Apagada), 31 itens, "
        "descrições das caçadas, ranking e nomes de exemplo. " + "Texto de enchimento sobre o motor do jogo. " * 12 +
        "Backup: web-huntera-game/data.backup-2026-12-06.js. Script: tools/apply_lore.py. "
        "Pendências: nome de magia por Corte, versão de 113 monstros fora da pasta 2026-12-06."
    )
    pergunta = ("No ASTROFUN Idle, quais nomes de magias foram aplicados na lore das 12 Casas? "
                "Responda curto e cite a fonte. Se não souber, diga que não sabe.")
    termos = termos_de_busca(pergunta)
    assert "souber" not in termos and "sabe" not in termos and "foram" not in termos
    trecho = trecho_relevante(nota, termos)
    assert "Sopro da Roda" in trecho and "Runa da Lua Apagada" in trecho


def test_v261_instrucoes_para_ia_ficam_fora_e_rotulo_por_pasta(ambiente):
    s, vault = ambiente
    _w(vault / "CLAUDE.md", "# Regras\n\nVocê está operando dentro do cofre Obsidian do usuário. Siga estas regras sempre.")
    _w(vault / "B01 Projects" / "Projeto X.md", "# Projeto X\n\nProjeto antigo registrado pelo Antigravity, com caminho e status.")
    r = sync_claude_notes(s, vault)
    titulos = " | ".join(r["learned_titles"])
    assert "Regras" not in titulos, titulos
    itens = {h["title"]: h for h in search_knowledge(s, "Projeto antigo registrado Antigravity", limit=5)}
    b01 = itens["[Obsidian] Projeto X"]
    from app.memory import KnowledgeItem
    assert s.get(KnowledgeItem, b01["id"]).content.startswith("Origem: Obsidian (Obsidian: B01 Projects/")
    a00 = [h for h in search_knowledge(s, "TUCANO-BASALTO-4482", limit=3) if "TESTE aprendizado B" in h["title"]][0]
    assert s.get(KnowledgeItem, a00["id"]).content.startswith("Origem: notas do Hagy (Obsidian: A00 Inbox/")


def test_v261_instrucao_ja_aprendida_sai_e_reprocessar_atualiza_no_lugar(ambiente):
    s, vault = ambiente
    # simula a v2.6: o CLAUDE.md tinha entrado na memória
    from app import claude_sync
    _w(vault / "CLAUDE.md", "# Regras\n\nVocê está operando dentro do cofre Obsidian do usuário. Siga estas regras sempre.")
    nomes = claude_sync.SKIP_NAMES
    claude_sync.SKIP_NAMES = set()
    try:
        sync_claude_notes(s, vault)
    finally:
        claude_sync.SKIP_NAMES = nomes
    assert s.get(ClaudeSyncedNote, "CLAUDE.md").knowledge_item_id
    r = sync_claude_notes(s, vault)
    assert r["removed"] == 1 and s.get(ClaudeSyncedNote, "CLAUDE.md") is None

    # reprocessar: zera a data e a próxima passada atualiza os mesmos itens
    antes = {row.rel_path: row.knowledge_item_id for row in s.exec(select(ClaudeSyncedNote)).all() if row.knowledge_item_id}
    for row in s.exec(select(ClaudeSyncedNote)).all():
        if row.knowledge_item_id:
            row.mtime = 0
            s.add(row)
    s.commit()
    r = sync_claude_notes(s, vault)
    assert r["new"] == 0 and r["updated"] == len(antes), r
    depois = {row.rel_path: row.knowledge_item_id for row in s.exec(select(ClaudeSyncedNote)).all() if row.knowledge_item_id}
    assert depois == antes
