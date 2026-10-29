"""Rebuild universe -> static filters -> history metrics -> scores -> shortlist. Offline (uses data/raw snapshots).

Outputs:
  data/processed/universe.csv            every Direct-Growth open-ended scheme with sleeve, AUM, TER
  reports/fund_scorecard.csv             every screened fund in every sleeve with all metrics, ranks, score
  data/processed/shortlist.json          final 1-2 funds per sleeve (+ stage-2 considered list)
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
warnings.filterwarnings("ignore")

from app.core.settings import PROCESSED_DIR, REPORTS_DIR, fund_config  # noqa: E402
from app.services.portfolio.screener import compute_metrics, score_sleeve, shortlist  # noqa: E402
from app.services.portfolio.universe import apply_static_filters, build_universe  # noqa: E402


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    uni = build_universe()
    uni.to_csv(PROCESSED_DIR / "universe.csv", index=False)
    f = apply_static_filters(uni)
    scored = []
    for sleeve in fund_config()["sleeves"]:
        sub = f[f["sleeve"] == sleeve]
        m = compute_metrics(sleeve, sub.loc[sub["pass_static"], "scheme_code"].tolist())
        merged = sub.merge(m, on="scheme_code", how="left")
        merged["history_years"] = merged["history_years"].fillna(0)
        scored.append(score_sleeve(sleeve, merged))
    sc = pd.concat(scored, ignore_index=True)
    cols = ["sleeve", "scheme_code", "scheme_name", "amc", "category", "aum_cr", "ter_direct_pct", "ter_date",
            "pass_aum", "pass_ter", "pass_static", "history_years", "pass_history", "eligible", "score",
            "rolling_median", "rolling_windows", "pct_windows_beat_category", "max_drawdown", "tracking_error",
            "cagr_1y", "cagr_3y", "cagr_5y", "cagr_10y", "nav_start_date", "nav_end_date"]
    cols += [c for c in sc.columns if c.startswith("rank_")]
    sc[[c for c in cols if c in sc.columns]].to_csv(REPORTS_DIR / "fund_scorecard.csv", index=False)
    sl = shortlist(sc)
    (PROCESSED_DIR / "shortlist.json").write_text(json.dumps(sl, indent=2, default=str))
    for s in fund_config()["sleeves"]:
        print(f"{s:22s} considered={len(sl.get(s + '__considered', []))} ->",
              [p["scheme_name"] for p in sl.get(s, [])])


if __name__ == "__main__":
    main()
