"""10-year backtest of a recommended mix: month-end NAVs, annual rebalance to target weights, SIP XIRR.

Splicing rule (disclosed): if a fund lacks data for a month, that month's return is the median monthly return of
all screened Direct-Growth funds in the same sleeve that do have data. The number of spliced months per fund is
returned and must be shown wherever the backtest is shown.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from app.core.settings import fund_config
from app.services.portfolio.navdata import load_nav, month_end


def xirr(cashflows: list[tuple[date, float]]) -> float:
    t0 = cashflows[0][0]

    def npv(rate: float) -> float:
        return sum(cf / (1 + rate) ** ((d - t0).days / 365.0) for d, cf in cashflows)

    return float(brentq(npv, -0.99, 10.0))


def _window():
    cfg = fund_config()
    as_of = pd.Timestamp(cfg["snapshot"]["as_of"])
    end = (as_of + pd.offsets.MonthEnd(0)) if as_of.is_month_end else (as_of - pd.offsets.MonthEnd(1))
    start = end - pd.DateOffset(years=cfg["backtest"]["years"])
    return start + pd.offsets.MonthEnd(0), end


def sleeve_proxy_returns(sleeve_codes: list[int]) -> pd.Series:
    start, end = _window()
    rets = {}
    for c in sleeve_codes:
        m = month_end(load_nav(c))
        rets[c] = m.pct_change()
    df = pd.DataFrame(rets)
    idx = pd.date_range(start, end, freq="ME")
    return df.reindex(idx).median(axis=1)


def fund_monthly_returns(code: int, proxy: pd.Series) -> tuple[pd.Series, int]:
    start, end = _window()
    idx = pd.date_range(start, end, freq="ME")
    m = month_end(load_nav(code))
    r = m.pct_change().reindex(idx)
    missing = r.isna() & (r.index > idx[0])
    r = r.where(~missing, proxy.reindex(idx))
    return r.iloc[1:], int(missing.sum())


def run_backtest(weights_by_fund: dict[int, float], proxies: dict[int, pd.Series], sip_monthly: float | None = None,
                 label: str = "") -> dict:
    sip_monthly = sip_monthly or fund_config()["backtest"]["sip_monthly"]
    rets, spliced = {}, {}
    for code in weights_by_fund:
        r, n = fund_monthly_returns(code, proxies[code])
        rets[code], spliced[code] = r, n
    R = pd.DataFrame(rets).fillna(0.0)
    w = pd.Series(weights_by_fund, dtype=float)
    w = w / w.sum()

    # lump-sum path with annual rebalance
    hold = w.copy() * 1.0
    values, sip_hold, sip_values, cfs = [], pd.Series(0.0, index=w.index), [], []
    for i, (dt, row) in enumerate(R.iterrows()):
        if i and i % 12 == 0:
            hold = w * hold.sum()
            sip_hold = w * sip_hold.sum()
        # SIP invested at start of month, then month return applies
        sip_hold = sip_hold + w * sip_monthly
        cfs.append(((dt - pd.offsets.MonthEnd(1) + pd.Timedelta(days=1)).date(), -sip_monthly))
        hold = hold * (1 + row[w.index])
        sip_hold = sip_hold * (1 + row[w.index])
        values.append((dt, hold.sum()))
        sip_values.append((dt, sip_hold.sum()))
    v = pd.Series(dict(values))
    sv = pd.Series(dict(sip_values))
    years = len(v) / 12
    port_ret = v.pct_change().fillna(v.iloc[0] - 1)
    # calendar-year returns for years fully inside the window: Dec(y) / Dec(y-1) - 1
    dec = v[v.index.month == 12]
    cal_ret_full = pd.Series({d.year: float(x / dec.iloc[i - 1] - 1) for i, (d, x) in enumerate(dec.items()) if i > 0})
    final_dt = v.index[-1].date()
    sip_xirr = xirr(cfs + [(final_dt, float(sv.iloc[-1]))])
    dd = float((v / v.cummax() - 1).min())
    return {
        "label": label,
        "start": R.index[0].date().isoformat(), "end": R.index[-1].date().isoformat(), "months": len(R),
        "cagr": round(float(v.iloc[-1] ** (1 / years) - 1), 5),
        "annual_volatility": round(float(port_ret.std() * np.sqrt(12)), 5),
        "max_drawdown_monthly": round(dd, 5),
        "worst_calendar_year": {"year": int(cal_ret_full.idxmin()), "return": round(float(cal_ret_full.min()), 5)}
        if len(cal_ret_full) else None,
        "calendar_year_returns": {int(k): round(float(x), 5) for k, x in cal_ret_full.items()},
        "sip_monthly": sip_monthly, "sip_invested": round(sip_monthly * len(R)), "sip_final_value": round(float(sv.iloc[-1])),
        "sip_xirr": round(sip_xirr, 5),
        "spliced_months": {int(k): int(n) for k, n in spliced.items()},
        "weights": {int(k): round(float(x), 6) for k, x in w.items()},
        "growth_of_1": [{"date": d.date().isoformat(), "value": round(float(x), 5)} for d, x in v.items()],
        "disclaimer": "Past performance may or may not be sustained in future and is not a guarantee of future returns.",
    }
