from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.models.entities import ChatMessage
from app.services.approvals.audit import log
from app.services.research.answerer import answer_question, fund_names_in_library
from app.services.research.ingest import doc_meta, manifest, pdf_path

router = APIRouter(tags=["research"])


class Ask(BaseModel):
    question: str
    client_id: int | None = None
    actor: str = "adviser"


@router.post("/research/ask")
def ask(body: Ask, db: Session = Depends(get_session)) -> dict:
    res = answer_question(body.question)
    db.add(ChatMessage(client_id=body.client_id, role="user", content=body.question))
    db.add(ChatMessage(client_id=body.client_id, role="assistant", content=res["answer"], result_json=res))
    db.commit()
    log(db, body.actor, "research.ask", "research", body.client_id or "",
        {"question": body.question, "route": res["route"], "abstained": res["abstained"],
         "citations": [{"doc_id": c["doc_id"], "page": c.get("page")} for c in res["citations"]],
         "verifier_log": res.get("verifier_log")}, inputs=body.question)
    if res["route"] == "guardrail_block":
        log(db, "guardrails", "guardrail.input_block", "research", body.client_id or "",
            {"question": body.question, "hits": [h["code"] for h in res["guardrail"]["hits"]]})
    return res


@router.get("/research/history")
def history(client_id: int | None = None, limit: int = 50, db: Session = Depends(get_session)) -> list[dict]:
    q = select(ChatMessage).order_by(ChatMessage.id.desc()).limit(limit)
    if client_id is not None:
        q = q.where(ChatMessage.client_id == client_id)
    return [{"id": m.id, "role": m.role, "content": m.content, "result": m.result_json, "at": m.created_at}
            for m in reversed(list(db.execute(q).scalars()))]


@router.get("/docs")
def docs() -> dict:
    m = manifest()
    return {"documents": m["documents"], "sebi_documents": m.get("sebi_documents", []), "funds": fund_names_in_library()}


@router.get("/docs/{doc_id}/pdf")
def doc_pdf(doc_id: str):
    try:
        doc_meta(doc_id)
    except KeyError as e:
        raise HTTPException(404, "unknown document") from e
    return FileResponse(pdf_path(doc_id), media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{doc_id}.pdf"'})
