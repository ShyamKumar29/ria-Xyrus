"""Load the six PS04 personas into the app database with generated plans awaiting adviser review.

    python scripts/seed_db.py            # adds personas not already present
    python scripts/seed_db.py --reset    # wipes data/app.db first

Goes through the real API routes (so the audit log records every step) using FastAPI's in-process client.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
warnings.filterwarnings("ignore")

if "--reset" in sys.argv:
    (ROOT / "data" / "app.db").unlink(missing_ok=True)

import yaml  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def main() -> None:
    personas = yaml.safe_load((ROOT / "eval" / "personas.yaml").read_text())["personas"]
    with TestClient(app) as api:
        have = {c["persona_id"] for c in api.get("/api/clients").json()}
        for p in personas:
            if p["id"] in have:
                print(f"  skip {p['id']} (already seeded)")
                continue
            c = api.post("/api/clients", json={"input": p["input"], "persona_id": p["id"], "actor": "seed"}).json()
            pl = api.post("/api/plans", json={"client_id": c["id"]}).json()
            print(f"  {p['id']:22s} client {c['id']} plan {pl['id']} {pl['status']:15s} "
                  f"flags={[f['code'] for f in pl['plan']['suitability_flags']]}")


if __name__ == "__main__":
    main()
