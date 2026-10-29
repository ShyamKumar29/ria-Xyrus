"""Ground guardrail/suitability explanations in the SEBI (Investment Advisers) Regulations, 2013 text."""
from __future__ import annotations

import re
from functools import lru_cache

from app.services.research.ingest import load_chunks

# Topic -> query terms tuned to the regulation's wording (lexical, deterministic)
TOPIC_QUERIES = {
    "risk profiling": "risk profiling of the client investment adviser shall obtain information",
    "suitability": "suitability of advice investment adviser shall ensure advice is suitable risk profile",
    "conflict of interest disclosure": "conflict of interest disclose commission consideration distribution",
    "investment adviser responsibility records advice": "maintain records advice rationale investment adviser",
    "code of conduct integrity": "code of conduct honesty integrity fairness investment adviser",
}


def _query_for(topic: str) -> str:
    for k, v in TOPIC_QUERIES.items():
        if k in topic:
            return v
    return topic


@lru_cache(maxsize=64)
def sebi_citation(topic: str) -> dict | None:
    from app.services.research.index import tokenize

    chunks = [c for c in load_chunks() if c["corpus"] == "sebi"]
    if not chunks:
        return None
    q = set(tokenize(_query_for(topic)))
    best = max(chunks, key=lambda c: len(q & set(tokenize(c["text"]))))
    text = re.sub(r"\s+", " ", best["text"])
    # pick the sentence with the most overlap as the excerpt
    sents = re.split(r"(?<=[.;:])\s+", text)
    s = max(sents, key=lambda x: len(q & set(tokenize(x))))
    return {"doc_id": best["doc_id"], "page": best["page"], "excerpt": s[:400],
            "title": "SEBI (Investment Advisers) Regulations, 2013 (amended up to Nov 25, 2025)",
            "url": f"/api/docs/{best['doc_id']}/pdf#page={best['page']}"}
