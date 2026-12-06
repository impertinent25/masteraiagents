from pathlib import Path
from datetime import datetime, timezone
from typing import Optional
import re
from sqlalchemy import text
from sqlmodel import SQLModel, Field, Session, select

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BLOCKED_FILENAMES = {".env", ".env.local", "master_ai.db"}
ALLOWED_EXTENSIONS = {".md", ".txt", ".py", ".json", ".yaml", ".yml"}

SOURCE_TYPES = {
    "primary_source",
    "official_docs",
    "peer_reviewed",
    "preprint",
    "tech_post",
    "opinion",
    "local_doc",
    "claude_session",
    "obsidian_hagy",
}


class KnowledgeItem(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    content: str
    domain: str = "agents"
    scope: str = "squad"  # "squad" | "collective"
    source_type: str = "local_doc"
    source_url: Optional[str] = None
    doi: Optional[str] = None
    author: Optional[str] = None
    published_at: Optional[str] = None
    accessed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).date().isoformat())
    tags: str = ""
    confidence: float = 0.5
    validated: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EpisodicMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    mission_id: int
    squad_id: str
    summary: str
    outcome_status: str
    lessons: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProceduralMemory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    squad_id: str
    title: str
    checklist: str
    approved: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def init_memory_fts(engine):
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts "
                "USING fts5(item_id UNINDEXED, title, content, tags, domain UNINDEXED)"
            )
        )


def _sync_fts(session: Session, item: KnowledgeItem):
    conn = session.connection()
    conn.execute(text("DELETE FROM knowledge_fts WHERE item_id = :id"), {"id": item.id})
    conn.execute(
        text(
            "INSERT INTO knowledge_fts (item_id, title, content, tags, domain) "
            "VALUES (:id, :title, :content, :tags, :domain)"
        ),
        {"id": item.id, "title": item.title, "content": item.content, "tags": item.tags, "domain": item.domain},
    )


def add_knowledge_item(session: Session, item: KnowledgeItem) -> KnowledgeItem:
    if item.scope == "collective" and not item.validated:
        item.scope = "squad"
    session.add(item)
    session.commit()
    session.refresh(item)
    _sync_fts(session, item)
    session.commit()
    return item


def validate_knowledge_item(
    session: Session,
    item: KnowledgeItem,
    confidence: float = 0.85,
    promote_collective: bool = False,
) -> KnowledgeItem:
    item.validated = True
    item.confidence = max(0.0, min(1.0, confidence))
    if promote_collective:
        item.scope = "collective"
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def chunk_text(content: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    clean = content.strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(0, end - overlap)
    return chunks


def resolve_safe_workspace_file(rel_path: str) -> Path:
    candidate = (PROJECT_ROOT / rel_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError as exc:
        raise ValueError("Caminho fora do workspace autorizado.") from exc
    if candidate.name.lower() in BLOCKED_FILENAMES or candidate.name.startswith(".env"):
        raise ValueError("Arquivo sensível bloqueado pela política de segurança.")
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Extensão não permitida para ingestão: {candidate.suffix}")
    if not candidate.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {rel_path}")
    return candidate


def format_citation(item: KnowledgeItem) -> str:
    ref = item.doi or item.source_url or "local"
    status = "validado" if item.validated else "não-validado"
    return f"[Fonte #{item.id}: {item.title} | {item.source_type} | {ref} | {status}]"


# Palavras que não ajudam a achar nada (pt + en). Sem elas a busca usa os termos que importam.
STOPWORDS = set("""
a o as os um uma uns umas de do da dos das em no na nos nas por para pra pelo pela pelos pelas com sem sob sobre
e ou mas que se ao aos à às é são ser foi era está estão esta este isso isto esse essa aquele aquela
eu tu ele ela nós vós eles elas me te lhe nos vos meu minha seu sua nosso nossa qual quais quando onde
como porque porquê quanto quanta muito muita mais menos já não sim também só apenas até após entre
responda responder diga explique faça cite fonte linhas linha frase curta curto resposta pergunta
souber saber sabe sei foram seria será sejam tem têm ter pode podem deve devem favor
the of and or to in on at for with is are be what how why which this that it
""".split())

# Peso por tipo de fonte: o que o Claude registrou e artigos validados valem mais que
# aprendizado automático de missão (que pode ser eco do próprio modelo).
PESO_FONTE = {
    "claude_session": 1.35,
    "obsidian_hagy": 1.3,
    "peer_reviewed": 1.2,
    "official_docs": 1.2,
    "primary_source": 1.15,
    "distilled_learning": 1.0,
    "preprint": 1.0,
    "local_doc": 1.0,
    "mission_learning": 0.55,
}

_CABECALHO = re.compile(r"^(origem:|projeto:|\*\*projeto:\*\*|\*\*tags:\*\*|\*\*data:\*\*|---|#|- \[\[)", re.IGNORECASE)

# Tamanho do trecho de cada fonte que vai para o modelo. 350 cortava a informação
# (ex.: o teste A achava a nota mas a frase com a resposta ficava de fora).
TRECHO_CHARS = 700
# Fonte com nota menor que isso em relação à melhor é ruído (casou só palavras comuns).
RELEVANCIA_MINIMA = 0.3


# Glossário PT -> termos técnicos que as notas usam (v2.9.1). A busca por palavras não liga
# "placa de vídeo" a "RX 580" nem "configuração" a "mcp_config.json"; a busca por significado
# também errou essas duas no PC (06/12). Chave sem acento, casada como expressão inteira.
GLOSSARIO = {
    "placa de video": ("gpu", "vram", "rx", "rtx", "radeon", "geforce"),
    "placa grafica": ("gpu", "vram", "rx", "rtx", "radeon", "geforce"),
    "processador": ("cpu", "ryzen", "intel"),
    "memoria ram": ("ram",),
    "configuracao": ("config", "settings"),
    "configuracoes": ("config", "settings"),
    "repositorio": ("repo", "github"),
    "banco de dados": ("sqlite", "database", "db"),
    "senha": ("password", "token"),
    "atalho": ("shortcut", "hotkey"),
    "modelo de linguagem": ("llm",),
    "inteligencia artificial": ("ia", "ai", "llm"),
}
_GLOSSARIO_RE = [(re.compile(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])"), v) for k, v in GLOSSARIO.items()]


def _sem_acento(t: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def termos_de_busca(query: str, max_termos: int = 12) -> list[str]:
    vistos: list[str] = []
    for tok in re.findall(r"[0-9A-Za-zÀ-ÿ_]{2,}", query.lower()):
        if tok in STOPWORDS or tok in vistos:
            continue
        vistos.append(tok)
    # termos mais longos primeiro: costumam ser os mais específicos
    vistos.sort(key=lambda t: -len(t))
    vistos = vistos[:max_termos]
    # glossário: os termos técnicos entram depois, sem tirar nenhum termo da pergunta
    q = _sem_acento(query)
    for rx, extras in _GLOSSARIO_RE:
        if rx.search(q):
            vistos += [e for e in extras if e not in vistos]
    return vistos


def _trecho_sem_cabecalho(content: str, limite: int = 350) -> str:
    linhas = [l.strip() for l in content.splitlines() if l.strip() and not _CABECALHO.match(l.strip())]
    return re.sub(r"\s+", " ", " ".join(linhas)).strip()[:limite]


def _raiz(termo: str) -> str:
    """Radical simples: 'magias' acha 'magia' e 'aplicados' acha 'aplicada'.
    Número curto ('12') devolve vazio: casa com datas (2026-12-06) e só atrapalha."""
    if termo.isdigit() and len(termo) < 3:
        return ""
    if len(termo) >= 7 and termo.isalpha():
        return termo[:6]
    return termo[:-1] if len(termo) > 4 and termo.endswith("s") else termo


def _peso_termo(raiz: str, corpo_baixo: str) -> float:
    """Termo raro no texto vale mais; código com número (ZEBRA-7731) vale muito mais.
    Número curto (ex.: '12') não ganha bônus: casa com datas como 2026-12-06."""
    vezes = corpo_baixo.count(raiz)
    codigo = len(raiz) >= 4 and any(ch.isdigit() for ch in raiz)
    return (4.0 if codigo else 1.0) / (1 + vezes)


def trecho_relevante(content: str, termos: list[str], limite: int = TRECHO_CHARS, foco: Optional[int] = None) -> str:
    """Trecho do corpo (sem cabeçalho) que cobre o máximo de termos da pergunta.

    Antes (v2.6) centrava no termo "mais específico" e dava prioridade a qualquer
    número: na pergunta sobre a lore das "12 Casas" o trecho caiu numa data
    (2026-12-06) e a lista de magias ficou de fora. Agora cada janela possível é
    pontuada pelos termos diferentes que ela contém, pesados pela raridade.

    foco (v2.9): começo do pedaço que a busca por significado achou. Entra como janela
    candidata e desempata: sem nenhuma palavra da pergunta na nota ("placa de vídeo" numa
    nota que só diz "RX 580"), o trecho é esse pedaço, e não o começo da nota."""
    corpo = _trecho_sem_cabecalho(content, 60000)
    if not corpo:
        return ""
    if len(corpo) <= limite:
        return corpo
    baixo = corpo.lower()
    raizes = list(dict.fromkeys(r for r in (_raiz(t) for t in termos) if r and r in baixo))
    if foco is not None:
        foco = max(0, min(int(foco), len(corpo) - 1))
    if not raizes and not foco:
        return corpo[:limite]
    pesos = {r: _peso_termo(r, baixo) for r in raizes}
    inicios = {0} | ({foco} if foco is not None else set())
    for r in raizes:
        for k, m in enumerate(re.finditer(re.escape(r), baixo)):
            if k >= 40:
                break
            inicios.add(max(0, m.start() - limite // 4))

    def nota(i: int) -> float:
        janela = baixo[i:i + limite]
        return sum(p for r, p in pesos.items() if r in janela)

    desempate = (lambda i: -abs(i - foco)) if foco is not None else (lambda i: -i)
    inicio = max(sorted(inicios), key=lambda i: (nota(i), desempate(i)))
    # começa numa fronteira de palavra
    if inicio > 0:
        esp = corpo.rfind(" ", 0, inicio)
        inicio = esp + 1 if esp >= 0 and inicio - esp < 40 else inicio
    pedaco = corpo[inicio:inicio + limite]
    return ("… " if inicio > 0 else "") + pedaco + ("…" if inicio + limite < len(corpo) else "")


# Fusão da busca por palavras com a busca por significado (RRF: soma 1/(K + posição) das
# duas listas). Quem aparece bem nas duas sobe; quem só aparece numa, entra mais abaixo.
RRF_K = 30
LIMIAR_HIBRIDO = 0.35
# Da busca por significado só entram itens com similaridade >= VETOR_RELATIVO x a do melhor
# (a fusão por posição sozinha deixava o 2º colocado entrar quase tão forte quanto o 1º,
# mesmo sem nada a ver com a pergunta).
VETOR_RELATIVO = 0.75
# Peso da lista por significado na fusão (palavras = 1). Abaixo de 1 o significado entra
# mais para achar o que as palavras não acham do que para reordenar o que elas já acham.
# Ajuste medido no PC (06/12, 209 perguntas, scripts/ajustar_hibrido.py, já com o glossário): peso 0.1,
# corte 0.75 e RRF_K 30 foram os melhores; rrf_k e limiar quase não mudaram nada.
PESO_VETOR = 0.1
ultima_falha_vetorial: Optional[str] = None


# v3.0: artigos científicos e consolidações deles são uma coleção à parte. Eram ~84% da
# memória e nunca eram a resposta das perguntas do Hagy; atrapalhavam a busca ("placa de
# vídeo" trazia o artigo PruneVid). Só entram quando a pergunta pede pesquisa.
FONTES_PESQUISA = ("preprint", "peer_reviewed", "distilled_learning", "subagent_debate")
_PEDE_PESQUISA = re.compile(
    r"(?<![a-z])(artigo|paper|pesquis|estudo|cientific|arxiv|openalex|literatura|estado da arte|referencias? academ)",
)


def pede_pesquisa(query: str) -> bool:
    """A pergunta pede artigos científicos? ("ache artigos sobre RAG", "o que diz a pesquisa")"""
    return bool(_PEDE_PESQUISA.search(_sem_acento(query)))


def _busca_vetorial_segura(session: Session, query: str, k: int, excluir_fontes=None) -> list[tuple[int, float, int]]:
    """Busca por significado: [(item_id, similaridade, início do melhor pedaço)].
    Qualquer problema (Ollama fora, modelo ausente) vira lista vazia."""
    global ultima_falha_vetorial
    try:
        from .vetores import busca_vetorial_partes

        res = busca_vetorial_partes(session, query, k=k, excluir_fontes=excluir_fontes)
        ultima_falha_vetorial = None
        return res
    except Exception as exc:
        ultima_falha_vetorial = str(exc)[:200]
        return []


def search_knowledge(
    session: Session,
    query: str,
    squad_id: Optional[str] = None,
    validated_only: bool = False,
    limit: int = 5,
    modo: str = "auto",
    rrf_k: Optional[int] = None,
    limiar_hibrido: Optional[float] = None,
    vetor_relativo: Optional[float] = None,
    peso_vetor: Optional[float] = None,
    pesquisa: Optional[bool] = None,
) -> list[dict]:
    """modo: "auto" (palavras + significado quando houver vetores), "palavras" ou "hibrido".
    pesquisa: inclui os artigos científicos (None = só se a pergunta pedir; ver pede_pesquisa)."""
    from .squads import modo_id

    if pesquisa is None:
        pesquisa = pede_pesquisa(query)
    excluir = () if pesquisa else FONTES_PESQUISA
    filtro_sql = "" if pesquisa else (
        " AND ki.source_type NOT IN (" + ", ".join(f"'{f}'" for f in FONTES_PESQUISA) + ")"
    )
    termos = termos_de_busca(query)
    candidatos: list[tuple[int, float, str]] = []  # (item_id, nota, trecho)
    if termos:
        fts_query = " OR ".join(f'"{t}"' for t in termos)
        try:
            rows = session.connection().execute(
                text(
                    "SELECT knowledge_fts.item_id, bm25(knowledge_fts, 0.0, 6.0, 1.0, 2.0, 0.0) AS r, "
                    "snippet(knowledge_fts, 2, '', '', ' … ', 40) AS s "
                    "FROM knowledge_fts JOIN knowledgeitem ki ON ki.id = knowledge_fts.item_id "
                    "WHERE knowledge_fts MATCH :q" + filtro_sql + " ORDER BY r LIMIT :lim"
                ),
                {"q": fts_query, "lim": max(limit * 8, 40)},
            ).fetchall()
            candidatos = [(int(r[0]), -float(r[1]), r[2] or "") for r in rows]
        except Exception:
            candidatos = []

    vetoriais = _busca_vetorial_segura(session, query, max(limit * 8, 40), excluir) if modo in ("auto", "hibrido") else []
    if vetoriais:
        corte = vetoriais[0][1] * (VETOR_RELATIVO if vetor_relativo is None else vetor_relativo)
        vetoriais = [v for v in vetoriais if v[1] >= corte]
    focos = {v[0]: v[2] for v in vetoriais}

    items: list[tuple[KnowledgeItem, str]] = []
    if vetoriais:
        k = rrf_k or RRF_K
        rank_p = {iid: i for i, (iid, _, _) in enumerate(candidatos)}
        rank_v = {v[0]: i for i, v in enumerate(vetoriais)}
        trechos = {iid: t for iid, _, t in candidatos}
        ids = list(dict.fromkeys([c[0] for c in candidatos] + [v[0] for v in vetoriais]))
        by_id = {it.id: it for it in session.exec(select(KnowledgeItem).where(KnowledgeItem.id.in_(ids))).all()}
        notas = []
        for iid in ids:
            it = by_id.get(iid)
            if not it:
                continue
            pv = PESO_VETOR if peso_vetor is None else peso_vetor
            fusao = (1.0 / (k + rank_p[iid] + 1) if iid in rank_p else 0.0) + (pv / (k + rank_v[iid] + 1) if iid in rank_v else 0.0)
            peso = PESO_FONTE.get(it.source_type, 1.0) * (1.0 if it.validated else 0.8)
            notas.append((fusao * peso, it, trechos.get(iid, "")))
        notas.sort(key=lambda x: -x[0])
        melhor = notas[0][0] if notas else 0.0
        limiar = LIMIAR_HIBRIDO if limiar_hibrido is None else limiar_hibrido
        items = [(it, trecho) for nota, it, trecho in notas if nota >= melhor * limiar]
    elif candidatos:
        by_id = {it.id: it for it in session.exec(select(KnowledgeItem).where(KnowledgeItem.id.in_([c[0] for c in candidatos]))).all()}
        notas = []
        for iid, nota, trecho in candidatos:
            it = by_id.get(iid)
            if not it:
                continue
            peso = PESO_FONTE.get(it.source_type, 1.0) * (1.0 if it.validated else 0.8)
            notas.append((nota * peso, it, trecho))
        notas.sort(key=lambda x: -x[0])
        melhor = notas[0][0] if notas else 0.0
        items = [(it, trecho) for nota, it, trecho in notas if melhor <= 0 or nota >= melhor * RELEVANCIA_MINIMA]
    elif not termos:
        stmt = select(KnowledgeItem)
        if excluir:
            stmt = stmt.where(KnowledgeItem.source_type.notin_(excluir))
        items = [(it, "") for it in session.exec(stmt.order_by(KnowledgeItem.id.desc()).limit(50)).all()]

    filtered: list[tuple[KnowledgeItem, str]] = []
    for it, trecho in items:
        if validated_only and not it.validated:
            continue
        if squad_id and modo_id(it.domain) != modo_id(squad_id) and it.scope != "collective":
            continue
        filtered.append((it, trecho))
        if len(filtered) >= limit:
            break

    def _snip(it: KnowledgeItem, trecho: str) -> str:
        return trecho_relevante(it.content, termos, foco=focos.get(it.id))

    return [
        {
            "id": it.id,
            "title": it.title,
            "domain": it.domain,
            "scope": it.scope,
            "source_type": it.source_type,
            "source_url": it.source_url,
            "doi": it.doi,
            "confidence": it.confidence,
            "validated": it.validated,
            "snippet": _snip(it, trecho),
            "citation": format_citation(it),
        }
        for it, trecho in filtered
    ]


def build_rag_context(
    session: Session, objective: str, squad_id: str, limit: int = 3, extra_after_hits: str = ""
) -> str:
    """Contexto para o modelo. Ordem importa: o prompt corta o fim, então vem primeiro o
    que mais ajuda (fontes do RAG, depois a busca ao vivo do Obsidian, depois memórias)."""
    hits = search_knowledge(session, objective, squad_id=squad_id, validated_only=False, limit=limit)
    from .squads import ids_do_modo

    # v3.0: a memória episódica (as 2 últimas missões do squad) saiu do prompt: entrava sem
    # relação com a pergunta e ocupava espaço das notas. Continua gravada (/memory/episodic).
    episodes = []
    procedures = session.exec(
        select(ProceduralMemory)
        .where(ProceduralMemory.squad_id.in_(ids_do_modo(squad_id)), ProceduralMemory.approved == True)  # noqa: E712
        .order_by(ProceduralMemory.id.desc())
        .limit(2)
    ).all()

    parts: list[str] = []
    if hits:
        parts.append("Base de conhecimento (RAG - cite as fontes pelo ID quando usar):")
        for h in hits:
            parts.append(f"- {h['citation']}\n  Conteúdo: {h['snippet']}")
    if extra_after_hits:
        ja_citadas = {h.get("source_url") for h in hits if h.get("source_url")}
        linhas = [
            l for l in extra_after_hits.splitlines()
            if not any(u and u.replace("obsidian://", "") in l for u in ja_citadas)
        ]
        extra = "\n".join(linhas).strip()
        if extra and extra not in ("[Segundo Cérebro (Obsidian)]",):
            parts.append(extra)
    if procedures:
        parts.append("Memória procedural aprovada do squad:")
        for p in procedures:
            parts.append(f"- {p.title}: {p.checklist[:300]}")
    if episodes:
        parts.append("Memória episódica recente do squad:")
        for ep in episodes:
            parts.append(f"- Missão #{ep.mission_id} ({ep.outcome_status}): {ep.summary[:220]}")
    return "\n".join(parts)


# registra a tabela de vetores junto com a de conhecimento (create_all cria as duas)
from . import vetores as _vetores  # noqa: E402,F401
