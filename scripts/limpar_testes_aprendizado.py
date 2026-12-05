"""Remove as sobras dos testes de aprendizado de 05/12 (rodar com o servidor PARADO).

1. Backup do master_ai.db em backups/.
2. Notas de teste do Obsidian (as que têm as palavras-código) saem do cofre e vão para
   backups/teste_aprendizado_<data>/, com o mesmo caminho. As notas do Claude em
   "C04 Claude Obsidian/" que registram o resultado do teste ficam.
3. Missões de teste (objetivo com as palavras-código) saem do banco, com passos, eventos,
   memória e aprendizado.
Os itens dessas notas saem da memória sozinhos na próxima sincronização (v2.6 remove
nota apagada), e o índice do Segundo Cérebro é refeito junto.

Uso: .venv\\Scripts\\python.exe scripts\\limpar_testes_aprendizado.py
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "master_ai.db"
CODIGOS = ("ZEBRA-QUARTZO-7731", "TUCANO-BASALTO-4482", "LONTRA-GRANITO-5519")
MANTER = ("C04 Claude Obsidian/",)


def _cofre() -> Path:
    sys.path.insert(0, str(RAIZ))
    try:
        from app.claude_sync import vault_dir

        return vault_dir()
    except Exception:
        v = os.environ.get("SEGUNDO_CEREBRO_VAULT")
        return Path(v) if v else Path.home() / "Documents" / "SegundoCerebro"


def main() -> int:
    agora = f"{datetime.now():%Y%m%d_%H%M%S}"
    pasta = RAIZ / "backups"
    pasta.mkdir(exist_ok=True)

    # 1. backup do banco
    if BANCO.exists():
        destino = pasta / f"master_ai_antes_limpeza_testes_{agora}.db"
        with sqlite3.connect(BANCO) as origem, sqlite3.connect(destino) as copia:
            origem.backup(copia)
        print(f"[backup] {destino}")

    # 2. notas de teste do cofre
    cofre = _cofre()
    movidas = 0
    if cofre.is_dir():
        guarda = pasta / f"teste_aprendizado_{agora}"
        for p in cofre.rglob("*.md"):
            rel = p.relative_to(cofre).as_posix()
            if rel.startswith((".obsidian/", "00_INDICE/")) or rel.startswith(MANTER):
                continue
            try:
                texto = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(c in texto for c in CODIGOS):
                alvo = guarda / rel
                alvo.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(alvo))
                movidas += 1
                print(f"[nota de teste] {rel} -> {alvo}")
    else:
        print(f"[aviso] cofre não encontrado: {cofre}")
    print(f"[notas de teste] movidas para backups: {movidas}")

    # 3. missões de teste
    if not BANCO.exists():
        print("[aviso] banco não encontrado")
        return 0
    c = sqlite3.connect(BANCO)
    c.execute("PRAGMA busy_timeout=5000")
    cur = c.cursor()
    cond = " OR ".join("objective LIKE ?" for _ in CODIGOS)
    ids = [r[0] for r in cur.execute(f"SELECT id FROM mission WHERE {cond}", [f"%{x}%" for x in CODIGOS])]
    for mid in ids:
        for tab in ("missionstep", "auditevent", "episodicmemory"):
            cur.execute(f"DELETE FROM {tab} WHERE mission_id = ?", (mid,))
        prefixo = f"Aprendizado Missão #{mid}:%"
        for (iid,) in cur.execute(
                "SELECT id FROM knowledgeitem WHERE source_type = 'mission_learning' AND title LIKE ?", (prefixo,)).fetchall():
            cur.execute("DELETE FROM knowledge_fts WHERE item_id = ?", (iid,))
            cur.execute("DELETE FROM knowledgeitem WHERE id = ?", (iid,))
        cur.execute("DELETE FROM learnedinsight WHERE title LIKE ?", (prefixo,))
        cur.execute("UPDATE mission SET depends_on_id = NULL WHERE depends_on_id = ?", (mid,))
        cur.execute("DELETE FROM mission WHERE id = ?", (mid,))
    c.commit()
    c.close()
    print(f"[missões de teste] apagadas: {len(ids)} {ids}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
