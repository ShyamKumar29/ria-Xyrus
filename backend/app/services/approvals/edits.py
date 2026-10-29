"""Adviser edits -> new plan JSON (re-mapped funds, re-run suitability, re-run backtest) + human-readable diff."""
from __future__ import annotations

from app.schemas.client import ClientInput
from app.services.guardrails import suitability
from app.services.guardrails.output_filter import filter_text
from app.services.planning.glide_path import blended_return, equity_share
from app.services.planning.plan_service import backtest_mix, fund_totals, generate_plan, map_funds, narrative


def apply_edits(client: ClientInput, prev: dict, edits: dict) -> dict:
    overrides = {**prev.get("meta", {}).get("overrides", {}), **(edits.get("fund_overrides") or {})}
    plan = generate_plan(client, overrides=overrides, with_backtest=False)
    gw = edits.get("goal_weights") or prev.get("meta", {}).get("goal_weights") or {}
    for g in plan["goals"]:
        if g["goal"] in gw:
            w = {k: float(v) for k, v in gw[g["goal"]].items() if float(v) > 0}
            tot = sum(w.values())
            g["weights_now"] = {k: round(v / tot, 6) for k, v in w.items()}
            g["equity_now"] = round(equity_share(g["weights_now"]), 4)
            g["expected_return_now"] = round(blended_return(g["weights_now"]), 5)
            g["adviser_edited"] = True
            g["note"] = ((g.get("note") or "") + " Allocation edited by adviser; SIP amounts were computed for the "
                         "engine's glide path and should be reviewed.").strip()
    plan["portfolio"] = map_funds(plan, overrides)
    plan["fund_totals"] = fund_totals(plan["portfolio"])
    plan["suitability_flags"] = suitability.evaluate(plan)
    plan["blocked"] = any(f["severity"] == "block" for f in plan["suitability_flags"])
    plan["backtest"] = backtest_mix(plan["portfolio"], client.name)
    f = filter_text(narrative(plan) + (f" Adviser note: {edits['note']}" if edits.get("note") else ""))
    plan["narrative"] = f["text"]
    plan["meta"]["overrides"] = overrides
    plan["meta"]["goal_weights"] = gw
    plan["meta"]["engine"] = "deterministic+adviser_edits"
    return plan


def diff_plans(old: dict, new: dict) -> list[dict]:
    def lines(p):
        return {(ln["goal"], ln["sleeve"]): ln for ln in p.get("portfolio", [])}

    a, b = lines(old), lines(new)
    out = []
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k), b.get(k)
        if x and not y:
            out.append({"goal": k[0], "sleeve": k[1], "change": "removed", "from": x["scheme_name"]})
        elif y and not x:
            out.append({"goal": k[0], "sleeve": k[1], "change": "added", "to": y["scheme_name"], "weight": y["weight"]})
        else:
            if x["scheme_code"] != y["scheme_code"]:
                out.append({"goal": k[0], "sleeve": k[1], "change": "fund", "from": x["scheme_name"], "to": y["scheme_name"]})
            if abs(x["weight"] - y["weight"]) > 1e-4:
                out.append({"goal": k[0], "sleeve": k[1], "change": "weight", "from": x["weight"], "to": y["weight"]})
    fa = {f["code"] for f in old.get("suitability_flags", [])}
    fb = {f["code"] for f in new.get("suitability_flags", [])}
    for c in sorted(fb - fa):
        out.append({"change": "flag_raised", "code": c})
    for c in sorted(fa - fb):
        out.append({"change": "flag_cleared", "code": c})
    return out
