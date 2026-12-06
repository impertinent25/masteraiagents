"""Isola os testes do cofre do Obsidian e da pasta deliverables/ de verdade.

Até a v2.6, cada execução dos testes no PC do Hagy registrava missões falsas no Segundo
Cérebro ("Missão_1_Liste_3_tipos_de_microfone_2.md", "_3", "_4"...) e sobrescrevia os
entregáveis mission_1..3 do projeto. Aqui todo acesso ao brain.py vira "não instalado" e os
entregáveis vão para uma pasta temporária. Um teste que precise do cofre usa uma pasta
própria (veja test_claude_sync.py e test_v2_6_obsidian.py).
"""
import pytest


@pytest.fixture(autouse=True)
def _isolar_cofre_e_entregaveis(monkeypatch, tmp_path):
    from app import antigravity_bridge, learning_engine, main, orchestrator, second_brain

    monkeypatch.setattr(second_brain, "_load_brain_module", lambda: None)
    monkeypatch.setattr(learning_engine, "_load_brain", lambda: None)
    # sem chamar o Ollama de verdade: os testes de vetores ligam de novo com um embed falso
    from app.config import settings

    monkeypatch.setattr(settings, "embeddings_enabled", False)

    entregaveis = tmp_path / "deliverables"
    monkeypatch.setattr(orchestrator, "DELIVERABLES_DIR", entregaveis)
    monkeypatch.setattr(antigravity_bridge, "DELIVERABLES_DIR", entregaveis)
    monkeypatch.setattr(main, "DELIVERABLES_DIR", entregaveis)
    yield
