# CLAUDE.md: permanent rules for this repo (Zeckathon PS04, team Xyrus)

## Hard rules
1. **No git write commands.** Never run `git add`, `git commit`, `git push` or any other git write. The humans stage,
   commit and push by hand. `git status` and `git diff` are fine.
2. **Never invent financial figures.** Every number shown to a user (NAV, TER, AUM, returns, manager tenure,
   inflation) must come from a file in `data/` or a retrieved document chunk, with its source recorded. If the data is
   missing, say so: abstain rather than guess (the factual eval uses negative marking).
3. **One command regenerates every report number:** `make reproduce`. Do not hand-edit anything in `reports/` or
   `eval/results/`.
4. **No client-facing output without adviser approval.** The state machine (`backend/app/services/approvals/`)
   enforces this. `/api/client-preview` returns only `status == APPROVED and version == approved_version`.
5. Pin dependency versions, keep seeds fixed (`SEED = 42`), and keep configuration in `config/*.yaml` and `.env`.

## Deterministic vs LLM
Money math, risk profiling, suitability, fund selection, backtests and guardrail rules are deterministic Python.
An LLM (optional, `LLM_PROVIDER`) may only rephrase narrative, draft research answers (every number is re-verified
against the cited page) and act as the second-line guardrail classifier. Everything runs with `LLM_PROVIDER=none`.

## Commands
```
make setup        # .venv + pinned deps + embedding model + npm install
make reproduce    # offline: universe -> ingest -> shortlist -> plans/backtests/reports -> eval -> manifest (~8 min)
make test         # pytest (backend/tests)
make eval         # eval only -> eval/results/summary.md
make seed         # six personas into data/app.db, plans pending review
make dev          # backend :8000 + frontend :5173 (Vite proxies /api)
make data         # NETWORK: refresh data/raw snapshots (not part of reproduce)
make lint
```

## Where things live
- `config/`: assumptions (inflation, returns, glide caps), risk profiling, fund selection, guardrails.
- `backend/app/services/`: `profiling/`, `planning/`, `portfolio/`, `research/`, `guardrails/`, `approvals/`.
- `eval/`: personas, fund questions, adversarial prompts, `run_eval.py`.
- `scripts/`: fetch, build_universe, ingest_docs, make_reports, reproduce, seed_db.
- `frontend/`: React + Vite + TS + Tailwind + Recharts.
