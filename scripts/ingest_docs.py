"""Chunk + tag + embed the RAG corpus, and extract verified fund facts. Offline; deterministic.

Outputs: data/processed/chunks.jsonl, data/processed/pages/*.json, data/index/chroma/,
         data/processed/fund_facts.yaml (used by the research assistant and by screener stage 2).
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
warnings.filterwarnings("ignore")

from app.core.settings import PROCESSED_DIR  # noqa: E402
from app.services.research.facts import build_fund_facts  # noqa: E402
from app.services.research.index import build_index  # noqa: E402
from app.services.research.ingest import ingest_all  # noqa: E402


def main() -> None:
    stats = ingest_all()
    print(f"chunks: {stats['chunks']}")
    for d in stats["docs"]:
        print(f"  {d['doc_id']:22s} pages={d['pages']:4d} tagged={d['tagged_pages']}")
    facts = build_fund_facts()
    (PROCESSED_DIR / "fund_facts.yaml").write_text(yaml.safe_dump({int(k): v for k, v in facts.items()},
                                                                   sort_keys=True, allow_unicode=True))
    print(f"fund facts: {len(facts)} funds")
    if "--no-embed" not in sys.argv:
        n = build_index()
        print(f"embedded {n} chunks")


if __name__ == "__main__":
    main()
