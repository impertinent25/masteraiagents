from typing import Optional
import xml.etree.ElementTree as ET
import re
import httpx
from sqlmodel import Session, select
from .memory import KnowledgeItem, add_knowledge_item
from .squads import TEMAS_PESQUISA as SQUADS  # v3.0: a coleta de artigos usa os 12 temas antigos

RESEARCH_PLANS: dict[str, dict] = {
    "ai_llm": {
        "query": "large language models quantization inference efficiency",
        "questions": ["Como otimizar inferência local GGUF/quantizada em hardware limitado?"],
    },
    "apis_prompting": {
        "query": "prompt engineering chain of thought hallucination reduction",
        "questions": ["Quais técnicas reduzem alucinações e custo de tokens em produção?"],
    },
    "mcp": {
        "query": "model context protocol tool use LLM integration",
        "questions": ["Como padronizar contratos e segurança entre LLMs e ferramentas?"],
    },
    "agents": {
        "query": "autonomous LLM agents ReAct multi-agent orchestration",
        "questions": ["Quais padrões reduzem falhas e loops em sistemas multiagente?"],
    },
    "ux_ui": {
        "query": "generative AI user interface human-AI interaction",
        "questions": ["Como projetar interfaces auditáveis e responsivas com IA?"],
    },
    "devops_aiops": {
        "query": "AIOps Kubernetes root cause analysis observability LLM",
        "questions": ["Como aplicar LLMs em RCA e auto-remediação segura?"],
    },
    "project_management": {
        "query": "AI software project management effort estimation requirements",
        "questions": ["Como melhorar decomposição de requisitos e estimativas com IA?"],
    },
    "architecture": {
        "query": "LLM system architecture semantic caching model routing",
        "questions": ["Quais padrões arquiteturais equilibram latência, custo e precisão?"],
    },
    "data_finetuning": {
        "query": "retrieval augmented generation LoRA fine-tuning evaluation",
        "questions": ["Quando RAG supera fine-tuning e como avaliar qualidade?"],
    },
    "security_governance": {
        "query": "LLM security guardrails prompt injection governance",
        "questions": ["Quais defesas mitigam prompt injection e vazamento de segredos?"],
    },
    "product_saas": {
        "query": "AI SaaS product architecture human in the loop",
        "questions": ["Como validar viabilidade e segurança em Micro-SaaS com IA?"],
    },
    "research_career": {
        "query": "software engineering AI skills evaluation technical portfolio",
        "questions": ["Quais competências e evidências diferenciam engenheiros de IA aplicada?"],
    },
}


def _norm_title(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^0-9a-zA-ZÀ-ÿ\s]", "", title.lower())).strip()


def _norm_doi(doi: Optional[str]) -> str:
    if not doi:
        return ""
    return doi.lower().replace("https://doi.org/", "").replace("http://doi.org/", "").strip()


def parse_arxiv_xml(xml_text: str) -> list[dict]:
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml_text)
    results: list[dict] = []
    for entry in root.findall("atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        summary = (entry.findtext("atom:summary", default="", namespaces=ns) or "").strip()
        url = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        published = (entry.findtext("atom:published", default="", namespaces=ns) or "")[:10]
        authors = [
            (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
            for a in entry.findall("atom:author", ns)
        ]
        if not title or not summary:
            continue
        results.append(
            {
                "title": re.sub(r"\s+", " ", title),
                "content": re.sub(r"\s+", " ", summary),
                "source_type": "preprint",
                "source_url": url,
                "doi": None,
                "author": ", ".join([a for a in authors if a][:4]) or None,
                "published_at": published or None,
            }
        )
    return results


def parse_openalex_json(data: dict) -> list[dict]:
    results: list[dict] = []
    for work in data.get("results", []):
        title = (work.get("title") or "").strip()
        inv = work.get("abstract_inverted_index") or {}
        abstract = ""
        if inv:
            pos_map: dict[int, str] = {}
            for word, positions in inv.items():
                for pos in positions:
                    pos_map[int(pos)] = word
            abstract = " ".join(pos_map[i] for i in sorted(pos_map))
        if not title or not abstract:
            continue
        doi = _norm_doi(work.get("doi"))
        url = work.get("id") or (f"https://doi.org/{doi}" if doi else None)
        pub_year = work.get("publication_year")
        authors = [
            (a.get("author") or {}).get("display_name", "")
            for a in work.get("authorships", [])[:4]
        ]
        work_type = work.get("type") or ""
        source_type = "peer_reviewed" if work_type in {"article", "journal-article"} else "preprint"
        results.append(
            {
                "title": title,
                "content": abstract,
                "source_type": source_type,
                "source_url": url,
                "doi": doi or None,
                "author": ", ".join([a for a in authors if a]) or None,
                "published_at": str(pub_year) if pub_year else None,
            }
        )
    return results


async def fetch_arxiv(query: str, max_results: int = 5) -> list[dict]:
    params = {"search_query": f"all:{query}", "start": 0, "max_results": max_results}
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        r = await client.get("https://export.arxiv.org/api/query", params=params)
        r.raise_for_status()
        return parse_arxiv_xml(r.text)


async def fetch_openalex(query: str, max_results: int = 5) -> list[dict]:
    params = {"search": query, "per-page": max_results}
    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        r = await client.get("https://api.openalex.org/works", params=params)
        r.raise_for_status()
        return parse_openalex_json(r.json())


def deduplicate_and_ingest(
    session: Session,
    candidates: list[dict],
    domain: str,
    tags: str = "scientific",
    ingest: bool = True,
) -> dict:
    existing = session.exec(select(KnowledgeItem)).all()
    seen_titles = {_norm_title(it.title) for it in existing}
    seen_dois = {_norm_doi(it.doi) for it in existing if it.doi}
    seen_urls = {it.source_url.strip().lower() for it in existing if it.source_url}

    accepted: list[dict] = []
    skipped_duplicates = 0
    ingested_ids: list[int] = []

    for c in candidates:
        nt = _norm_title(c["title"])
        nd = _norm_doi(c.get("doi"))
        nu = (c.get("source_url") or "").strip().lower()
        if nt in seen_titles or (nd and nd in seen_dois) or (nu and nu in seen_urls):
            skipped_duplicates += 1
            continue
        seen_titles.add(nt)
        if nd:
            seen_dois.add(nd)
        if nu:
            seen_urls.add(nu)

        if ingest:
            item = KnowledgeItem(
                title=c["title"][:250],
                content=c["content"][:10000],
                domain=domain,
                scope="squad",
                source_type=c["source_type"],
                source_url=c.get("source_url"),
                doi=nd or None,
                author=c.get("author"),
                published_at=c.get("published_at"),
                tags=tags,
                confidence=0.6,
                validated=False,
            )
            saved = add_knowledge_item(session, item)
            if saved.id is not None:
                ingested_ids.append(saved.id)
        accepted.append(c)

    return {
        "discovered": len(candidates),
        "accepted": len(accepted),
        "skipped_duplicates": skipped_duplicates,
        "ingested_ids": ingested_ids,
        "items": accepted,
    }


def compute_research_coverage(session: Session, target_per_domain: int = 10) -> dict:
    items = session.exec(select(KnowledgeItem)).all()
    domains = []
    total_sources = 0
    total_validated = 0
    for s in SQUADS:
        dom_items = [it for it in items if it.domain == s.id and it.source_type in {"peer_reviewed", "preprint", "official_docs", "primary_source"}]
        val_count = sum(1 for it in dom_items if it.validated)
        total_sources += len(dom_items)
        total_validated += val_count
        domains.append(
            {
                "squad_id": s.id,
                "name": s.name,
                "sources_count": len(dom_items),
                "validated_count": val_count,
                "target": target_per_domain,
                "remaining": max(0, target_per_domain - len(dom_items)),
            }
        )
    target_total = len(SQUADS) * target_per_domain
    return {
        "total_sources": total_sources,
        "total_validated": total_validated,
        "target_total": target_total,
        "goal_met": total_sources >= target_total and all(d["remaining"] == 0 for d in domains),
        "domains": domains,
    }
