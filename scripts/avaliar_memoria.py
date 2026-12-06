"""Mede a memória do MASTER AI: ele acha a nota certa e responde certo?

Dois modos:
  busca  (padrão, rápido, não usa o modelo): para cada pergunta, a busca traz a nota
         certa entre as 3 primeiras? A resposta esperada está no trecho que vai para o modelo?
  vivo   pergunta ao modelo de verdade (Ollama), pelo mesmo caminho do chat, sem gravar
         missão nem aprendizado, e confere se a resposta tem o que era esperado.

Perguntas:
  - automáticas: tiradas das notas do Claude e do Obsidian (uma frase com uma palavra rara;
    a palavra sai da pergunta e precisa voltar no trecho). Só no modo busca.
  - suas: avaliacao/perguntas.json (fica FORA do git, porque fala dos seus projetos).
    Formato: [{"q": "pergunta", "esperado": "texto que precisa aparecer"},
              {"q": "pergunta", "esperado": ["um texto", "ou outro"]},
              {"q": "pergunta sem resposta na memória", "nao_sei": true}]
    "id" (número da nota) é opcional e conta para "nota certa no top 3".

Resultado: deliverables/avaliacao_<data>.md e uma linha nova em avaliacao/historico.csv.

Uso (na pasta do projeto):
  .venv\\Scripts\\python.exe scripts\\avaliar_memoria.py                 (busca)
  .venv\\Scripts\\python.exe scripts\\avaliar_memoria.py --modo vivo     (com o Ollama)
  .venv\\Scripts\\python.exe scripts\\avaliar_memoria.py --modo ambos
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import csv
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

PASTA = RAIZ / "avaliacao"
PERGUNTAS = PASTA / "perguntas.json"
HISTORICO = PASTA / "historico.csv"
SAIDA = RAIZ / "deliverables"

PALAVRAS_COMUNS = set("""para pelo pela como mais menos quando onde porque entre sobre desde ainda agora antes depois cada
todo toda todos todas ficou ficam fica foram sendo isso esse essa este esta aquele muito outra outro outros outras mesma
mesmo nosso nossa seus suas projeto stack claude hagy obsidian master nota notas""".split())
NAO_SEI = ("não sei", "nao sei", "não encontrei", "nao encontrei", "não encontrou", "nao encontrou", "não sabe", "não tenho essa informação",
           "não tenho informaç", "não tenho dados", "não há informaç", "não está documentad", "não consta",
           "não possuo", "não está nas")


def _confere(esperado, resposta: str) -> bool:
    """esperado: texto ou lista de textos aceitos (basta um)."""
    opcoes = esperado if isinstance(esperado, list) else [esperado]
    return any(_norm(o) in _norm(resposta) for o in opcoes)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _palavras(t: str) -> list[str]:
    return re.findall(r"[a-zà-ú0-9][a-zà-ú0-9_.-]*[a-zà-ú0-9]", t.lower())


def perguntas_automaticas(session) -> list[dict]:
    from sqlalchemy import text

    from app.memory import _trecho_sem_cabecalho

    itens = session.connection().execute(text("SELECT id, source_type, content FROM knowledgeitem")).fetchall()
    freq = collections.Counter()
    for _, _, c in itens:
        freq.update(set(_palavras(c)))
    saida = []
    for iid, fonte, content in itens:
        if fonte not in ("claude_session", "obsidian_hagy"):
            continue
        corpo = _trecho_sem_cabecalho(content, 60000)
        links = set(_palavras(" ".join(re.findall(r"\[\[([^\]]+)\]\]", corpo))))
        frases = [f.strip() for f in re.split(r"(?<=[.!?;:])\s+", corpo) if 60 <= len(f.strip()) <= 400]
        usadas = 0
        for f in frases:
            cand = [w for w in _palavras(f) if len(w) >= 5 and w not in PALAVRAS_COMUNS and freq[w] <= 2
                    and w not in links and not w.replace(".", "").isdigit()]
            if not cand:
                continue
            alvo = max(cand, key=len)
            q = " ".join(re.sub(re.escape(alvo), " ", f, flags=re.I).split()[:30])
            saida.append({"q": q, "esperado": alvo, "id": iid, "tipo": "automática"})
            usadas += 1
            if usadas == 2:
                break
    return saida


def perguntas_suas() -> list[dict]:
    if not PERGUNTAS.exists():
        return []
    dados = json.loads(PERGUNTAS.read_text(encoding="utf-8"))
    return [dict(p, tipo="sua") for p in dados]


def avaliar_busca(session, perguntas: list[dict], modo: str = "auto") -> dict:
    from app.memory import search_knowledge

    res = collections.defaultdict(lambda: {"n": 0, "nota": 0, "n_nota": 0, "trecho": 0})
    falhas = []
    for p in perguntas:
        if p.get("nao_sei"):
            continue
        hits = search_knowledge(session, p["q"], limit=3, modo=modo)
        r = res[p["tipo"]]
        r["n"] += 1
        if p.get("id"):
            r["n_nota"] += 1
            r["nota"] += any(h["id"] == p["id"] for h in hits)
        ok = any(_confere(p["esperado"], h["snippet"]) for h in hits)
        r["trecho"] += ok
        if not ok:
            falhas.append({"tipo": p["tipo"], "pergunta": p["q"][:120], "esperado": " ou ".join(p["esperado"]) if isinstance(p["esperado"], list) else p["esperado"],
                           "trouxe": [h["title"][:60] for h in hits]})
    return {"por_tipo": dict(res), "falhas": falhas}


def avaliar_vivo(session, perguntas: list[dict], modelo: str | None) -> dict:
    from app.orchestrator import responder_sem_registrar

    linhas = []
    for p in perguntas:
        r = asyncio.run(responder_sem_registrar(session, p["q"], ollama_model=modelo))
        resp = r["resposta"]
        if p.get("nao_sei"):
            ok = any(x in _norm(resp) for x in map(_norm, NAO_SEI)) and not r["fontes"]
        else:
            ok = _confere(p["esperado"], resp)
        esperado = p.get("esperado")
        linhas.append({"pergunta": p["q"], "esperado": "não sei" if p.get("nao_sei") else (" ou ".join(esperado) if isinstance(esperado, list) else esperado),
                       "ok": ok, "modo": r["modo"], "squad": r["squad"], "segundos": round(r["duracao_ms"] / 1000, 1),
                       "resposta": resp[:300]})
        print(f"  {'OK   ' if ok else 'FALHA'} {r['duracao_ms'] / 1000:5.1f}s  {p['q'][:70]}")
    return {"linhas": linhas}


def _pct(a: int, b: int) -> str:
    return f"{a / b:.0%}" if b else "—"


def main() -> int:
    ap = argparse.ArgumentParser(description="Mede a memória do MASTER AI")
    ap.add_argument("--modo", choices=["busca", "vivo", "ambos"], default="busca")
    ap.add_argument("--modelo", default=None, help="modelo do Ollama no modo vivo (padrão: o do .env)")
    args = ap.parse_args()

    from sqlmodel import Session, SQLModel

    from app.config import settings
    from app.db import engine

    SQLModel.metadata.create_all(engine)  # banco de antes da v2.8 ganha a tabela de vetores (vazia)

    agora = datetime.now()
    md = [f"# Avaliação da memória do MASTER AI — {agora:%d/%m/%Y %H:%M}", ""]
    hist = {"data": f"{agora:%Y-%m-%d %H:%M}", "modelo": args.modelo or settings.ollama_model}
    suas = perguntas_suas()
    if not suas:
        print(f"[aviso] sem {PERGUNTAS.relative_to(RAIZ)}: só as perguntas automáticas (modo busca).")

    with Session(engine) as s:
        if args.modo in ("busca", "ambos"):
            from app import vetores

            todas = perguntas_automaticas(s) + suas
            vet = vetores.status(s)
            modos = ["palavras"] + (["auto"] if vet["ligado"] and vet["com_vetor"] else [])
            nomes = {"palavras": "só palavras", "auto": f"palavras + significado ({vet['modelo']})"}
            md += ["## Busca (sem o modelo)", "",
                   f"Vetores: {vet['com_vetor']}/{vet['itens']} itens ({vet['modelo']}, {'ligado' if vet['ligado'] else 'desligado'})", "",
                   "| Busca | Perguntas | Quantas | Nota certa no top 3 | Resposta no trecho |", "|---|---|---|---|---|"]
            falhas_md = []
            for modo in modos:
                b = avaliar_busca(s, todas, modo=modo)
                for tipo, r in b["por_tipo"].items():
                    md.append(f"| {nomes[modo]} | {tipo} | {r['n']} | {_pct(r['nota'], r['n_nota'])} | {_pct(r['trecho'], r['n'])} |")
                    hist[f"busca_{'auto' if tipo == 'automática' else 'suas'}"] = _pct(r["trecho"], r["n"])
                    print(f"[busca {modo:8s}] {tipo:10s} {r['n']:4d} perguntas | nota certa {_pct(r['nota'], r['n_nota'])} | resposta no trecho {_pct(r['trecho'], r['n'])}")
                if b["falhas"]:
                    falhas_md += ["", f"Falhas ({nomes[modo]}):", ""] + [
                        f"- ({f['tipo']}) {f['pergunta']} → esperado `{f['esperado']}`; trouxe: {'; '.join(f['trouxe'])}" for f in b["falhas"]]
            md += falhas_md + [""]
        if args.modo in ("vivo", "ambos"):
            if not suas:
                print("[vivo] precisa de avaliacao/perguntas.json")
            else:
                print(f"[vivo] {len(suas)} perguntas com {hist['modelo']}...")
                v = avaliar_vivo(s, suas, args.modelo)
                ok = sum(l["ok"] for l in v["linhas"])
                reais = [l for l in v["linhas"] if l["modo"] == "ollama"]
                tempo = sum(l["segundos"] for l in reais) / len(reais) if reais else 0
                md += [f"## Ao vivo ({hist['modelo']})", "", f"Certas: **{ok}/{len(v['linhas'])}** · tempo médio {tempo:.1f} s", "",
                       "| | Pergunta | Esperado | Resposta | s |", "|---|---|---|---|---|"]
                for l in v["linhas"]:
                    resp = l["resposta"].replace("|", "/").replace("\n", " ")[:160]
                    md.append(f"| {'✅' if l['ok'] else '❌'} | {l['pergunta'][:70]} | {l['esperado']} | {resp} | {l['segundos']} |")
                sem_modelo = len(v["linhas"]) - len(reais)
                if sem_modelo:
                    aviso = (f"⚠️ {sem_modelo} de {len(v['linhas'])} respostas NÃO vieram do modelo "
                             "(Ollama desligado, modelo não baixado ou tempo esgotado). Essas contam como falha.")
                    md.insert(md.index(f"## Ao vivo ({hist['modelo']})") + 2, aviso + "\n")
                    print("[vivo] " + aviso)
                hist["vivo"] = f"{ok}/{len(v['linhas'])}" + (f" ({sem_modelo} sem modelo)" if sem_modelo else "")
                hist["vivo_seg"] = f"{tempo:.1f}"
                print(f"[vivo] certas {ok}/{len(v['linhas'])} | tempo médio {tempo:.1f}s")

    SAIDA.mkdir(exist_ok=True)
    rel = SAIDA / f"avaliacao_{agora:%Y%m%d_%H%M%S}.md"
    rel.write_text("\n".join(md) + "\n", encoding="utf-8")
    PASTA.mkdir(exist_ok=True)
    campos = ["data", "modelo", "busca_auto", "busca_suas", "vivo", "vivo_seg"]
    novo = not HISTORICO.exists()
    with HISTORICO.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        if novo:
            w.writeheader()
        w.writerow({k: hist.get(k, "") for k in campos})
    print(f"[relatório] {rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
