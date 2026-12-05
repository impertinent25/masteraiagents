"""Enche a base de conhecimento de uma instalação nova com artigos científicos.

Uma instalação nova começa com a memória vazia (o banco master_ai.db não vai no git, porque
guarda as conversas e notas de quem usa). Este script pede ao MASTER AI, que precisa estar
ligado em http://127.0.0.1:8000, para buscar artigos no arXiv e no OpenAlex para cada um
dos 12 squads, usando os planos de pesquisa do próprio projeto.

Uso (na pasta do projeto, com o servidor ligado):
    .venv\\Scripts\\python.exe scripts\\popular_conhecimento.py            (1 rodada, até 20 artigos por squad)
    .venv\\Scripts\\python.exe scripts\\popular_conhecimento.py --rodadas 3
"""
from __future__ import annotations

import argparse
import sys
import time

import httpx

BASE = "http://127.0.0.1:8000"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rodadas", type=int, default=1, help="quantas vezes buscar para cada squad (padrão 1)")
    ap.add_argument("--por-fonte", type=int, default=10, help="artigos por fonte em cada busca (1 a 10)")
    args = ap.parse_args()

    with httpx.Client(base_url=BASE, timeout=120, trust_env=False) as c:
        try:
            squads = c.get("/squads").json()
        except httpx.HTTPError:
            print(f"O MASTER AI não respondeu em {BASE}. Ligue com iniciar_master_ai.bat e rode de novo.")
            return 1
        ids = [s["id"] if isinstance(s, dict) else s for s in (squads.get("squads", squads) if isinstance(squads, dict) else squads)]
        total = 0
        for rodada in range(1, args.rodadas + 1):
            for sid in ids:
                try:
                    r = c.post("/research/discover", json={
                        "squad_id": sid, "source": "both", "max_results": max(1, min(10, args.por_fonte)), "ingest": True,
                    }).json()
                except httpx.HTTPError as exc:
                    print(f"[{sid}] erro: {exc}")
                    continue
                aceitos = r.get("accepted", 0)
                total += aceitos
                erros = "; ".join(r.get("errors", []))
                print(f"[rodada {rodada}] {sid}: {aceitos} novos, {r.get('skipped_duplicates', 0)} repetidos" + (f" | {erros}" if erros else ""))
                time.sleep(1)  # educado com as APIs públicas
        print(f"Pronto: {total} artigos novos na base.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
