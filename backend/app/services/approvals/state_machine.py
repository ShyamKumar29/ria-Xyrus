"""Plan lifecycle - enforced in the backend, not the UI.

DRAFT --submit--> PENDING_REVIEW --approve--> APPROVED
                                 --request_changes--> CHANGES_REQUESTED --edit--> PENDING_REVIEW
                                 --reject--> REJECTED
Edits (DRAFT / PENDING_REVIEW / CHANGES_REQUESTED) create a new version with a diff; editing an APPROVED plan
creates a new version and moves it back to PENDING_REVIEW (the client preview immediately stops showing it).
Approval is refused while any plan-level BLOCK suitability flag is open, and requires the adviser to acknowledge
WARN / request-level flags. Only APPROVED plans are ever returned by the client-preview query.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Approval, Client, Plan, PlanVersion
from app.services.approvals.audit import log

DRAFT, PENDING, APPROVED, CHANGES, REJECTED = "DRAFT", "PENDING_REVIEW", "APPROVED", "CHANGES_REQUESTED", "REJECTED"

TRANSITIONS = {
    "submit": {DRAFT: PENDING, CHANGES: PENDING},
    "approve": {PENDING: APPROVED},
    "request_changes": {PENDING: CHANGES},
    "reject": {PENDING: REJECTED, CHANGES: REJECTED, DRAFT: REJECTED},
}
EDITABLE = {DRAFT, PENDING, CHANGES, APPROVED}
# flags about something the client ASKED for (already refused); the plan itself can still be approved
REQUEST_LEVEL_FLAGS = {"SENIOR_SMALLCAP_ONLY_REQUEST"}


class TransitionError(ValueError):
    pass


def current(plan: Plan) -> PlanVersion:
    return next(v for v in plan.versions if v.version == plan.current_version)


def open_blocks(pv: PlanVersion) -> list[dict]:
    return [f for f in pv.plan_json.get("suitability_flags", [])
            if f["severity"] == "block" and f["code"] not in REQUEST_LEVEL_FLAGS]


def transition(db: Session, plan: Plan, action: str, actor: str, comment: str = "", acknowledge_flags: bool = False) -> Plan:
    allowed = TRANSITIONS.get(action, {})
    if plan.status not in allowed:
        raise TransitionError(f"Cannot '{action}' a plan in status {plan.status}")
    pv = current(plan)
    if action == "approve":
        blocks = open_blocks(pv)
        if blocks:
            raise TransitionError("Approval refused: open BLOCK flags " + ", ".join(b["code"] for b in blocks))
        needs_ack = [f for f in pv.plan_json.get("suitability_flags", []) if f["severity"] in ("warn", "block")]
        if needs_ack and not acknowledge_flags:
            raise TransitionError("Approval requires acknowledging flags: " + ", ".join(f["code"] for f in needs_ack))
        if not actor or actor == "copilot":
            raise TransitionError("Approval must be made by a named human adviser")
    new = allowed[plan.status]
    db.add(Approval(plan_id=plan.id, version=plan.current_version, action=action, from_status=plan.status,
                    to_status=new, actor=actor, comment=comment))
    old = plan.status
    plan.status = new
    if new == APPROVED:
        plan.approved_version = plan.current_version
        plan.approved_at = datetime.now(timezone.utc)
        plan.approved_by = actor
    log(db, actor, f"plan.{action}", "plan", plan.id,
        {"from": old, "to": new, "version": plan.current_version, "comment": comment,
         "acknowledged_flags": acknowledge_flags}, inputs=pv.inputs_hash, commit=False)
    db.commit()
    return plan


def add_version(db: Session, plan: Plan, plan_json: dict, edits: dict, diff: list, actor: str) -> PlanVersion:
    if plan.status not in EDITABLE:
        raise TransitionError(f"Cannot edit a plan in status {plan.status}")
    v = plan.current_version + 1
    pv = PlanVersion(plan_id=plan.id, version=v, plan_json=plan_json, edits_json=edits, diff_json=diff,
                     created_by=actor, inputs_hash=plan_json["meta"]["inputs_hash"])
    db.add(pv)
    old = plan.status
    plan.current_version = v
    if old in (APPROVED, CHANGES, DRAFT):
        plan.status = PENDING
    if old == APPROVED:
        plan.approved_version = None
        plan.approved_at = None
    log(db, actor, "plan.edit", "plan", plan.id, {"version": v, "edits": edits, "diff": diff, "from": old,
                                                    "to": plan.status}, inputs=edits, commit=False)
    db.commit()
    db.refresh(plan)
    return pv


def client_visible_plan(db: Session, client_id: int) -> PlanVersion | None:
    """THE ONLY QUERY the client preview uses: APPROVED status AND the approved version."""
    q = (select(PlanVersion).join(Plan, Plan.id == PlanVersion.plan_id)
         .where(Plan.client_id == client_id, Plan.status == APPROVED, PlanVersion.version == Plan.approved_version)
         .order_by(Plan.approved_at.desc()))
    return db.execute(q).scalars().first()


def time_to_approval(db: Session) -> list[dict]:
    rows = db.execute(select(Plan, Client).join(Client, Client.id == Plan.client_id).where(Plan.approved_at.is_not(None))).all()
    out = []
    for p, c in rows:
        start = c.intake_started_at
        end = p.approved_at
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        out.append({"plan_id": p.id, "client": c.name, "seconds": round((end - start).total_seconds(), 1)})
    return out
