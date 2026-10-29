from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models.entities import Client, Plan, PlanVersion
from app.schemas.client import ClientInput
from app.services.approvals import state_machine as sm
from app.services.approvals.audit import log
from app.services.approvals.edits import apply_edits, diff_plans
from app.services.planning.plan_service import generate_plan

router = APIRouter(tags=["plans"])


class PlanCreate(BaseModel):
    client_id: int
    actor: str = "copilot"
    submit: bool = True


class PlanEdit(BaseModel):
    actor: str = "adviser"
    fund_overrides: dict[str, int] | None = None
    goal_weights: dict[str, dict[str, float]] | None = None
    note: str | None = None


def plan_dict(p: Plan, include_history: bool = True) -> dict:
    cur = sm.current(p)
    d = {"id": p.id, "client_id": p.client_id, "client_name": p.client.name, "status": p.status,
         "current_version": p.current_version, "approved_version": p.approved_version, "approved_at": p.approved_at,
         "approved_by": p.approved_by, "created_at": p.created_at, "updated_at": p.updated_at,
         "intake_started_at": p.client.intake_started_at, "plan": cur.plan_json, "diff": cur.diff_json,
         "open_blocks": sm.open_blocks(cur)}
    if include_history:
        d["versions"] = [{"version": v.version, "created_by": v.created_by, "created_at": v.created_at,
                          "edits": v.edits_json, "diff": v.diff_json} for v in p.versions]
        d["approvals"] = [{"action": a.action, "from": a.from_status, "to": a.to_status, "actor": a.actor,
                           "comment": a.comment, "version": a.version, "at": a.created_at} for a in p.approvals]
    return d


@router.post("/plans")
def create_plan(body: PlanCreate, db: Session = Depends(get_session)) -> dict:
    c = db.get(Client, body.client_id)
    if not c:
        raise HTTPException(404, "client not found")
    ci = ClientInput(**c.input_json)
    pj = generate_plan(ci)
    p = Plan(client_id=c.id, status=sm.DRAFT, current_version=1)
    db.add(p)
    db.flush()
    db.add(PlanVersion(plan_id=p.id, version=1, plan_json=pj, created_by=body.actor, inputs_hash=pj["meta"]["inputs_hash"]))
    db.commit()
    log(db, body.actor, "plan.generate", "plan", p.id,
        {"flags": [f["code"] for f in pj["suitability_flags"]], "blocked": pj["blocked"]}, inputs=c.input_json)
    for f in pj["suitability_flags"]:
        log(db, "guardrails", "guardrail.suitability_flag", "plan", p.id, f, commit=False)
    for r in pj["requests"]:
        if r["rule_hits"] or r["classifier"]["category"] != "benign":
            log(db, "guardrails", "guardrail.client_request", "plan", p.id, r, commit=False)
    db.commit()
    db.refresh(p)
    if body.submit:
        sm.transition(db, p, "submit", body.actor, "Auto-submitted for adviser review")
    return plan_dict(p)


@router.get("/plans")
def list_plans(status: str | None = None, db: Session = Depends(get_session)) -> list[dict]:
    q = select(Plan).order_by(Plan.id.desc())
    if status:
        q = q.where(Plan.status == status)
    out = []
    for p in db.execute(q).scalars():
        cur = sm.current(p).plan_json
        mix: dict[str, float] = {}
        for ln in cur.get("portfolio", []):
            mix[ln["sleeve"]] = mix.get(ln["sleeve"], 0.0) + ln["sip_monthly"] * 12 + ln["lumpsum"]
        tot = sum(mix.values()) or 1.0
        c = cur["client"]
        out.append({"id": p.id, "client_id": p.client_id, "client_name": p.client.name, "status": p.status,
                    "version": p.current_version, "created_at": p.created_at, "updated_at": p.updated_at,
                    "intake_started_at": p.client.intake_started_at, "approved_at": p.approved_at, "approved_by": p.approved_by,
                    "persona_id": p.client.persona_id, "age": c.get("age"), "city": c.get("city"), "occupation": c.get("occupation"),
                    "core_bucket": cur["profile"]["core_bucket"],
                    "flags": [{"code": f["code"], "severity": f["severity"]} for f in cur["suitability_flags"]],
                    "open_blocks": len(sm.open_blocks(sm.current(p))),
                    "goals": len(cur["goals"]), "monthly_surplus": cur["cashflow"]["monthly_surplus"],
                    "total_sip": cur["cashflow"]["total_goal_sip"],
                    "sleeve_mix": {k: round(v / tot, 4) for k, v in mix.items()}})
    return out


@router.get("/plans/{plan_id}")
def get_plan(plan_id: int, db: Session = Depends(get_session)) -> dict:
    p = db.get(Plan, plan_id)
    if not p:
        raise HTTPException(404, "plan not found")
    return plan_dict(p)


@router.post("/plans/{plan_id}/edit")
def edit_plan(plan_id: int, body: PlanEdit, db: Session = Depends(get_session)) -> dict:
    p = db.get(Plan, plan_id)
    if not p:
        raise HTTPException(404, "plan not found")
    prev = sm.current(p).plan_json
    ci = ClientInput(**p.client.input_json)
    edits = body.model_dump(exclude_none=True, exclude={"actor"})
    new = apply_edits(ci, prev, edits)
    try:
        sm.add_version(db, p, new, edits, diff_plans(prev, new), body.actor)
    except sm.TransitionError as e:
        raise HTTPException(409, str(e)) from e
    return plan_dict(p)
