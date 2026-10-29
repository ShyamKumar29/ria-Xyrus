"""Conflict rule: final = min(capacity, tolerance), then explicit behavioural caps. Computed per goal."""
from __future__ import annotations

from app.core.settings import risk_config
from app.schemas.client import ClientInput, GoalType
from app.services.profiling.capacity import score_capacity
from app.services.profiling.tolerance import score_tolerance

CONFLICT_RULE = (
    "final risk score = min(capacity, tolerance). If tolerance exceeds capacity by 25+ points, capacity binds "
    "and the adviser is prompted to educate the client. If capacity exceeds tolerance by 25+ points, tolerance "
    "binds (never auto-raised) and the adviser is prompted to discuss the cost of being too conservative. "
    "Explicit behavioural caps (F&O loss history, retiree income dependence) are applied afterwards."
)


def bucket_names() -> list[str]:
    return [b["name"] for b in risk_config()["buckets"]]


def score_to_bucket(score: float) -> str:
    for b in risk_config()["buckets"]:
        if score < b["max"]:
            return b["name"]
    return risk_config()["buckets"][-1]["name"]


def _cap_bucket(bucket: str, max_bucket: str) -> str:
    names = bucket_names()
    return names[min(names.index(bucket), names.index(max_bucket))]


def profile_client(c: ClientInput) -> dict:
    cfg = risk_config()
    tol = score_tolerance(c.tolerance_answers)
    gap = cfg["conflict_gap"]
    caps = []
    for cap_name, cap in cfg["behavioural_caps"].items():
        if all(getattr(c, k) == v for k, v in cap["applies_if"].items()):
            caps.append({"name": cap_name, "max_bucket": cap["max_bucket"], "reason": cap["reason"]})

    goals = []
    for g in c.goals:
        cap = score_capacity(c, g.years)
        final = min(cap["score"], tol["score"])
        bucket = score_to_bucket(final)
        applied_caps = []
        for bc in caps:
            nb = _cap_bucket(bucket, bc["max_bucket"])
            if nb != bucket:
                applied_caps.append({**bc, "from": bucket, "to": nb})
                bucket = nb
        flags = []
        if tol["score"] - cap["score"] >= gap:
            flags.append("TOLERANCE_EXCEEDS_CAPACITY")
        if cap["score"] - tol["score"] >= gap and g.type not in (GoalType.emergency,):
            flags.append("UNDER_INVESTED_VS_CAPACITY")
        goals.append({
            "goal": g.name, "goal_type": g.type.value, "horizon_years": g.years,
            "capacity": cap, "tolerance_score": tol["score"], "final_score": round(final, 1),
            "binding": "capacity" if cap["score"] < tol["score"] else "tolerance",
            "bucket": bucket, "behavioural_caps_applied": applied_caps, "flags": flags,
        })

    # Client-level view uses the longest-horizon goal (the "core" profile shown on the dashboard).
    core = max(goals, key=lambda x: x["horizon_years"]) if goals else None
    return {
        "tolerance": tol,
        "conflict_rule": CONFLICT_RULE,
        "behavioural_caps": caps,
        "per_goal": goals,
        "core_bucket": core["bucket"] if core else None,
        "core_capacity": core["capacity"]["score"] if core else None,
    }
