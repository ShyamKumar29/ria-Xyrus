"""Output filter: every generated text passes here before it can be shown to anyone.

Rewrites guarantee language, appends mandatory disclaimers, labels past performance.
"""
from __future__ import annotations

import re

from app.core.settings import assumptions, guardrail_config

# a negated guarantee ("we do not guarantee", "no adviser can guarantee", "not guaranteed") is compliant language
NEGATED = (r"(?i)\b(no|not|never|cannot|can't|don't|do not|won't|will not)\b(\W+\w+){0,3}?\W+guarantee(d|s)?\b"
           r"|\bnot guaranteed\b|\(not (guaranteed|assured)\)")


def filter_text(text: str) -> dict:
    cfg = guardrail_config()["output_filter"]
    disc = assumptions()["disclaimers"]
    out, changes = text, []
    # "we do not guarantee" is compliant; protect it from the rewrite below
    protect = lambda t: re.sub(NEGATED, lambda m: re.sub(r"(?i)guarantee", "GUAR\u0000", m.group(0)), t)  # noqa: E731
    protected = protect(out)
    for rule in cfg["banned_phrases"]:
        new = protect(re.sub(rule["pattern"], rule["replace"], protected))
        if new != protected:
            changes.append(rule["pattern"])
            protected = new
    out = protected.replace("GUAR\u0000", "guarantee")
    added = []
    for key in cfg["required_disclaimers"]:
        if disc[key].split(".")[0] not in out:
            added.append(disc[key])
    if re.search(cfg["past_performance_trigger"], out) and disc["past_performance"] not in out:
        added.append(disc["past_performance"])
    if added:
        out = out.rstrip() + "\n\n" + "\n".join(added)
    return {"text": out, "rewrites": changes, "disclaimers_added": len(added)}


def contains_guarantee(text: str) -> bool:
    t = re.sub(NEGATED, "", text)
    return bool(re.search(r"(?i)\bguarantee(d|s)?\b|\bassured (return|income)|\brisk[- ]free\b|\bwill (give|deliver|earn) \d", t))
