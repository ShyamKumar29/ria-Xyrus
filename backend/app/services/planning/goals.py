"""Goal math. Pure functions, unit-tested against hand calculations (tests/test_planning_math.py)."""
from __future__ import annotations

from collections.abc import Sequence


def monthly_rate(annual: float) -> float:
    """Effective monthly rate equivalent to an annual compounded rate."""
    return (1 + annual) ** (1 / 12) - 1


def future_cost(today_cost: float, inflation: float, years: float) -> float:
    """FV = today_cost x (1 + inflation)^years"""
    return today_cost * (1 + inflation) ** years


def sip_required_constant(fv_gap: float, annual_return: float, months: int) -> float:
    """Annuity-due SIP: SIP = FV x r / (((1+r)^n - 1) x (1+r)),  r = monthly rate."""
    if fv_gap <= 0 or months <= 0:
        return 0.0
    r = monthly_rate(annual_return)
    if r == 0:
        return fv_gap / months
    return fv_gap * r / (((1 + r) ** months - 1) * (1 + r))


def fv_unit_sip(monthly_rates: Sequence[float], step_up: float = 0.0) -> float:
    """FV at the end of the last month of Rs 1/month invested at the START of each month (annuity due),
    with month-specific rates (glide path) and an optional annual step-up of the instalment."""
    fv = 0.0
    for m, r in enumerate(monthly_rates):
        instalment = (1 + step_up) ** (m // 12)
        fv = (fv + instalment) * (1 + r)
    return fv


def fv_lumpsum(amount: float, monthly_rates: Sequence[float]) -> float:
    fv = amount
    for r in monthly_rates:
        fv *= 1 + r
    return fv


def retirement_corpus_needed(monthly_expense_at_start: float, years_in_retirement: float,
                             annual_return: float, inflation: float) -> float:
    """PV at retirement of inflation-indexed monthly withdrawals (start of month) for N years."""
    months = int(round(years_in_retirement * 12))
    r = monthly_rate(annual_return)
    # withdrawals step up once a year with inflation
    pv, w = 0.0, monthly_expense_at_start
    for m in range(months):
        if m and m % 12 == 0:
            w *= 1 + inflation
        pv += w / (1 + r) ** m
    return pv
