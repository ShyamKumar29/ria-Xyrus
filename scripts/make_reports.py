"""Regenerate every report number from data/raw + config. Offline; deterministic. Called by scripts/reproduce.py.

Outputs (reports/):
  plans/<persona>.json                full deterministic plan per persona (goals, glide paths, funds, flags, backtest)
  persona_plans.csv                   one row per persona x goal: bucket, horizon, target, SIP flat / step-up
  backtests/<persona>.csv|.png        10-year monthly growth of Rs 1 for the persona's long-term fund mix
  backtests/bucket_<bucket>.csv       same for the five model portfolios (20-year-horizon allocation)
  backtest_summary.csv                CAGR, volatility, max drawdown, worst calendar year, SIP XIRR for all of the above
  model_portfolios.png                growth of Rs 1, five model portfolios
  cpi_summary.json                    India CPI inflation averages from the World Bank file
  assumptions_vs_history.csv          each return/inflation assumption next to realised history in our data
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
warnings.filterwarnings("ignore")

from app.core.settings import RAW_DIR, REPORTS_DIR, SEED, assumptions, risk_config  # noqa: E402
from app.schemas.client import ClientInput  # noqa: E402
from app.services.planning.glide_path import allocation  # noqa: E402
from app.services.planning.plan_service import _proxy, generate_plan, primary_fund  # noqa: E402
from app.services.portfolio.backtest import run_backtest  # noqa: E402

np.random.seed(SEED)
BT_KEYS = ("start", "end", "months", "cagr", "annual_volatility", "max_drawdown_monthly", "sip_monthly",
           "sip_invested", "sip_final_value", "sip_xirr")


def _growth_csv(bt: dict, path: Path) -> None:
    pd.DataFrame(bt["growth_of_1"]).to_csv(path, index=False)


def _bt_row(name: str, kind: str, bt: dict) -> dict:
    row = {"portfolio": name, "kind": kind, **{k: bt.get(k) for k in BT_KEYS}}
    row["worst_calendar_year"] = bt["worst_calendar_year"]["year"]
    row["worst_calendar_year_return"] = bt["worst_calendar_year"]["return"]
    row["spliced_months_max"] = max(bt["spliced_months"].values()) if bt.get("spliced_months") else 0
    row["funds"] = "; ".join(f"{c}:{w:.3f}" for c, w in bt["weights"].items())
    return row


def _plot(series: dict[str, list[dict]], title: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=120)
    for label, g in series.items():
        d = pd.DataFrame(g)
        ax.plot(pd.to_datetime(d["date"]), d["value"], label=label, linewidth=1.6)
    ax.set_title(title, fontsize=11)
    ax.set_ylabel("Growth of Rs 1 (log scale)")
    ax.set_yscale("log")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8, frameon=False)
    ax.text(0.01, -0.16, "Past performance does not guarantee future results. Source: AMFI NAV history; see reports/manifest.json",
            transform=ax.transAxes, fontsize=7, color="#555")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def personas() -> tuple[list[dict], list[dict]]:
    (REPORTS_DIR / "plans").mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "backtests").mkdir(parents=True, exist_ok=True)
    rows, bts = [], []
    for p in yaml.safe_load((ROOT / "eval" / "personas.yaml").read_text())["personas"]:
        plan = generate_plan(ClientInput(**p["input"]))
        plan["meta"].pop("generated_at", None)  # keep the file byte-stable across runs
        (REPORTS_DIR / "plans" / f"{p['id']}.json").write_text(json.dumps(plan, indent=2, default=str, ensure_ascii=False))
        for g in plan["goals"]:
            d = g.get("decumulation") or {}
            rows.append({"persona": p["id"], "core_bucket": plan["profile"]["core_bucket"],
                         "tolerance": plan["profile"]["tolerance"]["score"], "goal": g["goal"], "type": g["type"],
                         "goal_bucket": g.get("bucket"), "years": g["years"], "target_today": g.get("target_today"),
                         "target_future": g.get("target_future"), "existing_corpus": g.get("existing_corpus"),
                         "sip_monthly": g.get("sip_monthly"), "sip_stepup_initial": g.get("sip_stepup_initial"),
                         "sip_monthly_stress": g.get("sip_monthly_stress"), "equity_now": g.get("equity_now"),
                         "corpus_lasts_years": (d.get("base") or {}).get("lasts_years"),
                         "corpus_lasts_years_stress": (d.get("stress") or {}).get("lasts_years"),
                         "sustainable_monthly_expense_today": d.get("sustainable_monthly_expense_today"),
                         "monthly_surplus": plan["cashflow"]["monthly_surplus"],
                         "total_goal_sip": plan["cashflow"]["total_goal_sip"],
                         "flags": ",".join(f["code"] for f in plan["suitability_flags"])})
        bt = plan.get("backtest")
        if bt:
            _growth_csv(bt, REPORTS_DIR / "backtests" / f"{p['id']}.csv")
            _plot({p["label"]: bt["growth_of_1"]}, f"{p['label']}: 10-year backtest of the proposed fund mix",
                  REPORTS_DIR / "backtests" / f"{p['id']}.png")
            bts.append(_bt_row(p["id"], "persona", bt))
    pd.DataFrame(rows).to_csv(REPORTS_DIR / "persona_plans.csv", index=False)
    return rows, bts


def model_portfolios() -> list[dict]:
    out, series = [], {}
    for bucket in risk_config()["buckets"]:
        name = bucket if isinstance(bucket, str) else bucket["name"]
        w = allocation(name, 20, 35)
        money = {primary_fund(s)["scheme_code"]: v for s, v in w.items()}
        proxies = {primary_fund(s)["scheme_code"]: _proxy(s) for s in w}
        bt = run_backtest(money, proxies, label=name)
        slug = name.lower().replace(" ", "_")
        _growth_csv(bt, REPORTS_DIR / "backtests" / f"bucket_{slug}.csv")
        series[name] = bt["growth_of_1"]
        out.append(_bt_row(f"bucket_{slug}", "model_portfolio", bt) | {"allocation": json.dumps(w)})
    _plot(series, "Model portfolios (20-year-horizon allocation): 10-year backtest", REPORTS_DIR / "model_portfolios.png")
    return out


def cpi_summary() -> dict:
    raw = json.loads((RAW_DIR / "worldbank_india_cpi_inflation.json").read_text())
    s = pd.Series({int(r["date"]): r["value"] for r in raw[1] if r["value"] is not None}).sort_index() / 100
    last = int(s.index.max())

    def avg(n: int) -> float:
        return round(float(s.loc[last - n + 1:last].mean()), 5)

    def geo(n: int) -> float:
        x = s.loc[last - n + 1:last]
        return round(float(np.prod(1 + x) ** (1 / len(x)) - 1), 5)

    out = {"source": "World Bank WDI FP.CPI.TOTL.ZG (Inflation, consumer prices, annual %), India",
           "file": "data/raw/worldbank_india_cpi_inflation.json", "last_updated": raw[0].get("lastupdated"),
           "latest_year": last, "latest_value": round(float(s.loc[last]), 5),
           "avg_5y": avg(5), "avg_10y": avg(10), "avg_20y": avg(20), "geomean_10y": geo(10), "geomean_20y": geo(20),
           "max_20y": {"year": int(s.loc[last - 19:].idxmax()), "value": round(float(s.loc[last - 19:].max()), 5)},
           "series": {int(k): round(float(v), 5) for k, v in s.loc[last - 19:].items()}}
    (REPORTS_DIR / "cpi_summary.json").write_text(json.dumps(out, indent=2))
    return out


def assumptions_vs_history(cpi: dict) -> pd.DataFrame:
    a = assumptions()
    sc = pd.read_csv(REPORTS_DIR / "fund_scorecard.csv")
    sc = sc[sc["eligible"] == True]  # noqa: E712
    rows = []

    def sleeve_hist(sleeve: str, col: str) -> tuple[float | None, int]:
        x = sc.loc[sc["sleeve"] == sleeve, col].dropna()
        return (round(float(x.median()), 5) if len(x) else None), int(len(x))

    def add(assumption, value, sleeve, col, label):
        h, n = sleeve_hist(sleeve, col)
        rows.append({"assumption": assumption, "assumed": value, "history_metric": label,
                     "history_value": h, "n_funds": n, "gap_pp": round((value - h) * 100, 2) if h is not None else None,
                     "source": f"reports/fund_scorecard.csv (median {col} of eligible {sleeve} funds; AMFI NAV history)"})

    eq = a["expected_returns"]["equity"]["value"]
    add("expected_returns.equity", eq, "equity_large_index", "cagr_10y", "Nifty 50 index funds, median 10y CAGR")
    add("expected_returns.equity", eq, "equity_large_index", "cagr_5y", "Nifty 50 index funds, median 5y CAGR")
    add("expected_returns.equity", eq, "equity_flexi", "cagr_10y", "Flexi-cap funds, median 10y CAGR")
    add("expected_returns.debt", a["expected_returns"]["debt"]["value"], "debt_core", "cagr_10y",
        "Corporate bond / Banking & PSU funds, median 10y CAGR")
    add("expected_returns.debt", a["expected_returns"]["debt"]["value"], "debt_core", "cagr_5y",
        "Corporate bond / Banking & PSU funds, median 5y CAGR")
    add("expected_returns.liquid", a["expected_returns"]["liquid"]["value"], "liquid", "cagr_10y", "Liquid funds, median 10y CAGR")
    add("expected_returns.liquid", a["expected_returns"]["liquid"]["value"], "liquid", "cagr_5y", "Liquid funds, median 5y CAGR")
    inf = a["inflation"]["general"]["value"]
    for k, label in (("avg_10y", "India CPI, 10y average"), ("avg_20y", "India CPI, 20y average")):
        rows.append({"assumption": "inflation.general", "assumed": inf, "history_metric": label, "history_value": cpi[k],
                     "n_funds": None, "gap_pp": round((inf - cpi[k]) * 100, 2), "source": "reports/cpi_summary.json"})
    df = pd.DataFrame(rows)
    df.to_csv(REPORTS_DIR / "assumptions_vs_history.csv", index=False)
    return df


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    rows, bts = personas()
    bts += model_portfolios()
    pd.DataFrame(bts).to_csv(REPORTS_DIR / "backtest_summary.csv", index=False)
    cpi = cpi_summary()
    avh = assumptions_vs_history(cpi)
    print(f"plans: {len({r['persona'] for r in rows})} personas, {len(rows)} goals; backtests: {len(bts)}")
    print(f"CPI {cpi['latest_year']}: 10y avg {cpi['avg_10y']:.2%}, 20y avg {cpi['avg_20y']:.2%}")
    print(avh[["assumption", "assumed", "history_metric", "history_value", "n_funds"]].to_string(index=False))


if __name__ == "__main__":
    main()
