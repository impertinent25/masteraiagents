"""Busca por significado (v2.8): vetores (embeddings) locais pelo Ollama, guardados no SQLite.

A busca por palavras (FTS5) não acha a nota quando a pergunta usa outras palavras
("placa de vídeo" não acha "RX 580"). Aqui cada item da memória vira um vetor pelo modelo
de embeddings do Ollama (padrão bge-m3, multilíngue) e a pergunta também; os mais
parecidos entram na busca junto com os achados por palavra (memory.search_knowledge).

Tudo é opcional e cai para "só palavras" sem erro: Ollama desligado, modelo não baixado,
EMBEDDINGS_ENABLED=false ou memória ainda não indexada.

v2.9: um vetor por PEDAÇO do item (janelas de ~700 caracteres, o tamanho do trecho que vai
para o modelo), não um por item. Com um vetor só, numa nota longa o "RX 580" se perdia no
meio do resto e "placa de vídeo" não achava a nota. A nota do item é a do melhor pedaço, e
o começo desse pedaço guia o trecho mostrado (memory.trecho_relevante).
"""
from __future__ import annotations

import hashlib
import struct
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy import Column, LargeBinary, text
from sqlmodel import Field, Session, SQLModel, select

from .config import ollama_url, settings

TEXTO_MAX = 1500  # (v2.8) caracteres do item que viravam o vetor único; mantido por compatibilidade
PARTE_CHARS = 700  # tamanho de cada pedaço (igual ao trecho que vai para o modelo)
PARTE_SOBRA = 150  # sobreposição entre pedaços vizinhos, para uma frase não ficar cortada nos dois
MAX_PARTES = 60  # por item (~40 mil caracteres); o resto do item fica só na busca por palavras
LOTE_PARTES = 64  # pedaços por chamada ao Ollama
VERSAO_PARTES = "partes-v1"


class KnowledgeVector(SQLModel, table=True):
    item_id: int = Field(primary_key=True)
    modelo: str
    dim: int
    texto_hash: str
    vetor: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    atualizado_em: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class KnowledgeVectorParte(SQLModel, table=True):
    """Um vetor por pedaço do item. inicio/fim contam no corpo sem cabeçalho (memory._trecho_sem_cabecalho)."""

    item_id: int = Field(primary_key=True)
    parte: int = Field(primary_key=True)
    inicio: int
    fim: int
    modelo: str
    vetor: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class EmbeddingIndisponivel(RuntimeError):
    pass


# ----------------------------------------------------------------------------- vetor
def _normalizar(v: list[float]) -> list[float]:
    n = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / n for x in v]


def _empacotar(v: list[float]) -> bytes:
    return struct.pack(f"<{len(v)}f", *v)


def _desempacotar(b: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(b) // 4}f", b))


def texto_do_item(title: str, content: str) -> str:
    from .memory import _trecho_sem_cabecalho

    corpo = _trecho_sem_cabecalho(content or "", TEXTO_MAX)
    return f"{title}\n{corpo}"[:TEXTO_MAX]


def partes_do_item(title: str, content: str) -> list[tuple[int, int, str]]:
    """[(inicio, fim, texto)]: janelas do corpo, cada uma com o título na frente (dá contexto ao pedaço)."""
    from .memory import _trecho_sem_cabecalho

    corpo = _trecho_sem_cabecalho(content or "", 60000)
    titulo = (title or "").strip()
    if not corpo:
        return [(0, 0, titulo)]
    partes = []
    i = 0
    while i < len(corpo) and len(partes) < MAX_PARTES:
        j = min(len(corpo), i + PARTE_CHARS)
        if j < len(corpo):  # termina numa fronteira de palavra
            esp = corpo.rfind(" ", i + PARTE_CHARS // 2, j)
            j = esp if esp > 0 else j
        partes.append((i, j, f"{titulo}\n{corpo[i:j].strip()}"))
        if j >= len(corpo):
            break
        prox = max(i + 1, j - PARTE_SOBRA)
        esp = corpo.find(" ", prox, j)
        i = esp + 1 if esp >= 0 else prox
    return partes


def hash_do_item(title: str, content: str) -> str:
    from .memory import _trecho_sem_cabecalho

    return _hash(f"{VERSAO_PARTES}|{title}\n{_trecho_sem_cabecalho(content or '', 60000)}")


def _hash(texto: str) -> str:
    return hashlib.sha1(f"{settings.embed_model}|{texto}".encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- Ollama
def _corpo_embed(textos: list[str]) -> dict:
    corpo = {"model": settings.embed_model, "input": textos, "truncate": True}
    if settings.embed_num_gpu is not None:
        corpo["options"] = {"num_gpu": int(settings.embed_num_gpu)}
    if settings.embed_keep_alive:
        corpo["keep_alive"] = settings.embed_keep_alive
    return corpo


def embed(textos: list[str], timeout: float = 120.0) -> list[list[float]]:
    """Vetores normalizados para os textos, pelo /api/embed do Ollama."""
    if not textos:
        return []
    url = ollama_url() + "/api/embed"
    try:
        r = httpx.post(
            url,
            json=_corpo_embed(textos),
            timeout=httpx.Timeout(timeout, connect=3.0),
            trust_env=False,
        )
    except httpx.HTTPError as exc:
        raise EmbeddingIndisponivel(f"Ollama não respondeu ({type(exc).__name__})") from exc
    if r.status_code == 404:
        raise EmbeddingIndisponivel(f"modelo {settings.embed_model} não está no Ollama (rode: ollama pull {settings.embed_model})")
    if r.status_code >= 400:
        raise EmbeddingIndisponivel(f"Ollama respondeu {r.status_code}: {r.text[:200]}")
    vetores = r.json().get("embeddings") or []
    if len(vetores) != len(textos):
        raise EmbeddingIndisponivel("resposta de embeddings incompleta")
    return [_normalizar(v) for v in vetores]


_cache_consultas: "OrderedDict[str, list[float]]" = OrderedDict()
_cache_lock = threading.Lock()


def vetor_da_consulta(consulta: str) -> list[float]:
    chave = f"{settings.embed_model}|{consulta}"
    with _cache_lock:
        if chave in _cache_consultas:
            _cache_consultas.move_to_end(chave)
            return _cache_consultas[chave]
    v = embed([consulta], timeout=settings.embed_timeout_seconds)[0]
    with _cache_lock:
        _cache_consultas[chave] = v
        while len(_cache_consultas) > 256:
            _cache_consultas.popitem(last=False)
    return v


# ----------------------------------------------------------------------------- índice
_versao = 0  # sobe a cada gravação de vetor; invalida a matriz em memória
_matriz: dict = {"chave": None, "ids": [], "dados": None}
_matriz_lock = threading.Lock()


def _tocar():
    global _versao
    _versao += 1


def indexar_pendentes(session: Session, limite: int = 32) -> dict:
    """Gera os vetores dos pedaços de até `limite` itens novos ou com texto mudado
    (no máximo ~LOTE_PARTES pedaços por vez). Tira vetores de itens que não existem mais."""
    from .memory import KnowledgeItem

    if not settings.embeddings_enabled:
        return {"indexados": 0, "faltam": 0, "desligado": True}
    conn = session.connection()
    orfaos = conn.execute(text(
        "DELETE FROM knowledgevector WHERE item_id NOT IN (SELECT id FROM knowledgeitem)"
    )).rowcount
    conn.execute(text("DELETE FROM knowledgevectorparte WHERE item_id NOT IN (SELECT id FROM knowledgeitem)"))
    existentes = {r[0]: (r[1], r[2]) for r in conn.execute(text("SELECT item_id, texto_hash, modelo FROM knowledgevector"))}
    pendentes = []
    for it in session.exec(select(KnowledgeItem.id, KnowledgeItem.title, KnowledgeItem.content)).all():
        h = hash_do_item(it[1], it[2])
        atual = existentes.get(it[0])
        if not atual or atual[0] != h or atual[1] != settings.embed_model:
            pendentes.append((it[0], it[1], it[2], h))
    if orfaos:
        session.commit()
        _tocar()
    if not pendentes:
        return {"indexados": 0, "faltam": 0, "orfaos_removidos": orfaos}
    lote, textos = [], []
    for iid, titulo, conteudo, h in pendentes[:limite]:
        partes = partes_do_item(titulo, conteudo)
        if lote and len(textos) + len(partes) > LOTE_PARTES:
            break
        lote.append((iid, h, partes))
        textos.extend(t for _, _, t in partes)
    vetores = embed(textos)
    pos = 0
    for iid, h, partes in lote:
        conn.execute(text("DELETE FROM knowledgevectorparte WHERE item_id = :i"), {"i": iid})
        vs = vetores[pos:pos + len(partes)]
        pos += len(partes)
        for n, ((ini, fim, _), v) in enumerate(zip(partes, vs)):
            session.add(KnowledgeVectorParte(item_id=iid, parte=n, inicio=ini, fim=fim, modelo=settings.embed_model, vetor=_empacotar(v)))
        session.merge(KnowledgeVector(item_id=iid, modelo=settings.embed_model, dim=len(vs[0]), texto_hash=h, vetor=_empacotar(vs[0])))
    session.commit()
    _tocar()
    return {"indexados": len(lote), "partes": len(textos), "faltam": len(pendentes) - len(lote), "orfaos_removidos": orfaos}


def _carregar_matriz(session: Session):
    conn = session.connection()
    chave = (_versao, settings.embed_model, conn.execute(text("SELECT COUNT(*) FROM knowledgevectorparte")).scalar())
    with _matriz_lock:
        if _matriz["chave"] == chave:
            return _matriz["ids"], _matriz["inicios"], _matriz["dados"], _matriz["fontes"]
    rows = conn.execute(
        text(
            "SELECT p.item_id, p.inicio, p.vetor, COALESCE(ki.source_type, '') FROM knowledgevectorparte p "
            "LEFT JOIN knowledgeitem ki ON ki.id = p.item_id WHERE p.modelo = :m ORDER BY p.item_id, p.parte"
        ),
        {"m": settings.embed_model},
    ).fetchall()
    ids = [r[0] for r in rows]
    inicios = [r[1] for r in rows]
    fontes = [r[3] for r in rows]
    try:
        import numpy as np

        dados = np.frombuffer(b"".join(r[2] for r in rows), dtype="<f4").reshape(len(rows), -1) if rows else None
    except Exception:  # sem numpy: lista de listas
        dados = [_desempacotar(r[2]) for r in rows]
    with _matriz_lock:
        _matriz.update(chave=chave, ids=ids, inicios=inicios, dados=dados, fontes=fontes)
    return ids, inicios, dados, fontes


def busca_vetorial_partes(
    session: Session, consulta: str, k: int = 40, excluir_fontes=None
) -> list[tuple[int, float, int]]:
    """Itens mais parecidos com a consulta: [(item_id, similaridade, início do melhor pedaço)].

    A nota do item é a do seu melhor pedaço. excluir_fontes: tipos de fonte que não entram
    (v3.0: os artigos científicos, salvo quando a pergunta pede pesquisa). Lista vazia se não
    houver vetores."""
    if not settings.embeddings_enabled:
        return []
    ids, inicios, dados, fontes = _carregar_matriz(session)
    fora = set(excluir_fontes or ())
    if not ids:
        return []
    q = vetor_da_consulta(consulta)  # pode levantar EmbeddingIndisponivel
    ordem = None
    try:
        import numpy as np

        if isinstance(dados, np.ndarray):
            sims = dados @ np.asarray(q, dtype="<f4")
            ordem = [(int(i), float(sims[i])) for i in np.argsort(-sims)]
    except Exception:
        ordem = None
    if ordem is None:
        ordem = sorted(((i, sum(a * b for a, b in zip(v, q))) for i, v in enumerate(dados)), key=lambda x: -x[1])
    saida, vistos = [], set()
    for i, sim in ordem:
        iid = ids[i]
        if iid in vistos or (fora and fontes[i] in fora):
            continue
        vistos.add(iid)
        saida.append((iid, sim, inicios[i]))
        if len(saida) >= k:
            break
    return saida


def busca_vetorial(session: Session, consulta: str, k: int = 40) -> list[tuple[int, float]]:
    """Itens mais parecidos com a consulta: [(item_id, similaridade 0..1)]. Lista vazia se indisponível."""
    return [(iid, sim) for iid, sim, _ in busca_vetorial_partes(session, consulta, k)]


def status(session: Session) -> dict:
    from .memory import KnowledgeItem

    total = session.exec(select(KnowledgeItem.id)).all()
    try:
        conn = session.connection()
        feitos = conn.execute(
            text("SELECT COUNT(DISTINCT item_id) FROM knowledgevectorparte WHERE modelo = :m"), {"m": settings.embed_model}
        ).scalar()
        partes = conn.execute(
            text("SELECT COUNT(*) FROM knowledgevectorparte WHERE modelo = :m"), {"m": settings.embed_model}
        ).scalar()
    except Exception:  # tabela ainda não criada (banco de antes da v2.8/v2.9)
        session.rollback()
        feitos = partes = 0
    return {
        "ligado": settings.embeddings_enabled,
        "modelo": settings.embed_model,
        "itens": len(total),
        "com_vetor": int(feitos or 0),
        "partes": int(partes or 0),
        "loop": vetor_loop.status(),
    }


# ----------------------------------------------------------------------------- loop
class VetorIndexLoop:
    """Indexa em segundo plano enquanto o MASTER AI está ligado: lotes seguidos enquanto
    houver item sem vetor; depois confere a cada minuto. Sem Ollama, espera e tenta de novo."""

    def __init__(self):
        self.running = False
        self._task = None
        self.ultimo: Optional[dict] = None
        self.ultimo_em: Optional[str] = None
        self.erro: Optional[str] = None

    def rodar_uma_vez(self) -> dict:
        import app.db as db_module

        try:
            with Session(db_module.engine) as session:
                res = indexar_pendentes(session)
            self.erro = None
        except Exception as exc:  # nunca derruba o servidor
            res = {"indexados": 0, "erro": str(exc)}
            self.erro = str(exc)
        self.ultimo = res
        self.ultimo_em = datetime.now(timezone.utc).isoformat()
        return res

    async def _loop(self):
        import asyncio

        while self.running:
            res = await asyncio.to_thread(self.rodar_uma_vez)
            if res.get("erro"):
                await asyncio.sleep(120)
            elif res.get("faltam"):
                await asyncio.sleep(0.5)
            else:
                await asyncio.sleep(60)

    def start(self):
        import asyncio

        if self.running or not settings.embeddings_enabled:
            return
        self.running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except BaseException:
                pass
            self._task = None

    def status(self) -> dict:
        return {"rodando": self.running, "ultimo": self.ultimo, "ultimo_em": self.ultimo_em, "erro": self.erro}


vetor_loop = VetorIndexLoop()
