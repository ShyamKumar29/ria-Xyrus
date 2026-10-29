from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.core.settings import assumptions
from app.models.entities import AuditLog, Client, Plan
from app.services.approvals import state_machine as sm
from app.services.approvals.audit import log

router = APIRouter(tags=["approvals"])


class Decision(BaseModel):
    actor: str
    comment: str = ""
    acknowledge_flags: bool = False


def _do(plan_id: int, action: str, body: Decision, db: Session) -> dict:
    from app.api.plans import plan_dict

    p = db.get(Plan, plan_id)
    if not p:
        raise HTTPException(404, "plan not found")
    try:
        sm.transition(db, p, action, body.actor, body.comment, body.acknowledge_flags)
    except sm.TransitionError as e:
        log(db, body.actor, f"plan.{action}.refused", "plan", plan_id, {"reason": str(e)})
        raise HTTPException(409, str(e)) from e
    return plan_dict(p)


@router.post("/plans/{plan_id}/submit")
def submit(plan_id: int, body: Decision, db: Session = Depends(get_session)) -> dict:
    return _do(plan_id, "submit", body, db)


@router.post("/plans/{plan_id}/approve")
def approve(plan_id: int, body: Decision, db: Session = Depends(get_session)) -> dict:
    return _do(plan_id, "approve", body, db)


@router.post("/plans/{plan_id}/request-changes")
def request_changes(plan_id: int, body: Decision, db: Session = Depends(get_session)) -> dict:
    return _do(plan_id, "request_changes", body, db)


@router.post("/plans/{plan_id}/reject")
def reject(plan_id: int, body: Decision, db: Session = Depends(get_session)) -> dict:
    return _do(plan_id, "reject", body, db)


CLIENT_FIELDS = ("goals", "cashflow", "portfolio", "fund_totals", "narrative", "disclaimers", "assumptions")


@router.get("/client-preview/{client_id}")
def client_preview(client_id: int, db: Session = Depends(get_session)) -> dict:
    """Client-facing view. Returns ONLY an adviser-approved plan version (enforced in the query)."""
    c = db.get(Client, client_id)
    if not c:
        raise HTTPException(404, "client not found")
    pv = sm.client_visible_plan(db, client_id)
    if pv is None:
        raise HTTPException(404, "No adviser-approved plan is available for this client yet.")
    p = db.get(Plan, pv.plan_id)
    pj = pv.plan_json
    log(db, "client", "client_preview.view", "plan", p.id, {"version": pv.version})
    return {
        "client_name": c.name, "plan_id": p.id, "version": pv.version, "approved_by": p.approved_by,
        "approved_at": p.approved_at, **{k: pj.get(k) for k in CLIENT_FIELDS},
        "backtest": {k: v for k, v in (pj.get("backtest") or {}).items() if k != "spliced_months"} | (
            {"spliced_months": pj["backtest"]["spliced_months"]} if pj.get("backtest") else {}),
        "conflict_of_interest": assumptions()["disclaimers"]["conflict_of_interest"],
    }


@router.get("/audit")
def audit(limit: int = 200, entity_id: str | None = None, db: Session = Depends(get_session)) -> list[dict]:
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if entity_id:
        q = q.where(AuditLog.entity_id == entity_id)
    return [{"id": a.id, "ts": a.ts, "actor": a.actor, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
             "inputs_hash": a.inputs_hash, "details": a.details} for a in db.execute(q).scalars()]


@router.get("/metrics")
def metrics(db: Session = Depends(get_session)) -> dict:
    t = sm.time_to_approval(db)
    counts = {}
    for p in db.execute(select(Plan)).scalars():
        counts[p.status] = counts.get(p.status, 0) + 1
    secs = [x["seconds"] for x in t]
    return {"plans_by_status": counts, "time_to_approval": t,
            "avg_seconds_to_approval": round(sum(secs) / len(secs), 1) if secs else None}
