"""v2.6.1: testes não sujam o cofre e o script recolhe o que já tinha sido gravado."""
import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _script():
    spec = importlib.util.spec_from_file_location("limpar", RAIZ / "scripts" / "limpar_notas_de_teste_no_cofre.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_missao_concluida_nos_testes_nao_vai_para_o_cofre(monkeypatch):
    # conftest.py troca o brain.py por "não instalado": o registro no cofre não acontece
    from app.second_brain import log_mission_to_second_brain, search_second_brain

    assert log_mission_to_second_brain("Missão #1: Liste 3 tipos de microfone", "agents", "x", "y") is None
    assert search_second_brain("qualquer coisa") == ""


def test_script_move_so_notas_de_teste(tmp_path):
    cofre, backups = tmp_path / "cofre", tmp_path / "backups"
    teste = [
        "B03 Resources/2026-12-05_master-ai-mvp_Missão_1_Liste_3_tipos_de_microfone_4.md",
        "B03 Resources/2026-12-05_master-ai-mvp_Missão_1_Quero_um_plano_para_estudar_acústica.md",
        "C04 Claude Obsidian/03 Logs e Memoria/2026-12-04_master-ai-mvp_Missão_25_Testar_evento_SSE_na_simbiose.md",
    ]
    reais = [
        "B03 Resources/2026-12-04_master-ai-mvp_Missão_43_quero_ajuda_vamos_pensarm_em_desenvolver_um_aplica.md",
        "B03 Resources/2026-12-05_master-ai-mvp_Missão_48_Teste_do_Núcleo_responda_em_uma_frase_curta_qual_é.md",
        "A00 Inbox/microfones que quero comprar.md",
    ]
    for rel in teste + reais:
        p = cofre / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# nota\n\nconteúdo", encoding="utf-8")
    assert _script().main(cofre, backups) == 3
    for rel in teste:
        assert not (cofre / rel).exists()
    for rel in reais:
        assert (cofre / rel).exists()
    movidas = sorted(p.relative_to(backups).as_posix().split("/", 1)[1] for p in backups.rglob("*.md"))
    assert movidas == sorted(teste)
