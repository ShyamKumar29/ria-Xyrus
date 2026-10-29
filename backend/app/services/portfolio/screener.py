"""Deterministic fund screener: static filters (AUM, TER) -> history metrics -> percentile scoring -> shortlist.

Stage 1 (quantitative, all from AMFI data): rolling 3y return median, % of rolling windows beating the sleeve
median, max drawdown, TER, AUM; index funds: tracking error vs peer-median (Nifty 50 TRI not in our snapshot,
so the cross-sectional median daily return of all Nifty 50 index funds is the benchmark proxy - disclosed).
Stage 2: manager tenure from factsheets (data/processed/fund_facts.yaml) for the stage-1 top N.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from app.core.settings import PROCESSED_DIR, fund_config
from app.services.portfolio.navdata import load_nav, month_end


def _cagr(a: float, b: float, years: float) -> float:
    return (b / a) ** (1 / years) - 1 if a > 0 and years > 0 else np.nan


def _max_drawdown(s: pd.Series) -> float:
    if s.empty:
        return np.nan
    return float((s / s.cummax() - 1).min())


def trailing_returns(s: pd.Series) -> dict:
    out = {}
    if s.empty:
        return out
    end = s.index[-1]
    for y in (1, 3, 5, 10):
        start = end - pd.DateOffset(years=y)
        if s.index[0] <= start:
            a = s[s.index <= start].iloc[-1]
            out[f"cagr_{y}y"] = round(_cagr(a, s.iloc[-1], y), 5)
    return out


def compute_metrics(sleeve: str, codes: list[int]) -> pd.DataFrame:
    cfg = fund_config()
    sc = cfg["scoring"]
    as_of = pd.Timestamp(cfg["snapshot"]["as_of"])
    lb_start = as_of - pd.DateOffset(years=sc["lookback_years"])
    win = sc["rolling_window_years"] * 12

    navs = {c: load_nav(c) for c in codes}
    navs = {c: s for c, s in navs.items() if len(s) > 30}
    rolling = {}
    for c, s in navs.items():
        m = month_end(s[s.index >= lb_start - pd.DateOffset(years=sc["rolling_window_years"])])
        rr = (m / m.shift(win)) ** (12 / win) - 1
        rolling[c] = rr[rr.index >= lb_start].dropna()
    roll_df = pd.DataFrame(rolling)
    cat_median = roll_df.median(axis=1)

    te = {}
    if fund_config()["sleeves"][sleeve].get("is_index"):
        rets = pd.DataFrame({c: s.pct_change() for c, s in navs.items()})
        rets = rets[rets.index >= as_of - pd.DateOffset(years=3)]
        bench = rets.median(axis=1)
        for c in rets:
            d = (rets[c] - bench).dropna()
            te[c] = float(d.std() * np.sqrt(250)) if len(d) > 250 else np.nan

    rows = []
    for c, s in navs.items():
        rr = rolling.get(c, pd.Series(dtype=float))
        beat = (rr > cat_median.reindex(rr.index)).mean() if len(rr) else np.nan
        hist_years = (s.index[-1] - s.index[0]).days / 365.25
        rows.append({
            "scheme_code": c, "history_years": round(hist_years, 2),
            "nav_start_date": s.index[0].date().isoformat(), "nav_end_date": s.index[-1].date().isoformat(),
            "rolling_median": float(rr.median()) if len(rr) else np.nan,
            "rolling_windows": int(len(rr)),
            "pct_windows_beat_category": float(beat) if beat == beat else np.nan,
            "max_drawdown": _max_drawdown(s[s.index >= lb_start]),
            "tracking_error": te.get(c, np.nan),
            **trailing_returns(s),
        })
    return pd.DataFrame(rows)


def _pct_rank(x: pd.Series, higher_better: bool) -> pd.Series:
    r = x.rank(pct=True, ascending=higher_better)
    return r.fillna(0.0)


def score_sleeve(sleeve: str, df: pd.DataFrame) -> pd.DataFrame:
    cfg = fund_config()
    sc_s = cfg["sleeves"][sleeve]
    w = cfg["scoring"]["weights_index"] if sc_s.get("is_index") else (
        cfg["scoring"]["weights_debt"] if sc_s["asset_class"] in ("debt", "liquid") else cfg["scoring"]["weights_active"])
    df = df.copy()
    df["pass_history"] = df["history_years"] >= sc_s["min_history_years"]
    elig = df[df["pass_static"] & df["pass_history"]].copy()
    orient = {"rolling_median": True, "pct_windows_beat_category": True, "aum_cr": True,
              "ter_direct_pct": False, "tracking_error": False}
    ranks = {}
    for k in w:
        col = {"ter": "ter_direct_pct", "aum": "aum_cr"}.get(k, k)
        if col == "max_drawdown":
            ranks[k] = _pct_rank(elig[col], higher_better=True)  # drawdowns are negative: closer to 0 is better
        else:
            ranks[k] = _pct_rank(elig[col], higher_better=orient[col])
        elig[f"rank_{k}"] = ranks[k].round(4)
    elig["score"] = sum(w[k] * ranks[k] for k in w).round(4) if len(elig) else []
    df = df.merge(elig[["scheme_code", "score"] + [f"rank_{k}" for k in w]], on="scheme_code", how="left")
    df["eligible"] = df["score"].notna()
    df["weights_used"] = str(w)
    return df.sort_values(["eligible", "score"], ascending=[False, False])


def load_fund_facts() -> dict:
    fp = PROCESSED_DIR / "fund_facts.yaml"
    if not fp.exists():
        return {}
    return yaml.safe_load(fp.read_text()) or {}


def shortlist(scored: pd.DataFrame) -> dict:
    """Stage 2: among stage-1 top N, require documented manager tenure >= min where documents exist; take top K."""
    cfg = fund_config()["scoring"]
    facts = load_fund_facts()
    out = {}
    for sleeve, sub in scored[scored["eligible"]].groupby("sleeve"):
        top = sub.sort_values("score", ascending=False).head(cfg["stage2_top_n"])
        picks = []
        for _, r in top.iterrows():
            f = facts.get(int(r["scheme_code"]), {})
            tenure = f.get("manager_tenure_years")
            ok = tenure is None or sleeve == "equity_large_index" or tenure >= cfg["manager_tenure_min_years"]
            picks.append({
                "scheme_code": int(r["scheme_code"]), "scheme_name": r["scheme_name"], "amc": r["amc"],
                "score": float(r["score"]), "ter_direct_pct": float(r["ter_direct_pct"]), "aum_cr": round(float(r["aum_cr"]), 1),
                "rolling_median": None if pd.isna(r["rolling_median"]) else round(float(r["rolling_median"]), 4),
                "pct_windows_beat_category": None if pd.isna(r["pct_windows_beat_category"]) else round(float(r["pct_windows_beat_category"]), 3),
                "max_drawdown": None if pd.isna(r["max_drawdown"]) else round(float(r["max_drawdown"]), 4),
                "tracking_error": None if pd.isna(r["tracking_error"]) else round(float(r["tracking_error"]), 5),
                "history_years": float(r["history_years"]),
                "manager_tenure_years": tenure, "manager_tenure_source": f.get("manager_tenure_source"),
                "has_documents": bool(f.get("docs")),
                "stage2_pass": ok,
            })
        # prefer funds that pass stage 2 and have documents in the RAG corpus (so research answers can be cited)
        picks.sort(key=lambda p: (not p["stage2_pass"], not p["has_documents"], -p["score"]))
        out[sleeve] = picks[: cfg["shortlist_per_sleeve"]]
        out[sleeve + "__considered"] = picks
    return out
