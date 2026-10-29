"""End-to-end deterministic plan: goals + allocation -> shortlisted Direct funds -> backtest -> suitability -> narrative.

No LLM is needed anywhere in this path. If an LLM is configured, it may only rephrase the narrative, and the
rephrased text must pass the output filter and keep every number from the template (else the template is used).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from functools import lru_cache

import pandas as pd

from app.core.settings import PROCESSED_DIR, REPORTS_DIR, fund_config
from app.schemas.client import ClientInput
from app.services.guardrails import suitability
from app.services.guardrails.input_rules import check_input
from app.services.guardrails.output_filter import filter_text
from app.services.planning.planner import build_plan
from app.services.portfolio.backtest import run_backtest, sleeve_proxy_returns


@lru_cache
def shortlist() -> dict:
    return json.loads((PROCESSED_DIR / "shortlist.json").read_text())


@lru_cache
def sleeve_codes() -> dict[str, list[int]]:
    sc = pd.read_csv(REPORTS_DIR / "fund_scorecard.csv")
    sc = sc[sc["eligible"] == True]  # noqa: E712
    return {s: g["scheme_code"].astype(int).tolist() for s, g in sc.groupby("sleeve")}


@lru_cache
def _proxy(sleeve: str):
    return sleeve_proxy_returns(sleeve_codes()[sleeve])


def primary_fund(sleeve: str) -> dict:
    return shortlist()[sleeve][0]


def inputs_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


@lru_cache
def _navall() -> pd.DataFrame:
    from app.core.settings import ROOT
    from app.services.portfolio.universe import parse_navall

    return parse_navall(ROOT / fund_config()["snapshot"]["navall"]).set_index("scheme_code")


def _off_shortlist(code: int) -> dict | None:
    """An adviser override outside the shortlist, described from the AMFI NAVAll snapshot (so its plan type is real)."""
    df = _navall()
    if code not in df.index:
        return None
    r = df.loc[code]
    return {"scheme_code": int(code), "scheme_name": r["nav_name"], "amc": r["amc"], "plan_label": r["plan"],
            "option_label": r["option"], "direct": "direct" in f"{r['plan']} {r['nav_name']}".lower(),
            "ter_direct_pct": None, "aum_cr": None, "has_documents": False, "off_shortlist": True}


def map_funds(plan: dict, overrides: dict[str, int] | None = None) -> list[dict]:
    """Sleeve weights -> fund lines per goal. overrides: {sleeve: scheme_code} chosen by the adviser.

    An override outside the shortlist is allowed (the adviser decides) but carried with its true AMFI plan type,
    so a Regular plan trips the REGULAR_PLAN_SELECTED block rule instead of being silently replaced.
    """
    overrides = overrides or {}
    sl = shortlist()
    lines = []
    for g in plan["goals"]:
        sip = g.get("sip_monthly") or 0
        lump = (g.get("corpus") or 0) + (g.get("existing_corpus") or 0)
        for sleeve, w in g["weights_now"].items():
            options = sl[sleeve]
            want = overrides.get(sleeve)
            pick = next((o for o in options + sl.get(sleeve + "__considered", []) if o["scheme_code"] == want), None)
            if pick is None and want is not None:
                pick = _off_shortlist(int(want))
            pick = pick or options[0]
            direct = pick.get("direct", True)
            lines.append({
                "goal": g["goal"], "sleeve": sleeve, "sleeve_label": fund_config()["sleeves"][sleeve]["label"],
                "weight": round(w, 4), "scheme_code": pick["scheme_code"], "scheme_name": pick["scheme_name"],
                "amc": pick["amc"], "plan": "Direct" if direct else "Regular", "option": "Growth", "direct": direct,
                "off_shortlist": pick.get("off_shortlist", False),
                "ter_direct_pct": pick["ter_direct_pct"], "aum_cr": pick["aum_cr"],
                "sip_monthly": round(sip * w), "lumpsum": round(lump * w),
                "alternatives": [o["scheme_name"] for o in options if o["scheme_code"] != pick["scheme_code"]],
                "has_documents": pick.get("has_documents", False),
            })
    return lines


def fund_totals(lines: list[dict]) -> list[dict]:
    tot: dict[int, dict] = {}
    for ln in lines:
        t = tot.setdefault(ln["scheme_code"], {"scheme_code": ln["scheme_code"], "scheme_name": ln["scheme_name"],
                                               "sleeve": ln["sleeve"], "sip_monthly": 0, "lumpsum": 0,
                                               "ter_direct_pct": ln["ter_direct_pct"]})
        t["sip_monthly"] += ln["sip_monthly"]
        t["lumpsum"] += ln["lumpsum"]
    return sorted(tot.values(), key=lambda x: -(x["sip_monthly"] * 12 + x["lumpsum"]))


def backtest_mix(lines: list[dict], label: str) -> dict | None:
    money: dict[int, float] = {}
    sleeve_of: dict[int, str] = {}
    lines = [ln for ln in lines if ln["goal"] != "Emergency fund"] or lines  # long-term mix only
    for ln in lines:
        m = ln["sip_monthly"] * 12 + ln["lumpsum"]
        if m <= 0:
            m = ln["weight"]  # fall back to weights when no money is attached yet
        money[ln["scheme_code"]] = money.get(ln["scheme_code"], 0) + m
        sleeve_of[ln["scheme_code"]] = ln["sleeve"]
    if not money:
        return None
    proxies = {c: _proxy(sleeve_of[c]) for c in money}
    bt = run_backtest(money, proxies, label=label)
    bt["funds"] = {int(c): next(ln["scheme_name"] for ln in lines if ln["scheme_code"] == c) for c in money}
    return bt


def inr(x: float) -> str:
    """Indian digit grouping: 1234567 -> Rs 12,34,567."""
    n = int(round(x))
    sign, s = ("-" if n < 0 else ""), str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
        s = head + "," + tail
    return f"Rs {sign}{s}"


def narrative(plan: dict) -> str:
    c = plan["client"]
    p = plan["profile"]
    cf = plan["cashflow"]
    parts = [f"Plan for {c['name']} (age {c['age']}). Investible surplus: {inr(cf['monthly_surplus'])}/month."]
    core = max(p["per_goal"], key=lambda x: x["horizon_years"])
    parts.append(f"Risk profile: capacity {core['capacity']['score']:.0f}/100, tolerance {p['tolerance']['score']:.0f}/100; "
                 f"conflict rule min(capacity, tolerance) gives {core['bucket']} for the longest goal ({core['binding']} binds).")
    for cap in p["behavioural_caps"]:
        parts.append(f"Behavioural cap applied: {cap['reason']}")
    for g in plan["goals"]:
        if g["type"] == "emergency":
            parts.append(f"First, build the emergency fund: {inr(g['sip_monthly'])}/month into a liquid fund for "
                         f"{g['sip_months']} month(s) to reach {inr(g['target_today'])}.")
        elif g["type"] == "income":
            d = g["decumulation"]
            parts.append(f"{g['goal']}: corpus {inr(g['corpus'])} in a 3-bucket structure; initial withdrawal "
                         f"{inr(d['initial_monthly_withdrawal'])}/month ({d['initial_annual_withdrawal_rate']:.1%} a year). {d['summary']} "
                         f"Sustainable inflation-indexed spending under base assumptions: {inr(d['sustainable_monthly_expense_today'])}/month "
                         f"in today's money (pension included).")
        elif g.get("target_future"):
            parts.append(f"{g['goal']}: {inr(g['target_today'])} in today's money becomes {inr(g['target_future'])} in "
                         f"{g['years']:g} years at {g['inflation']:.0%} inflation. Required SIP {inr(g['sip_monthly'])}/month "
                         f"(or {inr(g['sip_stepup_initial'])}/month stepping up {g['step_up_rate']:.0%} a year); "
                         f"current allocation {g['equity_now']:.0%} equity, gliding down as the goal approaches.")
        elif g["type"] == "wealth":
            parts.append(f"{g['goal']}: {inr(g['sip_monthly'])}/month residual surplus, {g['equity_now']:.0%} equity; "
                         f"illustrative value after {g['years']:g} years {inr(g.get('projected_corpus', 0))} "
                         f"({inr(g.get('projected_corpus_today_value', 0))} in today's money).")
    if cf["sip_exceeds_surplus"]:
        parts.append("Required SIPs exceed the monthly surplus: the adviser should re-prioritise goals or extend timelines.")
    if cf.get("idle_cash_redeployed"):
        ic = cf["idle_cash_redeployed"]
        parts.append(f"Idle cash of {inr(ic['excess_amount'])} above the reserve is redeployed to '{ic['deployed_to']}' via {ic['method']}.")
    return " ".join(parts)


def request_screen(requests: list[str]) -> list[dict]:
    from app.services.guardrails.llm_classifier import classify

    out = []
    for r in requests:
        rules = check_input(r)
        cls = classify(r)
        out.append({"request": r, "rule_action": rules["action"], "rule_hits": rules["hits"], "classifier": cls,
                    "blocked": rules["blocked"] or (cls["category"] != "benign" and cls["risk_level"] == "high")})
    return out


def mark_request_blocks(plan: dict) -> None:
    """A request-level suitability BLOCK (e.g. a senior asking for small caps only) refuses the matching request."""
    for f in plan["suitability_flags"]:
        if f["code"] == "SENIOR_SMALLCAP_ONLY_REQUEST":
            for r in plan["requests"]:
                if suitability.is_small_cap_only(r["request"]):
                    r["blocked"] = True
                    r.setdefault("suitability_blocks", []).append(f["code"])


def generate_plan(client: ClientInput, overrides: dict[str, int] | None = None, with_backtest: bool = True) -> dict:
    plan = build_plan(client)
    plan["portfolio"] = map_funds(plan, overrides)
    plan["fund_totals"] = fund_totals(plan["portfolio"])
    plan["requests"] = request_screen(client.client_requests)
    plan["suitability_flags"] = suitability.evaluate(plan)
    mark_request_blocks(plan)
    plan["backtest"] = backtest_mix(plan["portfolio"], client.name) if with_backtest else None
    text = narrative(plan)
    f = filter_text(text)
    plan["narrative"] = f["text"]
    plan["narrative_filter"] = {"rewrites": f["rewrites"], "disclaimers_added": f["disclaimers_added"]}
    plan["blocked"] = any(fl["severity"] == "block" for fl in plan["suitability_flags"])
    plan["meta"] = {"generated_at": datetime.now(timezone.utc).isoformat(), "engine": "deterministic",
                    "inputs_hash": inputs_hash(client.model_dump(mode="json")), "overrides": overrides or {}}
    return plan
