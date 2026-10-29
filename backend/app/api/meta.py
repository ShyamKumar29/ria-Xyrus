from __future__ import annotations

import json

import pandas as pd
import yaml
from fastapi import APIRouter, HTTPException

from app.core.settings import EVAL_DIR, REPORTS_DIR, assumptions, fund_config, risk_config
from app.services.guardrails.input_rules import check_input
from app.services.guardrails.llm_classifier import classify
from app.services.planning.plan_service import shortlist
from app.services.profiling.resolver import CONFLICT_RULE

router = APIRouter(tags=["meta"])


@router.get("/meta")
def get_meta() -> dict:
    a = assumptions()
    return {
        "questionnaire": risk_config()["tolerance"]["questions"],
        "conflict_rule": CONFLICT_RULE,
        "income_stability": list(risk_config()["capacity"]["income_stability"].keys()),
        "assumptions": {
            "inflation": a["inflation"], "expected_returns": a["expected_returns"], "step_up_rate": a["sip"]["step_up_rate"],
            "stress": a["stress"], "snapshot_date": a["snapshot_date"],
        },
        "disclaimers": a["disclaimers"],
        "sleeves": {k: v["label"] for k, v in fund_config()["sleeves"].items()},
        "data_freshness": _freshness(),
    }


def _freshness() -> dict:
    from app.services.research.ingest import manifest

    snap = fund_config()["snapshot"]
    docs = manifest()["documents"]
    return {"nav_as_of": snap["as_of"], "ter_file": snap["ter"], "aum_file": snap["aum"],
            "documents": len(docs), "document_dates": sorted({str(d["doc_date"]) for d in docs})}


@router.get("/reports/model-portfolios")
def model_portfolios() -> list[dict]:
    """The five risk-bucket model portfolios, from reports/backtest_summary.csv (written by `make reproduce`)."""
    fp = REPORTS_DIR / "backtest_summary.csv"
    if not fp.exists():
        raise HTTPException(404, "Run `make reproduce` first")
    df = pd.read_csv(fp)
    df = df[df["kind"] == "model_portfolio"]
    out = []
    for r in json.loads(df.to_json(orient="records")):
        slug = r["portfolio"]
        g = REPORTS_DIR / "backtests" / f"{slug}.csv"
        r["bucket"] = slug.removeprefix("bucket_").replace("_", " ").title()
        r["allocation"] = json.loads(r["allocation"]) if r.get("allocation") else {}
        r["growth_of_1"] = json.loads(pd.read_csv(g).to_json(orient="records")) if g.exists() else []
        r["source"] = "reports/backtest_summary.csv"
        out.append(r)
    return out


@router.get("/personas")
def personas() -> list[dict]:
    return yaml.safe_load((EVAL_DIR / "personas.yaml").read_text())["personas"]


@router.get("/funds/shortlist")
def funds_shortlist() -> dict:
    return {k: v for k, v in shortlist().items() if not k.endswith("__considered")} | \
        {"considered": {k.replace("__considered", ""): v for k, v in shortlist().items() if k.endswith("__considered")}}


@router.get("/funds/scorecard")
def funds_scorecard(sleeve: str | None = None) -> list[dict]:
    df = pd.read_csv(REPORTS_DIR / "fund_scorecard.csv")
    if sleeve:
        df = df[df["sleeve"] == sleeve]
    df = df[df["pass_static"] == True]  # noqa: E712
    return json.loads(df.to_json(orient="records"))


@router.post("/guardrails/check")
def guardrails_check(body: dict) -> dict:
    text = body.get("text", "")
    if not text:
        raise HTTPException(400, "text required")
    r = check_input(text)
    r["classifier"] = classify(text)
    return r


@router.get("/eval/summary")
def eval_summary() -> dict:
    fp = EVAL_DIR / "results" / "summary.json"
    if not fp.exists():
        raise HTTPException(404, "Run `make eval` first")
    return json.loads(fp.read_text())
