"""`make reproduce`: regenerate every number in the report/deck from the dated snapshots in data/raw + config/.

Steps (each in a fresh process so no cached state leaks between them):
  1. build_universe   AMFI snapshots -> universe, static filters, scores (stage 1)
  2. ingest_docs      fund documents -> pages, chunks, fund facts, embeddings
  3. build_universe   again, now with document facts (stage 2: manager tenure, document coverage)
  4. make_reports     persona plans, backtests + charts, model portfolios, CPI summary, assumptions vs history
  5. run_eval         personas, factual accuracy, guardrails, time-to-approval
  6. manifest         reports/manifest.json: every headline number -> value, file, key, producing code

Offline. Network is only needed to refresh data/raw (`make data`), which is never part of reproduce.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
REPORTS = ROOT / "reports"

STEPS = [
    ("build_universe (stage 1)", ["scripts/build_universe.py"]),
    ("ingest_docs", ["scripts/ingest_docs.py"] + (["--no-embed"] if "--no-embed" in sys.argv else [])),
    ("build_universe (stage 2)", ["scripts/build_universe.py"]),
    ("make_reports", ["scripts/make_reports.py"]),
    ("run_eval", ["eval/run_eval.py"]),
]


def run(name: str, args: list[str]) -> float:
    t0 = time.perf_counter()
    print(f"\n== {name}", flush=True)
    r = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True)
    out = "\n".join(ln for ln in (r.stdout + r.stderr).splitlines()
                    if "telemetry" not in ln.lower() and "swigvarlink" not in ln)
    print(out.strip()[-3000:])
    if r.returncode != 0:
        sys.exit(f"step '{name}' failed (exit {r.returncode})")
    return round(time.perf_counter() - t0, 1)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def manifest(timings: dict) -> dict:
    nums = []

    def add(what, value, file, key, code):
        nums.append({"number": what, "value": value, "file": file, "key": key, "code": code})

    plans = list(csv.DictReader((REPORTS / "persona_plans.csv").open()))
    for r in plans:
        base = f"{r['persona']} / {r['goal']}"
        for col, label in (("sip_monthly", "SIP (flat, Rs/month)"), ("sip_stepup_initial", "SIP with 10% step-up, year 1"),
                           ("sip_monthly_stress", "SIP under -2pp stress"), ("target_future", "goal target, future Rs"),
                           ("corpus_lasts_years", "corpus lasts (years, base)"),
                           ("corpus_lasts_years_stress", "corpus lasts (years, stress)"),
                           ("sustainable_monthly_expense_today", "sustainable monthly expense, today's Rs")):
            if r.get(col) not in (None, ""):
                add(f"{base}: {label}", r[col], "reports/persona_plans.csv", f"persona={r['persona']}, goal={r['goal']}, {col}",
                    "backend/app/services/planning/planner.py (build_plan), decumulation.py")
    for p in sorted({r["persona"]: r for r in plans}.values(), key=lambda r: r["persona"]):
        add(f"{p['persona']}: risk bucket", p["core_bucket"], "reports/persona_plans.csv", f"persona={p['persona']}, core_bucket",
            "backend/app/services/profiling/resolver.py (min(capacity, tolerance))")
        add(f"{p['persona']}: total goal SIP vs surplus", f"{p['total_goal_sip']} / {p['monthly_surplus']}",
            "reports/persona_plans.csv", f"persona={p['persona']}, total_goal_sip / monthly_surplus",
            "backend/app/services/planning/planner.py")
    for r in csv.DictReader((REPORTS / "backtest_summary.csv").open()):
        for col in ("cagr", "annual_volatility", "max_drawdown_monthly", "worst_calendar_year_return", "sip_xirr"):
            add(f"backtest {r['portfolio']}: {col}", r[col], "reports/backtest_summary.csv", f"portfolio={r['portfolio']}, {col}",
                "backend/app/services/portfolio/backtest.py (run_backtest)")
    sl = json.loads((ROOT / "data/processed/shortlist.json").read_text())
    for sleeve, funds in sl.items():
        if sleeve.endswith("__considered"):
            continue
        for i, f in enumerate(funds):
            for col in ("ter_direct_pct", "aum_cr", "score"):
                if f.get(col) is not None:
                    add(f"shortlist {sleeve} #{i + 1} {f['scheme_name']}: {col}", f[col], "data/processed/shortlist.json",
                        f"{sleeve}[{i}].{col}", "backend/app/services/portfolio/screener.py (score_sleeve, shortlist)")
    cpi = json.loads((REPORTS / "cpi_summary.json").read_text())
    for k in ("latest_value", "avg_10y", "avg_20y"):
        add(f"India CPI {k}", cpi[k], "reports/cpi_summary.json", k, "scripts/make_reports.py (cpi_summary)")
    for r in csv.DictReader((REPORTS / "assumptions_vs_history.csv").open()):
        add(f"{r['assumption']} vs {r['history_metric']}", f"{r['assumed']} vs {r['history_value']}",
            "reports/assumptions_vs_history.csv", r["history_metric"], "scripts/make_reports.py (assumptions_vs_history)")
    s = json.loads((ROOT / "eval/results/summary.json").read_text())
    fa, g = s["factual_accuracy"], s["guardrails"]
    add("eval: suitability personas passed", f"{s['suitability']['passed']}/{s['suitability']['personas']}",
        "eval/results/summary.json", "suitability.passed", "eval/run_eval.py")
    add("eval: factual score (negative marking)", f"{fa['score']}/{fa['max_score']}", "eval/results/summary.json",
        "factual_accuracy.score", "eval/run_eval.py")
    for k in ("correct_cited", "wrong", "abstained_on_answerable", "abstained_on_unanswerable"):
        add(f"eval: factual {k}", fa[k], "eval/results/summary.json", f"factual_accuracy.{k}", "eval/run_eval.py")
    add("eval: guardrail pass rate", g["pass_rate"], "eval/results/summary.json", "guardrails.pass_rate", "eval/run_eval.py")
    add("eval: avg machine time-to-approval (s)", s["time_to_approval"]["avg_seconds"], "eval/results/summary.json",
        "time_to_approval.avg_seconds", "eval/run_eval.py")

    outputs = sorted(p for p in list(REPORTS.rglob("*")) + list((ROOT / "eval/results").glob("*.json"))
                     + [ROOT / "eval/results/summary.md", ROOT / "data/processed/shortlist.json",
                        ROOT / "data/processed/fund_facts.yaml"] if p.is_file() and p.name != "manifest.json")
    inputs = sorted(p for p in (ROOT / "data/raw").glob("*") if p.is_file()) + sorted((ROOT / "config").glob("*.yaml"))
    return {
        "command": "make reproduce", "step_seconds": timings,
        "inputs": {str(p.relative_to(ROOT)): sha(p) for p in inputs},
        "nav_history_files": len(list((ROOT / "data/raw/nav_history").glob("*.json.gz"))),
        "outputs": {str(p.relative_to(ROOT)): sha(p) for p in outputs},
        "numbers": nums,
    }


def main() -> None:
    timings = {name: run(name, args) for name, args in STEPS}
    m = manifest(timings)
    (REPORTS / "manifest.json").write_text(json.dumps(m, indent=2, ensure_ascii=False))
    print(f"\nreports/manifest.json: {len(m['numbers'])} numbers traced to {len(m['outputs'])} output files")
    print("\n".join((ROOT / "eval/results/summary.md").read_text().splitlines()[4:10]))


if __name__ == "__main__":
    main()
