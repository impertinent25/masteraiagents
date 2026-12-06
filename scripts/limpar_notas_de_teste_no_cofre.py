"""Tira do Obsidian as notas de missão que os TESTES automáticos gravaram no cofre de verdade.

Até a v2.6, cada vez que a suíte de testes rodava no PC, missões falsas eram registradas no
Segundo Cérebro (ex.: "Missão_1_Liste_3_tipos_de_microfone_2.md", "_3", "_4"). A v2.6.1
isola os testes (tests/conftest.py); este script recolhe o que já tinha sido gravado.

As notas são MOVIDAS para backups/notas_de_teste_<data>/ (mesmo caminho), nada é apagado.
Só pega nota de missão cujo objetivo é um dos objetivos usados nos testes.

Uso: .venv\\Scripts\\python.exe scripts\\limpar_notas_de_teste_no_cofre.py
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# objetivos das missões criadas pelos testes (tests/test_phase2/3/5/6 e test_v24_respostas)
OBJETIVOS_DE_TESTE = (
    "Liste_3_tipos_de_microfone",
    "Quero_um_plano_para_estudar_acústica",
    "Aplicar_ReAct_com_seguranca",
    "Definir_requisitos_de_arquitetura_RAG",
    "Implementar_pipeline_RAG_com_base_nos_requisitos",
    "Executar_deploy_em_producao_no_cluster",
    "Testar_execucao_autonoma_em_fila",
    "Testar_evento_SSE_na_simbiose",
)
PADRAO = re.compile(
    r"_Missão_\d+_(" + "|".join(re.escape(o) for o in OBJETIVOS_DE_TESTE) + r")(_\d+)?\.md$"
)


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def _cofre() -> Path:
    sys.path.insert(0, str(RAIZ))
    from app.claude_sync import vault_dir

    return vault_dir()


def _reindexar(cofre: Path) -> None:
    script = Path.home() / ".segundo-cerebro" / "brain.py"
    if not script.exists():
        return
    try:
        spec = importlib.util.spec_from_file_location("segundo_cerebro_brain", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if Path(getattr(mod, "VAULT_DIR", cofre)).resolve() == cofre.resolve():
            print(f"[índice do Segundo Cérebro] {mod.index_vault()} notas reindexadas")
    except Exception as exc:  # o índice se refaz sozinho na próxima nota registrada
        print(f"[aviso] não reindexei o Segundo Cérebro: {exc}")


def main(cofre: Path | None = None, backups: Path | None = None) -> int:
    cofre = cofre or _cofre()
    if not cofre.is_dir():
        print(f"[aviso] cofre não encontrado: {cofre}")
        return 0
    guarda = (backups or RAIZ / "backups") / f"notas_de_teste_{datetime.now():%Y%m%d_%H%M%S}"
    movidas = 0
    for p in sorted(cofre.rglob("*.md")):
        rel = p.relative_to(cofre).as_posix()
        if rel.startswith((".obsidian/", "00_INDICE/")):
            continue
        if PADRAO.search(_nfc(p.name)):
            alvo = guarda / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(alvo))
            movidas += 1
            print(f"[nota de teste] {rel}")
    print(f"[notas de teste] movidas para {guarda if movidas else 'backups/'}: {movidas}")
    if movidas:
        _reindexar(cofre)
    return movidas


if __name__ == "__main__":
    main()
    sys.exit(0)
