from pathlib import Path
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine
import app.db as db_module
from app.main import app
from app.squads import TEMAS_PESQUISA as SQUADS  # v3.0: temas de pesquisa (12)
from app.research import (
    RESEARCH_PLANS,
    parse_arxiv_xml,
    parse_openalex_json,
    deduplicate_and_ingest,
    compute_research_coverage,
)


ARXIV_SAMPLE = '''<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2210.03629v1</id>
    <published>2022-10-06T17:00:00Z</published>
    <title>ReAct: Synergizing Reasoning and Acting in Language Models</title>
    <summary>We explore the use of LLMs to generate both reasoning traces and task-specific actions.</summary>
    <author><name>Shunyu Yao</name></author>
  </entry>
</feed>'''

OPENALEX_SAMPLE = {
    "results": [
        {
            "id": "https://openalex.org/W12345",
            "title": "ReAct: Synergizing Reasoning and Acting in Language Models",
            "doi": "https://doi.org/10.48550/arXiv.2210.03629",
            "publication_year": 2022,
            "type": "article",
            "authorships": [{"author": {"display_name": "Shunyu Yao"}}],
            "abstract_inverted_index": {"Reasoning": [0], "and": [1], "acting": [2]},
        },
        {
            "id": "https://openalex.org/W67890",
            "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
            "doi": "https://doi.org/10.1234/rag.2020",
            "publication_year": 2020,
            "type": "article",
            "authorships": [{"author": {"display_name": "Patrick Lewis"}}],
            "abstract_inverted_index": {"RAG": [0], "combines": [1], "retrieval": [2]},
        },
    ]
}


def test_research_pipeline_and_dedup():
    assert len(RESEARCH_PLANS) == 12
    for s in SQUADS:
        assert s.id in RESEARCH_PLANS

    tmp_db = Path("test_phase4_tmp.db")
    if tmp_db.exists():
        tmp_db.unlink()

    orig_engine = db_module.engine
    db_module.engine = create_engine(f"sqlite:///{tmp_db}", connect_args={"check_same_thread": False})
    try:
        with TestClient(app) as c:
            plans = c.get("/research/plans").json()
            assert plans["total_domains"] == 12

            cov0 = c.get("/research/coverage").json()
            assert cov0["target_total"] == 120
            assert cov0["goal_met"] is False

        arxiv_items = parse_arxiv_xml(ARXIV_SAMPLE)
        oa_items = parse_openalex_json(OPENALEX_SAMPLE)
        assert len(arxiv_items) == 1
        assert len(oa_items) == 2

        with Session(db_module.engine) as session:
            # First pass: ReAct (arxiv) + ReAct (openalex, duplicate title!) + RAG (openalex) -> 2 accepted, 1 dup
            res1 = deduplicate_and_ingest(session, arxiv_items + oa_items, domain="agents", ingest=True)
            assert res1["discovered"] == 3
            assert res1["accepted"] == 2
            assert res1["skipped_duplicates"] == 1

            # Second pass with same items: 0 accepted, 3 duplicates
            res2 = deduplicate_and_ingest(session, arxiv_items + oa_items, domain="agents", ingest=True)
            assert res2["accepted"] == 0
            assert res2["skipped_duplicates"] == 3

            cov1 = compute_research_coverage(session, target_per_domain=10)
            assert cov1["total_sources"] == 2
            assert cov1["goal_met"] is False
    finally:
        db_module.engine.dispose()
        db_module.engine = orig_engine
        if tmp_db.exists():
            tmp_db.unlink()
