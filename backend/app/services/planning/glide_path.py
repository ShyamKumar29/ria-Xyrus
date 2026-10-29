"""Asset allocation per goal and year: bucket strategic equity, capped by years-to-goal."""
from __future__ import annotations

from app.core.settings import assumptions, fund_config

SMALL_MID = ("equity_mid", "equity_small")


def horizon_cap(years_left: float) -> tuple[float, float]:
    for row in assumptions()["horizon_equity_caps"]:
        if years_left <= row["max_years"]:
            return row["equity_cap"], row["liquid_floor"]
    return 1.0, 0.0


def allocation(bucket: str, years_left: float, age: int) -> dict[str, float]:
    """Sleeve weights (sum to 1) for a goal with `years_left` years to go."""
    a = assumptions()
    cap, liquid_floor = horizon_cap(years_left)
    equity = min(a["bucket_equity"][bucket], cap)
    liquid = max(liquid_floor, 0.0) * (1 - equity)
    debt = 1 - equity - liquid
    split = dict(a["equity_split"][bucket])
    if age >= 60 or years_left <= 7:  # seniors and goals within 7 years: no small/mid satellite
        moved = sum(split.pop(k, 0.0) for k in SMALL_MID)
        split["equity_large_index"] = split.get("equity_large_index", 0.0) + moved
    w = {k: equity * v for k, v in split.items() if v > 0}
    if debt > 1e-9:
        w["debt_core"] = debt
    if liquid > 1e-9:
        w["liquid"] = liquid
    return {k: round(v, 6) for k, v in w.items() if v > 1e-9}


def sleeve_expected_return(sleeve: str) -> float:
    a = assumptions()["expected_returns"]
    sc = fund_config()["sleeves"][sleeve]
    if sc["asset_class"] == "liquid":
        return a["liquid"]["value"]
    eq = sc["equity_share"]
    return eq * a["equity"]["value"] + (1 - eq) * a["debt"]["value"]


def blended_return(weights: dict[str, float], shock: float = 0.0) -> float:
    return sum(w * (sleeve_expected_return(s) + shock) for s, w in weights.items())


def equity_share(weights: dict[str, float]) -> float:
    sl = fund_config()["sleeves"]
    return sum(w * sl[s]["equity_share"] for s, w in weights.items())


def glide_table(bucket: str, years: float, age: int) -> list[dict]:
    rows = []
    n = int(round(years))
    for t in range(n + 1):
        left = years - t
        w = allocation(bucket, left, age + t)
        rows.append({"year": t, "years_left": round(left, 2), "age": age + t,
                     "equity": round(equity_share(w), 4),
                     "liquid": round(w.get("liquid", 0.0), 4),
                     "debt": round(1 - equity_share(w) - w.get("liquid", 0.0), 4),
                     "expected_return": round(blended_return(w), 5), "weights": w})
    return rows
