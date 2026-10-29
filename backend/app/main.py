"""FastAPI app: Adviser Console API + Client Preview API (approved content only)."""
from __future__ import annotations

import logging
import warnings

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import approvals, clients, meta, plans, research
from app.core.db import init_db
from app.core.settings import get_settings

warnings.filterwarnings("ignore")
logging.getLogger("chromadb").setLevel(logging.ERROR)
logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)

app = FastAPI(title="Xyrus RIA Co-pilot (Zeckathon PS04)", version="1.0.0",
              description="Deterministic planning + cited research + guardrails, with mandatory adviser approval.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","), allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/api/health")
def health() -> dict:
    from app.llm.client import provider

    return {"status": "ok", "llm_provider": provider()}


for r in (meta.router, clients.router, plans.router, approvals.router, research.router):
    app.include_router(r, prefix="/api")
