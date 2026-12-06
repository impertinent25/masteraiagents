"""Faz o MASTER AI reler todas as notas do Obsidian na próxima sincronização (rodar com o
servidor PARADO). Usado na v2.6.1 para aplicar os rótulos novos de origem ("notas do Hagy"
só nas pastas A00-A05) e tirar da memória os arquivos de instrução para IA (CLAUDE.md).

Não apaga nada: só zera a data de leitura guardada de cada nota. Na próxima passada a
sincronização atualiza cada item no mesmo lugar (mesmo id, mesmas citações [Fonte #id]).

Uso: .venv\\Scripts\\python.exe scripts\\reprocessar_obsidian.py
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "master_ai.db"


def main() -> int:
    if not BANCO.exists():
        print("[aviso] banco não encontrado; nada a fazer")
        return 0
    pasta = RAIZ / "backups"
    pasta.mkdir(exist_ok=True)
    destino = pasta / f"master_ai_antes_reprocessar_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(BANCO) as origem, sqlite3.connect(destino) as copia:
        origem.backup(copia)
    print(f"[backup] {destino}")
    c = sqlite3.connect(BANCO)
    c.execute("PRAGMA busy_timeout=5000")
    n = c.execute("UPDATE claudesyncednote SET mtime = 0 WHERE knowledge_item_id IS NOT NULL").rowcount
    c.commit()
    c.close()
    print(f"[reprocessar] {n} notas serão relidas na próxima sincronização")
    return 0


if __name__ == "__main__":
    sys.exit(main())
