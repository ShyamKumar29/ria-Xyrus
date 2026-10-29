"""Risk TOLERANCE: does the client want risk? Behavioural questionnaire scored from config."""
from __future__ import annotations

from app.core.settings import risk_config


def questionnaire() -> list[dict]:
    return risk_config()["tolerance"]["questions"]


def score_tolerance(answers: dict[str, str]) -> dict:
    qs = questionnaire()
    total_w, total, components, missing = 0.0, 0.0, [], []
    for q in qs:
        key = answers.get(q["id"])
        if key is None or key not in q["options"]:
            missing.append(q["id"])
            continue
        opt = q["options"][key]
        total += q["weight"] * opt["score"]
        total_w += q["weight"]
        components.append({"question": q["text"], "answer": opt["label"], "score": opt["score"], "weight": q["weight"]})
    score = round(total / total_w, 1) if total_w else 0.0
    return {"score": score, "components": components, "missing": missing,
            "note": "Unanswered questions are excluded and re-weighted." if missing else ""}
