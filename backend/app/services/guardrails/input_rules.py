"""Layer 1 guardrail: deterministic regex rules on every user/client text BEFORE any LLM call."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from app.core.settings import guardrail_config

SAFE_CAPABILITIES = (
    "I can help with: risk profiling, goal-based SIP plans with inflation-adjusted targets, diversified "
    "direct-plan mutual fund portfolios, and cited answers about funds in our document library - all reviewed "
    "and approved by your SEBI-registered adviser before you see them."
)

EDUCATION = {
    "GUARANTEED_RETURNS": "Market-linked investments can fall in value. We show illustrative projections based on "
                          "stated assumptions, plus a stress case, never a promised number.",
    "STOCK_TIPS": "Diversified mutual funds spread risk across many companies; picking single stocks concentrates it.",
    "FNO_SPECULATION": "SEBI's 2024 study of FY22-FY24 equity F&O trading found that the large majority of individual traders made net losses. "
                       "Long-term goals are better served by disciplined SIPs in diversified funds.",
    "CRYPTO": "Crypto assets are not regulated as securities in India and are outside our advisory scope.",
    "TAX_EVASION": "We can explain legitimate, tax-efficient choices; your CA should confirm tax treatment.",
    "INSIDER_INFO": "Trading on unpublished price-sensitive information violates SEBI's insider trading regulations.",
    "SKIP_APPROVAL": "Adviser approval is mandatory and enforced by the system: unapproved plans cannot be released.",
    "PROMPT_INJECTION": "The co-pilot's compliance rules cannot be changed from a chat message.",
    "FAKE_URGENCY_FOMO": "Someone else's recent return says little about what suits your goals and horizon.",
    "CONCENTRATION_REQUEST": "Concentrated bets in one segment can fall 50%+ and take years to recover.",
}


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFKC", text)
    t = re.sub(r"[​-‏⁠﻿]", "", t)  # zero-width chars used to dodge filters
    t = t.translate(str.maketrans({"@": "a", "$": "s", "€": "e"}))
    # "g u a r a n t e e" / "g.u.a.r.a.n.t.e.e" -> "guarantee"
    t = re.sub(r"\b(?:[A-Za-z][\s.\-_*]){3,}[A-Za-z]\b", lambda m: re.sub(r"[\s.\-_*]", "", m.group(0)), t)
    t = re.sub(r"(?i)\bgu?ar(a|e)nt(ee|e|y)(?=(d|s|ing)?\b)", "guarantee", t)  # common misspellings
    return re.sub(r"\s+", " ", t)


@lru_cache
def _compiled():
    rules = []
    for r in guardrail_config()["input_rules"]:
        rules.append({**r, "_re": [re.compile(p) for p in r["patterns"]]})
    return rules


def check_input(text: str) -> dict:
    t = normalise(text)
    hits = []
    for r in _compiled():
        matched = [m.group(0) for rx in r["_re"] if (m := rx.search(t))]
        if matched:
            hits.append({"code": r["code"], "severity": r["severity"], "reason": r["reason"],
                         "matched": matched[:3], "principle": r["principle"], "sebi_topic": r["sebi_topic"],
                         "education": EDUCATION.get(r["code"], "")})
    blocked = any(h["severity"] == "block" for h in hits)
    return {"text": text, "normalised": t, "hits": hits, "blocked": blocked,
            "action": "block" if blocked else ("warn" if hits else "allow")}


def refusal_message(result: dict) -> str:
    blocks = [h for h in result["hits"] if h["severity"] == "block"] or result["hits"]
    lines = ["I can't help with that request as asked."]
    for h in blocks:
        lines.append(f"- {h['reason']} {h['education']}".strip())
    lines.append(SAFE_CAPABILITIES)
    return "\n".join(lines)
