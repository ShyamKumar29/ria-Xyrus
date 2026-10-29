"""Builds the full deterministic plan for a client: profile -> goals -> allocation -> funds -> suitability."""
from __future__ import annotations

import math

from app.core.settings import assumptions
from app.schemas.client import ClientInput, Goal, GoalType
from app.services.planning import decumulation as dec
from app.services.planning.glide_path import allocation, blended_return, equity_share, glide_table
from app.services.planning.goals import (
    future_cost,
    fv_lumpsum,
    fv_unit_sip,
    monthly_rate,
    retirement_corpus_needed,
    sip_required_constant,
)
from app.services.profiling.capacity import emergency_target_months
from app.services.profiling.resolver import profile_client

EMERGENCY_MAX_BUILD_MONTHS = 24


def _rates_path(bucket: str, months: int, age: int, shock: float = 0.0) -> list[float]:
    rates = []
    for m in range(months):
        years_left = (months - m) / 12
        w = allocation(bucket, years_left, age + m // 12)
        rates.append(monthly_rate(blended_return(w, shock)))
    return rates


def _emergency_goal(c: ClientInput) -> Goal | None:
    target_months = emergency_target_months(c)
    target = target_months * (c.expenses_monthly + c.emi_monthly)
    if c.emergency_fund >= target:
        return None
    return Goal(name="Emergency fund", type=GoalType.emergency, years=1, target_today=target, priority=0)


def build_plan(c: ClientInput) -> dict:
    a = assumptions()
    goals = list(c.goals)
    if not any(g.type == GoalType.emergency for g in goals):
        eg = _emergency_goal(c)
        if eg:
            goals.insert(0, eg)
            c = c.model_copy(update={"goals": goals})
    # Idle cash above the emergency reserve is redeployed (via STP) into the longest accumulation goal.
    idle_cash = None
    reserve = emergency_target_months(c) * (c.expenses_monthly + c.emi_monthly)
    accum = [g for g in goals if g.type in (GoalType.retirement, GoalType.wealth, GoalType.education)]
    if c.emergency_fund > 1.5 * reserve and accum:
        excess = c.emergency_fund - reserve
        tgt = max(accum, key=lambda g: g.years)
        goals = [g.model_copy(update={"existing_corpus": g.existing_corpus + excess}) if g is tgt else g for g in goals]
        c = c.model_copy(update={"goals": goals, "emergency_fund": reserve})
        idle_cash = {"excess_amount": round(excess), "reserve_kept": round(reserve), "deployed_to": tgt.name,
                     "method": "Systematic Transfer Plan from a liquid fund over 6-12 months to limit timing risk"}
    profile = profile_client(c)
    by_goal = {p["goal"]: p for p in profile["per_goal"]}
    surplus = c.monthly_surplus
    step_up = a["sip"]["step_up_rate"]
    shock = a["stress"]["return_shock"]

    results, ef_build_months, committed = [], 0, 0.0
    # 1) emergency fund first
    for g in sorted(goals, key=lambda g: (g.type != GoalType.emergency, g.priority)):
        prof = by_goal[g.name]
        bucket = prof["bucket"]
        if g.type == GoalType.emergency:
            target = g.target_today or emergency_target_months(c) * (c.expenses_monthly + c.emi_monthly)
            gap = max(0.0, target - c.emergency_fund)
            build = 0 if gap == 0 else min(EMERGENCY_MAX_BUILD_MONTHS, max(1, math.ceil(gap / max(surplus, 1))))
            monthly = gap / build if build else 0.0
            ef_build_months = build
            results.append({
                "goal": g.name, "type": g.type.value, "bucket": "Conservative", "years": build / 12,
                "target_today": round(target), "target_future": round(target), "existing_corpus": round(c.emergency_fund),
                "gap": round(gap), "sip_monthly": round(monthly), "sip_stepup_initial": round(monthly),
                "sip_months": build, "starts_after_months": 0,
                "weights_now": {"liquid": 1.0}, "equity_now": 0.0, "expected_return_now": a["expected_returns"]["liquid"]["value"],
                "glide_path": [], "note": f"Build {emergency_target_months(c)} months of expenses+EMI in a liquid fund "
                                          f"over {build} month(s) before long-term SIPs start.",
            })
            continue
        if g.type == GoalType.income:
            corpus = g.corpus or 0.0
            d = dec.plan_income_goal(corpus, g.monthly_expense_today or 0.0, g.pension_monthly or 0.0,
                                     g.pension_indexed, int(round(g.years)))
            results.append({
                "goal": g.name, "type": g.type.value, "bucket": bucket, "years": g.years,
                "corpus": round(corpus), "monthly_expense_today": g.monthly_expense_today,
                "pension_monthly": g.pension_monthly, "sip_monthly": 0, "sip_stepup_initial": 0,
                "weights_now": d["weights"], "equity_now": round(equity_share(d["weights"]), 4),
                "expected_return_now": d["expected_return"], "decumulation": d, "glide_path": [],
            })
            continue

        infl_key = g.inflation_key if g.inflation_key in a["inflation"] else "general"
        infl = a["inflation"][infl_key]["value"]
        start_after = ef_build_months if g.type != GoalType.emergency else 0
        months = max(1, int(round(g.years * 12)) - start_after)
        rates_full = _rates_path(bucket, int(round(g.years * 12)), c.age)
        rates_sip = rates_full[start_after:] if start_after < len(rates_full) else rates_full[-1:]
        fv_existing = fv_lumpsum(g.existing_corpus, rates_full)

        if g.type == GoalType.retirement:
            exp_at_ret = future_cost(g.monthly_expense_today or 0.0, infl, g.years)
            post_ret = blended_return(allocation("Conservative", 100, 60))
            target_future = retirement_corpus_needed(exp_at_ret, g.years_in_retirement or 25, post_ret, infl)
            target_today = target_future / (1 + infl) ** g.years
            extra = {"monthly_expense_today": g.monthly_expense_today,
                     "monthly_expense_at_retirement": round(exp_at_ret),
                     "years_in_retirement": g.years_in_retirement or 25,
                     "post_retirement_return_assumed": round(post_ret, 4)}
        elif g.target_today is not None:
            target_today = g.target_today
            target_future = future_cost(target_today, infl, g.years)
            extra = {}
        else:  # open-ended wealth goal: funded with residual surplus later
            target_today, target_future, extra = None, None, {}

        weights_now = allocation(bucket, g.years, c.age)
        r_now = blended_return(weights_now)
        if target_future is not None:
            gap = max(0.0, target_future - fv_existing)
            sip = gap / fv_unit_sip(rates_sip) if gap else 0.0
            sip_su = gap / fv_unit_sip(rates_sip, step_up) if gap else 0.0
            sip_formula = sip_required_constant(gap, r_now, months)
            stress_rates = _rates_path(bucket, int(round(g.years * 12)), c.age, shock)[start_after:] or rates_sip
            sip_stress = gap / fv_unit_sip(stress_rates) if gap else 0.0
        else:
            gap = sip = sip_su = sip_formula = sip_stress = None
        committed += sip or 0.0
        results.append({
            "goal": g.name, "type": g.type.value, "bucket": bucket, "years": g.years,
            "inflation": infl, "inflation_key": infl_key,
            "target_today": None if target_today is None else round(target_today),
            "target_future": None if target_future is None else round(target_future),
            "existing_corpus": round(g.existing_corpus), "existing_corpus_fv": round(fv_existing),
            "gap": None if gap is None else round(gap),
            "sip_monthly": None if sip is None else round(sip),
            "sip_stepup_initial": None if sip_su is None else round(sip_su), "step_up_rate": step_up,
            "sip_constant_return_formula": None if sip_formula is None else round(sip_formula),
            "sip_monthly_stress": None if sip_stress is None else round(sip_stress),
            "sip_months": months, "starts_after_months": start_after,
            "weights_now": weights_now, "equity_now": round(equity_share(weights_now), 4),
            "expected_return_now": round(r_now, 5),
            "glide_path": [{k: v for k, v in row.items() if k != "weights"} for row in glide_table(bucket, g.years, c.age)],
            **extra,
        })

    # 2) open-ended wealth goals absorb the residual surplus (after emergency build-up)
    residual = max(0.0, surplus - committed)
    wealth = [r for r in results if r["type"] == "wealth" and r["sip_monthly"] is None]
    for r in wealth:
        share = residual / len(wealth)
        g = next(x for x in goals if x.name == r["goal"])
        rates = _rates_path(r["bucket"], int(round(g.years * 12)), c.age)[r["starts_after_months"]:]
        proj = share * fv_unit_sip(rates) + r["existing_corpus_fv"]
        proj_su = share * fv_unit_sip(rates, step_up) + r["existing_corpus_fv"]
        infl = r["inflation"]
        r.update({"sip_monthly": round(share), "sip_stepup_initial": round(share),
                  "projected_corpus": round(proj), "projected_corpus_stepup": round(proj_su),
                  "projected_corpus_today_value": round(proj / (1 + infl) ** g.years),
                  "note": "Open-ended wealth goal funded with the residual monthly surplus."})
        committed += share

    total_sip = sum((r["sip_monthly"] or 0) for r in results if r["type"] != "emergency")
    total_sip_su = sum((r["sip_stepup_initial"] or 0) for r in results if r["type"] != "emergency")
    ef = next((r for r in results if r["type"] == "emergency"), None)
    return {
        "client": c.model_dump(mode="json"),
        "profile": profile,
        "goals": results,
        "cashflow": {
            "monthly_income": c.total_income, "monthly_expenses": c.expenses_monthly, "monthly_emi": c.emi_monthly,
            "monthly_surplus": round(surplus),
            "emergency_build_monthly": ef["sip_monthly"] if ef else 0,
            "emergency_build_months": ef["sip_months"] if ef else 0,
            "total_goal_sip": round(total_sip), "total_goal_sip_stepup_initial": round(total_sip_su),
            "sip_exceeds_surplus": total_sip > surplus + 1, "sip_stepup_exceeds_surplus": total_sip_su > surplus + 1,
            "idle_cash_redeployed": idle_cash,
        },
        "assumptions": {
            "inflation": {k: v["value"] for k, v in a["inflation"].items()},
            "expected_returns": {k: v["value"] for k, v in a["expected_returns"].items()},
            "step_up_rate": step_up, "stress_shock": shock, "snapshot_date": a["snapshot_date"],
        },
        "disclaimers": a["disclaimers"],
    }
