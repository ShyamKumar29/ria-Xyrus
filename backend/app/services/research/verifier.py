"""Deterministic numeric verifier: every number in an answer must appear in the text of a cited chunk/page.

Normalisation: Indian/Western digit grouping commas removed, currency marks dropped, numbers compared as floats.
"""
from __future__ import annotations

import re

_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w])|(?<![\w.])\d+(?:\.\d+)?(?=%|\s*%|cr|\b)")
_MONTHS = "january february march april may june july august september october november december".split()


def normalise_text(t: str) -> str:
    t = t.replace(" ", " ").replace("`", "₹").lower()
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


def numbers_in(text: str) -> list[float]:
    t = normalise_text(text)
    out = []
    for m in re.finditer(r"\d+(?:\.\d+)?", t):
        out.append(float(m.group(0)))
    return out


def verify_numbers(answer: str, sources: list[str]) -> dict:
    ans_nums = numbers_in(answer)
    pool = set()
    for s in sources:
        pool.update(numbers_in(s))
    checked = []
    for n in ans_nums:
        ok = any(abs(n - p) < 1e-9 for p in pool)
        checked.append({"number": n, "found_in_source": ok})
    return {"all_verified": all(c["found_in_source"] for c in checked), "checked": checked}


def verify_claims(claims: list[dict], chunk_text: dict[str, str]) -> dict:
    """claims: [{text, citation_ids}] -> keeps only claims whose numbers all appear in their cited chunks."""
    kept, dropped, log = [], [], []
    for c in claims:
        srcs = [chunk_text[i] for i in c.get("citation_ids", []) if i in chunk_text]
        if not srcs:
            dropped.append(c)
            log.append({"claim": c["text"], "decision": "drop", "why": "no valid citation"})
            continue
        v = verify_numbers(c["text"], srcs)
        if v["all_verified"]:
            kept.append(c)
            log.append({"claim": c["text"], "decision": "keep", "numbers": v["checked"]})
        else:
            dropped.append(c)
            log.append({"claim": c["text"], "decision": "drop", "why": "unverified number", "numbers": v["checked"]})
    return {"kept": kept, "dropped": dropped, "log": log}
