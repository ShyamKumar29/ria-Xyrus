from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session

from app.models.entities import AuditLog


def hash_inputs(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def log(db: Session, actor: str, action: str, entity: str, entity_id, details: dict | None = None,
        inputs=None, commit: bool = True) -> AuditLog:
    row = AuditLog(actor=actor, action=action, entity=entity, entity_id=str(entity_id),
                   inputs_hash=hash_inputs(inputs) if inputs is not None else "", details=details or {})
    db.add(row)
    if commit:
        db.commit()
    return row
