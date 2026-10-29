"""RAG ingest: PDF -> per-page text + positioned lines -> fund tagging -> page-bounded chunks -> index.

Chunks never cross page boundaries. Each chunk keeps: doc_id, fund codes, doc_type, doc_date, file, page.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import fitz
import pandas as pd
import yaml

from app.core.settings import DOCS_DIR, PROCESSED_DIR

CHUNK_WORDS = 340      # ~450 tokens
OVERLAP_WORDS = 60     # ~80 tokens


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))


@lru_cache
def manifest() -> dict:
    return yaml.safe_load((DOCS_DIR / "manifest.yaml").read_text())


@lru_cache
def fund_names() -> dict[int, dict]:
    """scheme_code -> {name, amc, sleeve} for every Direct-Growth scheme in the universe, plus name variants."""
    uni = pd.read_csv(PROCESSED_DIR / "universe.csv")
    out = {}
    for _, r in uni.iterrows():
        out[int(r["scheme_code"])] = {"name": str(r["scheme_name"]).strip(" ."), "amc": r["amc"],
                                      "sleeve": r["sleeve"] if isinstance(r["sleeve"], str) else None}
    return out


def name_variants(code: int) -> set[str]:
    n = fund_names()[code]["name"]
    base = squash(n)
    v = {base, base.replace("fund", "")}
    for a, b in (("midcap", "mid cap"), ("smallcap", "small cap"), ("flexicap", "flexi cap"), ("largecap", "large cap")):
        v.add(base.replace(squash(b), a))
    for alias, c in manifest().get("aliases", {}).items():
        if c == code:
            v.add(squash(alias))
    return {x for x in v if len(x) > 8}


def page_lines(page: fitz.Page) -> list[dict]:
    lines = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            # split a PDF "line" into separate items wherever spans are far apart (different table columns)
            groups, cur = [], []
            for sp in ln["spans"]:
                if cur and sp["bbox"][0] - cur[-1]["bbox"][2] > max(8.0, 1.5 * sp["size"]):
                    groups.append(cur)
                    cur = []
                cur.append(sp)
            if cur:
                groups.append(cur)
            for g in groups:
                txt = "".join(s["text"] for s in g).strip()
                if not txt:
                    continue
                x0, y0 = min(s["bbox"][0] for s in g), min(s["bbox"][1] for s in g)
                x1, y1 = max(s["bbox"][2] for s in g), max(s["bbox"][3] for s in g)
                lines.append({"t": txt, "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1), "y1": round(y1, 1),
                              "size": round(max(s["size"] for s in g), 1)})
    return lines


def tag_page(text: str, lines: list[dict], candidates: list[int]) -> tuple[list[int], int | None]:
    """Return (all funds mentioned, primary fund). Primary = fund named in the largest-font line, else most mentions."""
    sq = squash(text)
    counts = {}
    for c in candidates:
        n = sum(sq.count(v) for v in name_variants(c))
        if n:
            counts[c] = n
    if not counts:
        return [], None
    big = sorted(lines, key=lambda x: -x["size"])[:6]
    for ln in big:
        s = squash(ln["t"])
        hits = [c for c in counts if any(v in s for v in name_variants(c))]
        if hits:
            return sorted(counts), max(hits, key=lambda c: counts[c])
    return sorted(counts), max(counts, key=counts.get)


def chunk_page(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks, start = [], 0
    while start < len(words):
        end = min(len(words), start + CHUNK_WORDS)
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = end - OVERLAP_WORDS
    return chunks


def ingest_all() -> dict:
    m = manifest()
    names = fund_names()
    out_pages = PROCESSED_DIR / "pages"
    out_pages.mkdir(parents=True, exist_ok=True)
    chunks, stats = [], []
    docs = [(d, "funds") for d in m["documents"]] + [(d, "sebi") for d in m.get("sebi_documents", [])]
    for d, corpus in docs:
        pdf = fitz.open(DOCS_DIR / d["file"])
        if corpus == "funds":
            amc_key = squash(d["amc"].split()[0])
            cands = [c for c, v in names.items() if squash(str(v["amc"])).startswith(amc_key)]
        else:
            cands = []
        pages = []
        for i, page in enumerate(pdf):
            text = page.get_text()
            lines = page_lines(page)
            if corpus == "funds" and d.get("scope") == "single":
                funds, primary = list(d["scheme_codes"]), d["scheme_codes"][0]
            elif corpus == "funds":
                funds, primary = tag_page(text, lines, cands)
            else:
                funds, primary = [], None
            pages.append({"page": i + 1, "text": text, "lines": lines, "funds": funds, "primary": primary})
            for j, ch in enumerate(chunk_page(text)):
                chunks.append({
                    "id": f"{d['id']}:p{i + 1}:c{j}", "corpus": corpus, "doc_id": d["id"], "file": d["file"],
                    "doc_type": d["doc_type"], "doc_date": d["doc_date"], "amc": d.get("amc", "SEBI"),
                    "page": i + 1, "funds": funds, "primary": primary,
                    "fund_names": [names[c]["name"] for c in funds if c in names], "text": ch,
                })
        (out_pages / f"{d['id']}.json").write_text(json.dumps(pages))
        stats.append({"doc_id": d["id"], "pages": len(pages), "tagged_pages": sum(1 for p in pages if p["funds"])})
    with open(PROCESSED_DIR / "chunks.jsonl", "w") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    return {"chunks": len(chunks), "docs": stats}


@lru_cache
def load_pages(doc_id: str) -> list[dict]:
    return json.loads((PROCESSED_DIR / "pages" / f"{doc_id}.json").read_text())


@lru_cache
def load_chunks() -> list[dict]:
    fp = PROCESSED_DIR / "chunks.jsonl"
    if not fp.exists():
        return []
    return [json.loads(x) for x in fp.read_text().splitlines() if x.strip()]


def doc_meta(doc_id: str) -> dict:
    m = manifest()
    for d in m["documents"] + m.get("sebi_documents", []):
        if d["id"] == doc_id:
            return d
    raise KeyError(doc_id)


def pdf_path(doc_id: str) -> Path:
    return DOCS_DIR / doc_meta(doc_id)["file"]
