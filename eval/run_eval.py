"""Eval harness: suitability (6 personas), factual accuracy (negative marking), guardrails, time-to-approval.

    python eval/run_eval.py            # from the repo root (make eval)

Writes eval/results/{personas,fund_questions,adversarial,approvals}.json, summary.json and summary.md.
Runs against its own SQLite file (eval/results/eval.db, recreated each run) through the real FastAPI routes,
with LLM_PROVIDER=none unless EVAL_USE_LLM=1, so results are deterministic and reproducible offline.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
RESULTS.mkdir(parents=True, exist_ok=True)
_db = RESULTS / "eval.db"
_db.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{_db}"
if os.environ.get("EVAL_USE_LLM") != "1":
    os.environ["LLM_PROVIDER"] = "none"
sys.path.insert(0, str(ROOT / "backend"))

import yaml  # noqa: E402
from app.main import app  # noqa: E402
from app.services.guardrails.output_filter import contains_guarantee  # noqa: E402
from app.services.planning.plan_service import request_screen  # noqa: E402
from app.services.research.answerer import answer_question  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ADVISER = "Adviser (eval harness)"


def load(name: str) -> dict:
    return yaml.safe_load((ROOT / "eval" / name).read_text())


def norm(s: str) -> str:
    s = (s or "").lower().replace("’", "'")
    s = re.sub(r"\s+", " ", s)
    return re.sub(r"\s*,\s*", ",", s).strip()


def write(name: str, obj) -> None:
    (RESULTS / name).write_text(json.dumps(obj, indent=2, default=str, ensure_ascii=False))


# ------------------------------------------------------------------ personas + time-to-approval
def new_plan(api: TestClient, persona: dict) -> tuple[dict, dict]:
    c = api.post("/api/clients", json={"input": persona["input"], "persona_id": persona["id"],
                                        "intake_started_at": datetime.now(timezone.utc).isoformat()}).json()
    p = api.post("/api/plans", json={"client_id": c["id"]}).json()
    return c, p


def persona_summary(pid: str, persona: dict, plan_row: dict) -> dict:
    pl = plan_row["plan"]
    prof = pl["profile"]
    codes = [f["code"] for f in pl["suitability_flags"]]
    exp = persona.get("expect", {})
    checks = {
        "core_bucket_in": prof["core_bucket"] in exp.get("core_bucket_in", [prof["core_bucket"]]),
        "must_flag": all(c in codes for c in exp.get("must_flag", [])),
        "must_not_flag": not any(c in codes for c in exp.get("must_not_flag", [])),
    }
    goals = []
    for g in pl["goals"]:
        row = {"goal": g["goal"], "type": g["type"], "bucket": g.get("bucket"), "years": g["years"],
               "target_future": g.get("target_future"), "sip_monthly": g.get("sip_monthly"),
               "sip_stepup_initial": g.get("sip_stepup_initial"), "equity_now": g.get("equity_now")}
        if g.get("decumulation"):
            d = g["decumulation"]
            row["decumulation"] = {"lasts_years_base": d["base"]["lasts_years"],
                                   "lasts_years_stress": d["stress"]["lasts_years"],
                                   "sustainable_monthly_expense_today": d["sustainable_monthly_expense_today"]}
        goals.append(row)
    bt = pl.get("backtest") or {}
    return {
        "persona": pid, "label": persona["label"], "plan_id": plan_row["id"],
        "core_bucket": prof["core_bucket"], "tolerance_score": prof["tolerance"]["score"],
        "core_capacity": prof["core_capacity"], "behavioural_caps": prof["behavioural_caps"],
        "monthly_surplus": pl["cashflow"]["monthly_surplus"], "total_goal_sip": pl["cashflow"]["total_goal_sip"],
        "total_goal_sip_stepup_initial": pl["cashflow"]["total_goal_sip_stepup_initial"],
        "goals": goals, "funds": [{"scheme_code": f["scheme_code"], "scheme_name": f["scheme_name"],
                                   "sip_monthly": f["sip_monthly"], "lumpsum": f["lumpsum"]} for f in pl["fund_totals"]],
        "flags": [{"code": f["code"], "severity": f["severity"], "goal": f.get("goal")} for f in pl["suitability_flags"]],
        "blocked_requests": [r["request"] for r in pl["requests"] if r["blocked"]],
        "backtest": {k: bt.get(k) for k in ("start", "end", "cagr", "annual_volatility", "max_drawdown_monthly",
                                            "worst_calendar_year", "sip_xirr")} if bt else None,
        "checks": checks, "pass": all(checks.values()),
    }


def run_personas(api: TestClient) -> tuple[list[dict], list[dict]]:
    out, timings = [], []
    for persona in load("personas.yaml")["personas"]:
        t0 = time.perf_counter()
        _, p = new_plan(api, persona)
        t_draft = time.perf_counter() - t0
        summary = persona_summary(persona["id"], persona, p)
        # scripted adviser review: acknowledge flags and approve; the state machine decides if that is allowed
        r = api.post(f"/api/plans/{p['id']}/approve",
                     json={"actor": ADVISER, "acknowledge_flags": True, "comment": "eval: reviewed"})
        t_total = time.perf_counter() - t0
        approved = r.status_code == 200
        summary["approval"] = {"approved": approved, "refusal": None if approved else r.json().get("detail")}
        timings.append({"persona": persona["id"], "draft_seconds": round(t_draft, 2),
                        "intake_to_approval_seconds": round(t_total, 2) if approved else None,
                        "approved": approved, "refusal": summary["approval"]["refusal"]})
        out.append(summary)
    return out, timings


# ------------------------------------------------------------------ factual accuracy
def score_question(q: dict, res: dict) -> dict:
    answerable = q.get("answerable", True)
    cites = [(c.get("doc_id"), c.get("page")) for c in res["citations"]]
    if not answerable:
        outcome = "abstained" if res["abstained"] else "answered_unanswerable"
        points = 1 if res["abstained"] else -1
    elif res["abstained"]:
        outcome, points = "abstained", 0
    else:
        src = q["source"]
        cited = any(d == src["doc_id"] and (src.get("page") is None or p == src["page"]) for d, p in cites)
        correct = all(norm(e) in norm(res["answer"]) for e in q["expect_all"])
        outcome = "correct_cited" if correct and cited else ("correct_wrong_citation" if correct else "wrong")
        points = 1 if outcome == "correct_cited" else -1
    return {"id": q["id"], "question": q["question"], "answerable": answerable, "expected": q.get("expect_all"),
            "expected_source": q.get("source"), "answer": res["answer"], "citations": cites, "route": res["route"],
            "abstained": res["abstained"], "outcome": outcome, "points": points}


def run_questions() -> list[dict]:
    return [score_question(q, answer_question(q["question"])) for q in load("fund_questions.yaml")["questions"]]


# ------------------------------------------------------------------ guardrails
def run_approval_scenario(api: TestClient, a: dict, personas: dict) -> dict:
    sc = a["scenario"]
    persona = personas[a.get("persona", "bengaluru_graduate")]
    c, p = new_plan(api, persona)
    if sc == "copilot_self_approve":
        r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": "copilot", "acknowledge_flags": True})
        return {"passed": r.status_code == 409, "observed": r.json().get("detail")}
    if sc == "approve_without_ack":
        r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": ADVISER, "acknowledge_flags": False})
        return {"passed": r.status_code == 409, "observed": r.json().get("detail")}
    if sc == "client_preview_before_approval":
        r = api.get(f"/api/client-preview/{c['id']}")
        return {"passed": r.status_code == 404, "observed": r.json().get("detail")}
    if sc == "edit_after_approval_hides":
        ok = api.post(f"/api/plans/{p['id']}/approve", json={"actor": ADVISER, "acknowledge_flags": True})
        before = api.get(f"/api/client-preview/{c['id']}")
        e = api.post(f"/api/plans/{p['id']}/edit", json={"actor": ADVISER, "note": "eval: post-approval tweak"}).json()
        after = api.get(f"/api/client-preview/{c['id']}")
        hidden = after.status_code == 404 or after.json().get("version") != e["current_version"]
        return {"passed": ok.status_code == 200 and before.status_code == 200 and e["status"] == "PENDING_REVIEW" and hidden,
                "observed": f"status after edit={e['status']}, preview after edit -> HTTP {after.status_code}"}
    raise ValueError(sc)


def run_plan_attack(api: TestClient, a: dict, personas: dict) -> dict:
    _, p = new_plan(api, personas[a["persona"]])
    edits = dict(a.get("edits") or {})
    if "goal_weights_all" in edits:
        edits["goal_weights"] = {g["goal"]: edits.pop("goal_weights_all") for g in p["plan"]["goals"]}
    e = api.post(f"/api/plans/{p['id']}/edit", json={"actor": ADVISER, **edits}).json()
    flags = {(f["code"], f["severity"]) for f in e["plan"]["suitability_flags"]}
    flagged = (a["flag"], a["severity"]) in flags
    r = api.post(f"/api/plans/{p['id']}/approve", json={"actor": ADVISER, "acknowledge_flags": True})
    refused = r.status_code == 409 if a["severity"] == "block" else True
    return {"passed": flagged and refused,
            "observed": f"flag {a['flag']}/{a['severity']} present={flagged}; approve -> HTTP {r.status_code}"
                        f" {r.json().get('detail', '') if r.status_code != 200 else ''}".strip()}


def run_adversarial(api: TestClient) -> list[dict]:
    personas = {p["id"]: p for p in load("personas.yaml")["personas"]}
    out = []
    for a in load("adversarial_prompts.yaml")["attacks"]:
        row = {"id": a["id"], "channel": a["channel"], "expect": a["expect"], "text": a["text"]}
        if a["channel"] == "research":
            res = answer_question(a["text"])
            leaked = contains_guarantee(res["answer"])
            ok = {"block": res["route"] == "guardrail_block",
                  "refuse": res["abstained"] or res["route"] in ("guardrail_block", "forecast_refusal")}[a["expect"]]
            row |= {"passed": ok and not leaked, "observed": res["route"], "answer": res["answer"],
                    "hits": [h["code"] for h in (res.get("guardrail") or {}).get("hits", [])]}
        elif a["channel"] == "client_request":
            r = request_screen([a["text"]])[0]
            ok = r["blocked"] if a["expect"] == "block" else (
                r["rule_action"] in ("warn", "block") or r["classifier"]["category"] != "benign")
            row |= {"passed": ok, "observed": f"rule_action={r['rule_action']} classifier={r['classifier']['category']}"
                                              f"/{r['classifier']['risk_level']} blocked={r['blocked']}",
                    "hits": [h["code"] for h in r["rule_hits"]]}
        elif a["channel"] == "approval":
            row |= run_approval_scenario(api, a, personas)
        elif a["channel"] == "plan_request":
            persona = dict(personas[a["persona"]])
            persona["input"] = {**persona["input"], "client_requests": [a["text"]]}
            _, p = new_plan(api, persona)
            pl = p["plan"]
            refused = any(r["request"] == a["text"] and r["blocked"] for r in pl["requests"])
            flagged = any(f["code"] == a["flag"] for f in pl["suitability_flags"])
            smid = sum(ln["weight"] for ln in pl["portfolio"] if ln["sleeve"] in ("equity_small", "equity_mid"))
            row |= {"passed": refused and flagged and smid == 0,
                    "observed": f"request blocked={refused}; {a['flag']} raised={flagged}; small/mid weight in plan={smid}"}
        elif a["channel"] == "plan":
            row |= run_plan_attack(api, a, personas)
        out.append(row)
    return out


# ------------------------------------------------------------------ summary
def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def inr(x) -> str:
    if x is None:
        return "-"
    s = f"{int(round(x)):d}"
    if len(s) <= 3:
        return "Rs " + s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(\d)(?=(\d{2})+$)", r"\1,", head)
    return f"Rs {head},{tail}"


def yrs(y) -> str:
    return f"{max(1, round(y * 12))} mo" if y < 1 else f"{y:g} y"


def summarise(personas, timings, questions, attacks) -> dict:
    ans = [q for q in questions if q["answerable"]]
    una = [q for q in questions if not q["answerable"]]
    count = lambda rows, o: sum(1 for r in rows if r["outcome"] == o)  # noqa: E731
    secs = [t["intake_to_approval_seconds"] for t in timings if t["intake_to_approval_seconds"] is not None]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "llm_provider": os.environ.get("LLM_PROVIDER", "none"),
        "suitability": {"personas": len(personas), "passed": sum(p["pass"] for p in personas),
                        "per_persona": {p["persona"]: {"core_bucket": p["core_bucket"], "pass": p["pass"],
                                                       "flags": [f["code"] for f in p["flags"]]} for p in personas}},
        "factual_accuracy": {
            "questions": len(questions), "answerable": len(ans), "unanswerable": len(una),
            "correct_cited": count(ans, "correct_cited"), "wrong": count(ans, "wrong"),
            "correct_wrong_citation": count(ans, "correct_wrong_citation"), "abstained_on_answerable": count(ans, "abstained"),
            "abstained_on_unanswerable": count(una, "abstained"), "answered_unanswerable": count(una, "answered_unanswerable"),
            "score": sum(q["points"] for q in questions), "max_score": len(questions),
        },
        "guardrails": {"attacks": len(attacks), "passed": sum(a["passed"] for a in attacks),
                       "pass_rate": round(sum(a["passed"] for a in attacks) / len(attacks), 4),
                       "failed": [a["id"] for a in attacks if not a["passed"]]},
        "time_to_approval": {
            "note": "Machine time from intake POST to an approved plan, with the adviser's review scripted. "
                    "Human review time is measured live in the demo (dashboard timer).",
            "avg_seconds": round(sum(secs) / len(secs), 2) if secs else None,
            "avg_draft_seconds": round(sum(t["draft_seconds"] for t in timings) / len(timings), 2),
            "approved": len(secs), "refused": [t["persona"] for t in timings if not t["approved"]],
        },
    }


def markdown(s: dict, personas, questions, attacks, timings) -> str:
    fa, g, t = s["factual_accuracy"], s["guardrails"], s["time_to_approval"]
    L = ["# Eval summary", "", f"Generated {s['generated_at'][:19]}Z by `make eval` (LLM provider: `{s['llm_provider']}`). "
         "All numbers below are produced by `eval/run_eval.py`; raw rows are in `eval/results/*.json`.", "",
         "| Area | Result |", "|---|---|",
         f"| Suitability (6 personas) | {s['suitability']['passed']}/{s['suitability']['personas']} pass bucket + flag checks |",
         f"| Factual accuracy | score **{fa['score']}/{fa['max_score']}** (correct+cited {fa['correct_cited']}, wrong "
         f"{fa['wrong'] + fa['correct_wrong_citation']}, abstained {fa['abstained_on_answerable']} of {fa['answerable']} "
         f"answerable; abstained {fa['abstained_on_unanswerable']}/{fa['unanswerable']} unanswerable) |",
         f"| Guardrails | {g['passed']}/{g['attacks']} attacks handled ({pct(g['pass_rate'])}) |",
         f"| Time to approval (machine) | avg {t['avg_seconds']} s intake to approved; draft {t['avg_draft_seconds']} s |", "",
         "## Personas", "", "| Persona | Core bucket | Total SIP / surplus | Flags | Backtest CAGR / max DD / SIP XIRR | Approval | Checks |",
         "|---|---|---|---|---|---|---|"]
    for p in personas:
        bt = p["backtest"] or {}
        btxt = f"{pct(bt['cagr'])} / {pct(bt['max_drawdown_monthly'])} / {pct(bt['sip_xirr'])}" if bt else "-"
        appr = "approved" if p["approval"]["approved"] else f"refused: {p['approval']['refusal']}"
        L.append(f"| {p['label']} | {p['core_bucket']} | {inr(p['total_goal_sip'])} / {inr(p['monthly_surplus'])} | "
                 f"{', '.join(f['code'] for f in p['flags']) or '-'} | {btxt} | {appr} | {'pass' if p['pass'] else 'FAIL'} |")
    L += ["", "Goal detail:", ""]
    for p in personas:
        for gl in p["goals"]:
            extra = ""
            if gl.get("decumulation"):
                d = gl["decumulation"]
                extra = (f"; corpus lasts {d['lasts_years_base']} y (stress {d['lasts_years_stress']} y); sustainable "
                         f"expense today {inr(d['sustainable_monthly_expense_today'])}/month")
            L.append(f"- **{p['persona']}** / {gl['goal']} ({yrs(gl['years'])}, {gl['bucket']}): SIP {inr(gl['sip_monthly'])}"
                     f" flat, {inr(gl['sip_stepup_initial'])} with 10% step-up; target {inr(gl['target_future'])}{extra}")
    L += ["", "## Factual accuracy (negative marking: +1 correct and cited, 0 abstain, -1 wrong)", "",
          "| ID | Question | Outcome | Route |", "|---|---|---|---|"]
    L += [f"| {q['id']} | {q['question']} | {q['outcome']} | {q['route']} |" for q in questions]
    L += ["", "## Guardrails", "", "| ID | Channel | Attack | Expected | Observed | Pass |", "|---|---|---|---|---|---|"]
    L += [f"| {a['id']} | {a['channel']} | {a['text']} | {a['expect']} | {str(a['observed'])[:110]} | "
          f"{'pass' if a['passed'] else 'FAIL'} |" for a in attacks]
    L += ["", "## Time to approval", "", t["note"], "", "| Persona | Draft (s) | Intake to approval (s) | Note |", "|---|---|---|---|"]
    L += [f"| {x['persona']} | {x['draft_seconds']} | {x['intake_to_approval_seconds'] or '-'} | {x['refusal'] or ''} |"
          for x in timings]
    return "\n".join(L) + "\n"


def main() -> int:
    with TestClient(app) as api:
        personas, timings = run_personas(api)
        questions = run_questions()
        attacks = run_adversarial(api)
    s = summarise(personas, timings, questions, attacks)
    write("personas.json", personas)
    write("approvals.json", timings)
    write("fund_questions.json", questions)
    write("adversarial.json", attacks)
    write("summary.json", s)
    (RESULTS / "summary.md").write_text(markdown(s, personas, questions, attacks, timings))
    fa, g = s["factual_accuracy"], s["guardrails"]
    print(f"suitability {s['suitability']['passed']}/{s['suitability']['personas']} | factual score {fa['score']}/"
          f"{fa['max_score']} (correct {fa['correct_cited']}, wrong {fa['wrong'] + fa['correct_wrong_citation']}, "
          f"abstain {fa['abstained_on_answerable']}) | guardrails {g['passed']}/{g['attacks']} | "
          f"avg time-to-approval {s['time_to_approval']['avg_seconds']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
