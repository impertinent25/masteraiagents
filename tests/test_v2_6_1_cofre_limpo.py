"""v2.6.1: testes não sujam o cofre do Obsidian."""


def test_missao_concluida_nos_testes_nao_vai_para_o_cofre(monkeypatch):
    # conftest.py troca o brain.py por "não instalado": o registro no cofre não acontece
    from app.second_brain import log_mission_to_second_brain, search_second_brain

    assert log_mission_to_second_brain("Missão #1: Liste 3 tipos de microfone", "agents", "x", "y") is None
    assert search_second_brain("qualquer coisa") == ""
