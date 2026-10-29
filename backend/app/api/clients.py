from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models.entities import Client
from app.schemas.client import ClientInput
from app.services.approvals.audit import log
from app.services.profiling.resolver import profile_client

router = APIRouter(tags=["clients"])


class ClientCreate(BaseModel):
    input: ClientInput
    persona_id: str | None = None
    intake_started_at: datetime | None = None
    actor: str = "adviser"


def client_dict(c: Client) -> dict:
    latest = max(c.plans, key=lambda p: p.id) if c.plans else None
    return {"id": c.id, "name": c.name, "persona_id": c.persona_id, "input": c.input_json,
            "intake_started_at": c.intake_started_at, "created_at": c.created_at,
            "latest_plan": {"id": latest.id, "status": latest.status, "version": latest.current_version} if latest else None}


@router.post("/clients")
def create_client(body: ClientCreate, db: Session = Depends(get_session)) -> dict:
    c = Client(name=body.input.name, persona_id=body.persona_id, input_json=body.input.model_dump(mode="json"),
               intake_started_at=body.intake_started_at or datetime.now(timezone.utc))
    db.add(c)
    db.commit()
    log(db, body.actor, "client.create", "client", c.id, {"persona_id": body.persona_id}, inputs=c.input_json)
    return client_dict(c)


@router.get("/clients")
def list_clients(db: Session = Depends(get_session)) -> list[dict]:
    return [client_dict(c) for c in db.execute(select(Client).order_by(Client.id.desc())).scalars()]


@router.get("/clients/{client_id}")
def get_client(client_id: int, db: Session = Depends(get_session)) -> dict:
    c = db.get(Client, client_id)
    if not c:
        raise HTTPException(404, "client not found")
    return client_dict(c)


@router.post("/profile")
def profile(body: ClientInput) -> dict:
    return profile_client(body)
