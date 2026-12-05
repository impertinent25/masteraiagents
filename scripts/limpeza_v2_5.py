"""Limpeza do banco para a v2.5 do MASTER AI (rodar com o servidor PARADO).

1. Faz backup do master_ai.db em backups/ antes de mexer em qualquer coisa.
2. Apaga as missões de teste "Testar evento SSE na simbiose" (vazaram dos testes antigos).
3. Apaga o "aprendizado" de missões de teste (ex.: #47 e #48, a pergunta da capital).
4. Remove aprendizados duplicados da mesma missão (fica só o mais novo).
5. Aprendizados automáticos antigos deixam de ser "validados": voltam a valer só para o
   próprio squad até uma revisão cruzada aprovar (handoff concluído pelo Claude continua validado).

Uso: .venv\\Scripts\\python.exe scripts\\limpeza_v2_5.py
"""
from __future__ import annotations

import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "master_ai.db"
TESTE_RE = re.compile(r"^\s*(teste|testar|test)\b", re.IGNORECASE)
MISSOES_DE_TESTE = ("Testar evento SSE na simbiose",)


def main() -> int:
    if not BANCO.exists():
        print(f"Banco não encontrado: {BANCO}")
        return 1

    pasta = RAIZ / "backups"
    pasta.mkdir(exist_ok=True)
    destino = pasta / f"master_ai_antes_v2_5_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(BANCO) as origem, sqlite3.connect(destino) as copia:
        origem.backup(copia)  # inclui o que estava no -wal
    print(f"[backup] {destino}")

    c = sqlite3.connect(BANCO)
    c.execute("PRAGMA busy_timeout=5000")
    cur = c.cursor()

    # 2. missões de teste vazadas
    ids = [r[0] for r in cur.execute(
        f"SELECT id FROM mission WHERE objective IN ({','.join('?' * len(MISSOES_DE_TESTE))})", MISSOES_DE_TESTE)]
    for mid in ids:
        for tab in ("missionstep", "auditevent", "episodicmemory"):
            cur.execute(f"DELETE FROM {tab} WHERE mission_id = ?", (mid,))
        cur.execute("UPDATE mission SET depends_on_id = NULL WHERE depends_on_id = ?", (mid,))
        cur.execute("DELETE FROM mission WHERE id = ?", (mid,))
    print(f"[missões de teste] apagadas: {len(ids)} {ids}")

    def apagar_item(item_id: int) -> None:
        cur.execute("DELETE FROM knowledge_fts WHERE item_id = ?", (item_id,))
        cur.execute("DELETE FROM knowledgeitem WHERE id = ?", (item_id,))

    # 3. aprendizado de missões de teste
    apagados_teste = 0
    for mid, obj in cur.execute("SELECT id, objective FROM mission").fetchall():
        if not TESTE_RE.match(obj or ""):
            continue
        prefixo = f"Aprendizado Missão #{mid}:%"
        for (iid,) in cur.execute(
            "SELECT id FROM knowledgeitem WHERE source_type = 'mission_learning' AND title LIKE ?", (prefixo,)).fetchall():
            apagar_item(iid)
            apagados_teste += 1
        cur.execute("DELETE FROM learnedinsight WHERE title LIKE ?", (prefixo,))
    print(f"[aprendizado de testes] itens apagados: {apagados_teste}")

    # 4. duplicados da mesma missão
    dup = 0
    grupos: dict[str, list[int]] = {}
    for iid, title in cur.execute(
            "SELECT id, title FROM knowledgeitem WHERE source_type = 'mission_learning' ORDER BY id").fetchall():
        m = re.match(r"Aprendizado Missão #(\d+):", title or "")
        if m:
            grupos.setdefault(m.group(1), []).append(iid)
    for mid, lista in grupos.items():
        for iid in lista[:-1]:
            apagar_item(iid)
            dup += 1
    ins_dup = 0
    ins_grupos: dict[str, list[int]] = {}
    for iid, title in cur.execute("SELECT id, title FROM learnedinsight ORDER BY id").fetchall():
        m = re.match(r"Aprendizado Missão #(\d+):", title or "")
        if m:
            ins_grupos.setdefault(m.group(1), []).append(iid)
    for lista in ins_grupos.values():
        for iid in lista[:-1]:
            cur.execute("DELETE FROM learnedinsight WHERE id = ?", (iid,))
            ins_dup += 1
    print(f"[duplicados] conhecimento: {dup} | insights: {ins_dup}")

    # 5. aprendizado automático deixa de ser validado (exceto handoff concluído)
    cur.execute(
        "UPDATE knowledgeitem SET validated = 0, scope = 'squad', confidence = 0.6 "
        "WHERE source_type = 'mission_learning' AND tags NOT LIKE '%handoff_completion%'")
    print(f"[revalidação] aprendizados automáticos marcados como não validados: {cur.rowcount}")

    c.commit()
    restantes = cur.execute("SELECT COUNT(*) FROM mission").fetchone()[0]
    ml = cur.execute("SELECT COUNT(*) FROM knowledgeitem WHERE source_type='mission_learning'").fetchone()[0]
    c.close()
    print(f"[ok] missões restantes: {restantes} | aprendizados de missão: {ml}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
