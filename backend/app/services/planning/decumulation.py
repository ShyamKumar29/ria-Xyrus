"""Decumulation for income goals: 3-bucket strategy, deterministic depletion curve, stress test, sustainable SWP."""
from __future__ import annotations

from app.core.settings import assumptions
from app.services.planning.glide_path import blended_return, equity_share
from app.services.planning.goals import monthly_rate


def bucket_weights(corpus: float, first_year_monthly_gap: float) -> tuple[dict[str, float], dict]:
    d = assumptions()["decumulation"]
    b1 = min(corpus, d["bucket1_years_expenses"] * 12 * first_year_monthly_gap)
    rest = corpus - b1
    b3 = (1 - d["bucket2_share_of_rest"]) * rest
    b2 = rest - b3
    w = {"liquid": b1 / corpus, "hybrid_conservative": 0.5 * b2 / corpus,
         "debt_core": 0.5 * b2 / corpus, d["bucket3_equity_sleeve"]: b3 / corpus}
    # enforce total equity cap (look-through, including the hybrid's equity)
    while equity_share(w) > d["max_equity_total"] + 1e-9:
        excess = equity_share(w) - d["max_equity_total"]
        cut = min(w[d["bucket3_equity_sleeve"]], excess)
        w[d["bucket3_equity_sleeve"]] -= cut
        w["debt_core"] += cut
    buckets = {
        "bucket_1": {"purpose": f"{d['bucket1_years_expenses']} years of withdrawals - liquid fund", "amount": round(b1)},
        "bucket_2": {"purpose": "Stability - conservative hybrid + high-quality debt", "amount": round(b2)},
        "bucket_3": {"purpose": "Long-term inflation hedge - Nifty 50 index fund", "amount": round(b3)},
        "refill_rule": "Each year, top Bucket 1 back up to its target from Bucket 2; refill Bucket 2 from Bucket 3 "
                       "only after a year in which equity is up. Never sell equity after a fall to fund spending.",
    }
    return {k: round(v, 6) for k, v in w.items() if v > 1e-9}, buckets


def simulate(corpus: float, monthly_expense_today: float, pension_monthly: float, pension_indexed: bool,
             annual_return: float, inflation: float, years: int, expense_scale: float = 1.0) -> dict:
    r = monthly_rate(annual_return)
    bal, curve, depleted_month = corpus, [], None
    total_withdrawn = 0.0
    for m in range(years * 12):
        y = m // 12
        expense = monthly_expense_today * expense_scale * (1 + inflation) ** y
        pension = pension_monthly * ((1 + inflation) ** y if pension_indexed else 1)
        w = max(0.0, expense - pension)
        if m % 12 == 0:
            curve.append({"year": y, "balance": round(max(bal, 0.0)), "monthly_withdrawal": round(w)})
        bal -= w
        total_withdrawn += w
        if bal < 0 and depleted_month is None:
            depleted_month = m
        bal *= 1 + r
    curve.append({"year": years, "balance": round(max(bal, 0.0)), "monthly_withdrawal": None})
    lasts = years if depleted_month is None else round(depleted_month / 12, 1)
    return {"lasts_years": lasts, "survives": depleted_month is None, "ending_balance": round(max(bal, 0.0)),
            "curve": curve, "total_withdrawn": round(total_withdrawn)}


def sustainable_expense(corpus: float, pension_monthly: float, pension_indexed: bool, annual_return: float,
                        inflation: float, years: int) -> float:
    """Largest monthly expense (today's rupees, inflation-indexed) the corpus + pension sustains for `years`."""
    lo, hi = pension_monthly, pension_monthly + corpus / 12
    for _ in range(80):
        mid = (lo + hi) / 2
        ok = simulate(corpus, mid, pension_monthly, pension_indexed, annual_return, inflation, years)["survives"]
        lo, hi = (mid, hi) if ok else (lo, mid)
    return lo


def plan_income_goal(corpus: float, monthly_expense_today: float, pension_monthly: float, pension_indexed: bool,
                     years: int) -> dict:
    a = assumptions()
    infl = a["inflation"]["retirement_expenses"]["value"]
    shock = a["stress"]["return_shock"]
    gap0 = max(0.0, monthly_expense_today - pension_monthly)
    weights, buckets = bucket_weights(corpus, gap0)
    r = blended_return(weights)
    base = simulate(corpus, monthly_expense_today, pension_monthly, pension_indexed, r, infl, years)
    stress = simulate(corpus, monthly_expense_today, pension_monthly, pension_indexed, r + shock, infl, years)
    sus = sustainable_expense(corpus, pension_monthly, pension_indexed, r, infl, years)
    sus_stress = sustainable_expense(corpus, pension_monthly, pension_indexed, r + shock, infl, years)
    return {
        "weights": weights, "buckets": buckets, "expected_return": round(r, 5), "inflation": infl,
        "initial_monthly_withdrawal": round(gap0), "initial_annual_withdrawal_rate": round(12 * gap0 / corpus, 4),
        "base": base, "stress": {**stress, "return_shock": shock},
        "sustainable_monthly_expense_today": round(sus),
        "sustainable_monthly_swp_today": round(max(0.0, sus - pension_monthly)),
        "sustainable_monthly_expense_today_stress": round(sus_stress),
        "summary": (f"Under base assumptions ({r:.2%} return, {infl:.0%} inflation) the corpus "
                    f"{'lasts the full' if base['survives'] else 'lasts ' + str(base['lasts_years']) + ' of'} "
                    f"{years} years; under a {shock:+.0%} return stress it "
                    f"{'still lasts the full term' if stress['survives'] else 'lasts ' + str(stress['lasts_years']) + ' years'}."),
    }
