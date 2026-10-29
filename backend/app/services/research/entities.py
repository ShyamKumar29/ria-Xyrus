"""Fund-name entity detection against the AMFI Direct-Growth universe (+ document aliases)."""
from __future__ import annotations

import re
from functools import lru_cache

from rapidfuzz import fuzz

from app.services.research.ingest import fund_names, manifest

_STOP = {"fund", "the", "of", "plan", "direct", "growth", "option", "scheme", "and", "a", "an", "mutual", "-", "&"}
_JOIN = [("mid cap", "midcap"), ("small cap", "smallcap"), ("flexi cap", "flexicap"), ("large cap", "largecap"),
         ("multi cap", "multicap"), ("tax saver", "taxsaver"), ("nifty50", "nifty 50"), ("psu debt", "psu")]
_AMC_ALIAS = {"ppfas": "parag parikh", "abs l": "aditya birla sun life", "absl": "aditya birla sun life",
              "sbi mf": "sbi", "icici pru": "icici prudential", "hdfc mf": "hdfc"}


def norm(s: str) -> str:
    s = s.lower().replace("&", " and ").replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for a, b in _AMC_ALIAS.items():
        s = re.sub(rf"\b{a}\b", b, s)
    for a, b in _JOIN:
        s = s.replace(a, b)
    return s


def _toks(s: str) -> list[str]:
    return [t for t in norm(s).split() if t not in _STOP]


@lru_cache
def name_index() -> list[tuple[int, str, list[str]]]:
    idx = [(code, v["name"], _toks(v["name"])) for code, v in fund_names().items()]
    for alias, code in manifest().get("aliases", {}).items():
        if code in fund_names() and len(alias.split()) > 1:
            idx.append((code, alias, _toks(alias)))
    return idx


def detect_funds(query: str) -> list[dict]:
    """Return candidate funds sorted best-first: coverage of the fund's distinctive tokens by the query."""
    qt = _toks(query)
    if not qt:
        return []
    qset = set(qt)
    cands = []
    for code, name, nt in name_index():
        if not nt:
            continue
        # AMC token (first token) must be present
        if not any(fuzz.ratio(nt[0], q) >= 90 for q in qset):
            continue
        hits = sum(1 for t in nt if t in qset or any(len(t) > 4 and fuzz.ratio(t, q) >= 88 for q in qset))
        cov = hits / len(nt)
        if cov >= 0.75:
            cands.append({"scheme_code": code, "name": fund_names()[code]["name"], "matched_alias": name,
                          "coverage": round(cov, 3), "matched_tokens": hits})
    cands.sort(key=lambda c: (-c["coverage"], -c["matched_tokens"]))
    # collapse aliases of the same code
    seen, out = set(), []
    for c in cands:
        if c["scheme_code"] not in seen:
            out.append(c)
            seen.add(c["scheme_code"])
    return out


def resolve_fund(query: str) -> dict:
    c = detect_funds(query)
    if not c:
        # AMC mentioned but no specific scheme -> ambiguous (ask which fund) rather than guessing
        q = set(_toks(query))
        amc_hits = [{"scheme_code": code, "name": fund_names()[code]["name"]} for code, name, nt in name_index()
                    if len(nt) >= 2 and nt[0] in q and nt[1] in q]
        if amc_hits:
            return {"status": "ambiguous", "candidates": amc_hits[:8]}
        return {"status": "none", "candidates": []}
    best = c[0]
    ties = [x for x in c if x["coverage"] == best["coverage"] and x["matched_tokens"] == best["matched_tokens"]]
    if len(ties) > 1 and best["coverage"] < 1.0:
        return {"status": "ambiguous", "candidates": ties[:5]}
    if len(ties) > 1:
        # all tokens of several names matched: prefer the longest (most specific) name
        best = max(ties, key=lambda x: len(_toks(x["name"])))
    return {"status": "found", "fund": best, "candidates": c[:5]}
