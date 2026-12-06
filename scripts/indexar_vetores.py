"""Gera os vetores (busca por significado) de toda a memória de uma vez.

O MASTER AI também faz isso sozinho em segundo plano; este script é para a primeira vez
(ou depois de trocar EMBED_MODEL), com o progresso na tela. Precisa do Ollama ligado e do
modelo baixado (ollama pull bge-m3).

Uso: .venv\\Scripts\\python.exe scripts\\indexar_vetores.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    from sqlmodel import Session, SQLModel

    from app.config import settings
    from app.db import engine
    from app import vetores

    if not settings.embeddings_enabled:
        print("[vetores] EMBEDDINGS_ENABLED=false no .env; nada a fazer")
        return 0
    SQLModel.metadata.create_all(engine)
    t0 = time.time()
    total = 0
    with Session(engine) as s:
        while True:
            try:
                r = vetores.indexar_pendentes(s, limite=32)
            except vetores.EmbeddingIndisponivel as exc:
                print(f"[vetores] parei: {exc}")
                return 0
            total += r["indexados"]
            if r["indexados"]:
                print(f"[vetores] {total} feitos, faltam {r['faltam']} ({time.time() - t0:.0f}s)", flush=True)
            if not r.get("faltam"):
                break
        st = vetores.status(s)
    print(f"[vetores] pronto: {st['com_vetor']}/{st['itens']} itens com vetor ({settings.embed_model}) em {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
