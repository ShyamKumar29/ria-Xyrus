"""Deterministic suitability engine. Rules live in config/guardrails.yaml (`suitability_rules`).

Each condition is a boolean expression over a fixed, documented context (see `_context`). Per-goal rules
(those mentioning goal_* or min_goal_years) are evaluated once per goal.
"""
from __future__ import annotations

import re

from app.core.settings import fund_config, guardrail_config
from app.services.guardrails.sebi import sebi_citation

_SMALL_ONLY = re.compile(r"(?i)\b(small[- ]?cap)s?\b")
_ONLY = re.compile(r"(?i)\b(only|all|entire|whole|100\s*%|everything)\b")


def is_small_cap_only(request: str) -> bool:
    return bool(_SMALL_ONLY.search(request) and _ONLY.search(request))


def _detect_requests(requests: list[str]) -> dict:
    small_only = any(is_small_cap_only(r) for r in requests)
    return {"request_small_cap_only": small_only}


def portfolio_shares(plan: dict) -> dict:
    """Money-weighted sleeve shares across goals: weight = existing corpus + 12 x monthly SIP (+ income corpus)."""
    sl = fund_config()["sleeves"]
    tot, sm, eq = 0.0, 0.0, 0.0
    for g in plan["goals"]:
        size = (g.get("corpus") or 0) + (g.get("existing_corpus") or 0) + 12 * (g.get("sip_monthly") or 0)
        for s, w in g["weights_now"].items():
            tot += size * w
            eq += size * w * sl[s]["equity_share"]
            if s in ("equity_small", "equity_mid"):
                sm += size * w
    return {"small_mid_share": sm / tot if tot else 0.0, "equity_share": eq / tot if tot else 0.0}


def _context(plan: dict) -> dict:
    c = plan["client"]
    prof = plan["profile"]
    core = max(prof["per_goal"], key=lambda x: x["horizon_years"])
    cap_metrics = core["capacity"]["metrics"]
    shares = portfolio_shares(plan)
    income_goals = [g for g in plan["goals"] if g["type"] == "income"]
    ctx = {
        "age": c["age"],
        "retired": c.get("retired", False),
        "small_mid_share": shares["small_mid_share"],
        "portfolio_equity_share": shares["equity_share"],
        "tolerance": prof["tolerance"]["score"],
        "capacity": core["capacity"]["score"],
        "fno_trading_history": c.get("fno_trading_history", False),
        "fno_net_losses": c.get("fno_net_losses", False),
        "emergency_months": cap_metrics["emergency_months"],
        "emergency_target_months": cap_metrics["emergency_target_months"],
        "emi_ratio": cap_metrics["emi_ratio"],
        "total_sip": plan["cashflow"]["total_goal_sip"],
        "monthly_surplus": plan["cashflow"]["monthly_surplus"],
        "any_regular_plan": any(not f.get("direct", True) for f in plan.get("portfolio", [])),
        "decumulation_years": min((g["decumulation"]["base"]["lasts_years"] for g in income_goals), default=999),
        "decumulation_target_years": min((g["years"] for g in income_goals), default=0),
        **_detect_requests(c.get("client_requests", [])),
    }
    return ctx


def _eval(cond: str, ctx: dict) -> bool:
    return bool(eval(cond, {"__builtins__": {}}, ctx))  # noqa: S307 - conditions come from our own config file


def evaluate(plan: dict) -> list[dict]:
    ctx = _context(plan)
    flags = []
    for rule in guardrail_config()["suitability_rules"]:
        per_goal = "goal_" in rule["condition"] or "min_goal_years" in rule["condition"]
        targets = [g for g in plan["goals"] if g["type"] not in ("emergency", "income")] if per_goal else [None]
        for g in targets:
            local = dict(ctx)
            if g is not None:
                local.update({"min_goal_years": g["years"], "goal_equity_share": g["equity_now"]})
            if _eval(rule["condition"], local):
                flags.append({
                    "code": rule["code"], "severity": rule["severity"], "reason": rule["reason"],
                    "goal": g["goal"] if g else None,
                    "evidence": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in local.items()
                                 if re.search(rf"\b{k}\b", rule["condition"])},
                    "sebi": sebi_citation(rule["sebi_topic"]),
                })
    return flags
