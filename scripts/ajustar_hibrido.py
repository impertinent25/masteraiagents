"""Testa combinações dos ajustes da busca híbrida (palavras + significado) na sua memória.

Não usa o modelo de resposta, só o de embeddings (bge-m3) e a base local. Para cada
combinação mede, com as mesmas perguntas do avaliar_memoria.py:
  - nota certa: a nota esperada veio entre as 3 primeiras;
  - trecho: o texto esperado está no trecho que iria para o modelo.

Ajustes testados (os mesmos parâmetros de /knowledge/search):
  rrf_k           peso da posição na fusão (menor = o 1º lugar de cada lista pesa mais)
  limiar_hibrido  corta resultados com nota abaixo de limiar x a do melhor
  vetor_relativo  da lista por significado só entra o que tem similaridade >= isto x a do 1º
  peso_vetor      peso da lista por significado na fusão (palavras = 1)

Resultado: deliverables/ajuste_hibrido_<data>.md, ordenado do melhor para o pior.

Uso: .venv\\Scripts\\python.exe scripts\\ajustar_hibrido.py
"""
from __future__ import annotations

import itertools
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))

# v2.9: rrf_k e limiar quase não mudaram nada (06/12); o que pesa é quanto o significado entra.
GRADE = {
    "rrf_k": [30, 60],
    "limiar_hibrido": [0.35],
    "vetor_relativo": [0.75, 0.85],
    "peso_vetor": [0.25, 0.4, 0.55, 0.7, 1.0],
}


def medir(session, perguntas, **kw) -> dict:
    from app.memory import search_knowledge
    from avaliar_memoria import _confere

    out = {}
    for tipo in ("sua", "automática"):
        ps = [p for p in perguntas if p["tipo"] == tipo and not p.get("nao_sei")]
        nota = n_nota = trecho = 0
        falhas = []
        for p in ps:
            hits = search_knowledge(session, p["q"], limit=3, **kw)
            ok_nota = True
            if p.get("id"):
                n_nota += 1
                ok_nota = any(h["id"] == p["id"] for h in hits)
                nota += ok_nota
            ok = any(_confere(p["esperado"], h["snippet"]) for h in hits)
            trecho += ok
            if not ok or not ok_nota:
                falhas.append(f"{p['q'][:80]} -> {', '.join(h['title'][:40] for h in hits)}")
        out[tipo] = {"n": len(ps), "nota": nota / n_nota if n_nota else None, "trecho": trecho / len(ps) if ps else None,
                     "falhas": falhas}
    return out


def _pct(x):
    return "-" if x is None else f"{100 * x:.0f}%"


def main() -> int:
    from sqlmodel import Session, SQLModel

    from app import vetores
    from app.db import engine
    from avaliar_memoria import perguntas_automaticas, perguntas_suas

    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        st = vetores.status(s)
        if not st.get("com_vetor"):
            print("[ajuste] a memória ainda não tem vetores; rode scripts\\indexar_vetores.py antes")
            return 1
        perguntas = perguntas_automaticas(s) + perguntas_suas()
        print(f"[ajuste] {len(perguntas)} perguntas, {st['com_vetor']}/{st['itens']} itens com vetor", flush=True)

        t0 = time.time()
        linhas = [("só palavras", "-", "-", "-", medir(s, perguntas, modo="palavras"))]
        # aquece o cache das consultas (1 chamada ao bge-m3 por pergunta; depois é instantâneo)
        medir(s, perguntas, modo="hibrido")
        print(f"[ajuste] consultas no cache em {time.time() - t0:.0f}s", flush=True)
        for k, lim, rel, pv in itertools.product(*GRADE.values()):
            r = medir(s, perguntas, modo="hibrido", rrf_k=k, limiar_hibrido=lim, vetor_relativo=rel, peso_vetor=pv)
            linhas.append(("híbrido", k, lim, f"{rel} / peso {pv}", r))
            print(f"[ajuste] k={k:<3} limiar={lim:<4} rel={rel:<4} peso={pv:<4} suas: nota {_pct(r['sua']['nota'])} trecho {_pct(r['sua']['trecho'])}"
                  f" | automáticas: nota {_pct(r['automática']['nota'])} trecho {_pct(r['automática']['trecho'])}", flush=True)

    def chave(l):
        r = l[4]
        return tuple(-(x or 0) for x in (r["sua"]["trecho"], r["sua"]["nota"], r["automática"]["nota"], r["automática"]["trecho"]))

    linhas.sort(key=chave)
    ts = datetime.now().strftime("%Y-%m-%d_%H%M")
    md = [f"# Ajuste da busca híbrida — {ts}", "",
          f"{len(perguntas)} perguntas. Ordem: trecho certo nas suas perguntas, depois nota certa, depois as automáticas.", "",
          "| modo | rrf_k | limiar | vetor_relativo / peso_vetor | suas: nota | suas: trecho | automáticas: nota | automáticas: trecho |",
          "|---|---|---|---|---|---|---|---|"]
    for modo, k, lim, rel, r in linhas:
        md.append(f"| {modo} | {k} | {lim} | {rel} | {_pct(r['sua']['nota'])} | {_pct(r['sua']['trecho'])} | {_pct(r['automática']['nota'])} | {_pct(r['automática']['trecho'])} |")
    for titulo, l in (("só palavras", next(x for x in linhas if x[0] == "só palavras")), ("melhor híbrido", next(x for x in linhas if x[0] == "híbrido"))):
        md += ["", f"## Suas perguntas que falharam: {titulo} ({l[1]} / {l[2]} / {l[3]})", ""]
        md += [f"- {f}" for f in l[4]["sua"]["falhas"]] or ["- nenhuma"]
    saida = RAIZ / "deliverables" / f"ajuste_hibrido_{ts}.md"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text("\n".join(md) + "\n", encoding="utf-8")
    melhor = linhas[0]
    print(f"[ajuste] melhor: {melhor[0]} k={melhor[1]} limiar={melhor[2]} rel={melhor[3]} -> {saida.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
