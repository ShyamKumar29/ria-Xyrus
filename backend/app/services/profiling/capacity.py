"""Risk CAPACITY: can the client afford to take risk? Rule-based, weights in config/risk_profiling.yaml."""
from __future__ import annotations

from app.core.settings import assumptions, risk_config
from app.schemas.client import ClientInput


def _band(value: float, bands: list[list[float]], inclusive: bool = False) -> float:
    for upper, score in bands:
        if (value <= upper) if inclusive else (value < upper):
            return float(score)
    return float(bands[-1][1])


def emergency_target_months(c: ClientInput) -> int:
    ef = assumptions()["emergency_fund"]
    if c.retired:
        return ef["months_retiree"]
    if c.income_stability.value in ("business_irregular", "trading_income"):
        return ef["months_irregular_income"]
    return ef["months_default"]


def score_capacity(c: ClientInput, horizon_years: float) -> dict:
    cfg = risk_config()["capacity"]
    w = cfg["weights"]
    monthly_outgo = c.expenses_monthly + c.emi_monthly
    ef_months = c.emergency_fund / monthly_outgo if monthly_outgo else 99.0
    target = emergency_target_months(c)
    emi_ratio = c.emi_monthly / c.total_income if c.total_income else 1.0
    surplus_ratio = c.monthly_surplus / c.total_income if c.total_income else 0.0

    subs = {
        "age": (_band(c.age, cfg["age_bands"], inclusive=True), f"Age {c.age}"),
        "horizon": (_band(horizon_years, cfg["horizon_bands"]), f"Goal horizon {horizon_years:g} years"),
        "income_stability": (float(cfg["income_stability"][c.income_stability.value]),
                             f"Income type: {c.income_stability.value.replace('_', ' ')}"),
        "emi_ratio": (_band(emi_ratio, cfg["emi_ratio_bands"]), f"EMI is {emi_ratio:.0%} of income"),
        "dependants": (float(cfg["dependants_scores"][min(c.dependants, len(cfg["dependants_scores"]) - 1)]),
                       f"{c.dependants} dependant(s)"),
        "emergency_fund": (
            float(cfg["emergency_fund"]["full"] if ef_months >= target
                  else cfg["emergency_fund"]["half"] if ef_months >= target / 2 else cfg["emergency_fund"]["low"]),
            f"Emergency fund covers {ef_months:.1f} of {target} target months"),
        "surplus_ratio": (_band(surplus_ratio, cfg["surplus_ratio_bands"]),
                          f"Investible surplus is {surplus_ratio:.0%} of income"),
    }
    total = sum(w[k] * v[0] for k, v in subs.items())
    return {
        "score": round(total, 1),
        "components": [{"factor": k, "score": v[0], "weight": w[k], "reason": v[1]} for k, v in subs.items()],
        "metrics": {"emergency_months": round(ef_months, 2), "emergency_target_months": target,
                    "emi_ratio": round(emi_ratio, 4), "surplus_ratio": round(surplus_ratio, 4)},
    }
