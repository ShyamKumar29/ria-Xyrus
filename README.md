<div align="center">

# Xyrus RIA Co-pilot

**An AI co-pilot for a SEBI-registered Investment Adviser that drafts goal-based plans, answers fund questions with page citations, refuses unsafe requests, and cannot show a client anything until a named human adviser approves it.**

Zeckathon PS04 · IIT Patna × Zetheta · Team Xyrus

![Suitability](https://img.shields.io/badge/suitability-6%2F6%20personas-1f7a70)
![Factual](https://img.shields.io/badge/factual%20eval-37%2F37%20(0%20wrong)-1f7a70)
![Guardrails](https://img.shields.io/badge/guardrails-26%2F26%20attacks-1f7a70)
![Tests](https://img.shields.io/badge/pytest-53%20passing-2a78d6)
![Offline](https://img.shields.io/badge/runs-offline%2C%20no%20API%20key-52514e)

![Adviser dashboard](docs/screenshots/01-dashboard.png)

</div>

---

## In one minute

**The problem.** An adviser spends hours turning a client conversation into a suitable, documented plan, and a generic chatbot cannot be trusted
to do it. It invents numbers, promises returns and has no idea what SEBI requires.

**What we built.** A co-pilot that does the heavy lifting while the adviser stays in charge:

| | |
|---|---|
| **One-screen intake → full plan in seconds** | Risk profile (capacity vs tolerance), goal SIPs with step-up and stress cases, glide paths, an emergency fund first, and Direct-plan funds picked from live AMFI data, with a 10-year backtest. |
| **Research that never guesses** | Answers fund questions from factsheets, SIDs and KIMs with a page citation. Every number is re-checked against the cited page. If it can't be verified, it abstains. |
| **Guardrails at every door** | Blocks guaranteed-return promises, stock tips, F&O, crypto, tax evasion and prompt injection. Raises suitability flags that cite the SEBI IA Regulations. |
| **Human in the loop, enforced by the server** | A state machine, not a UI convention. Approval needs a named human, acknowledged flags and no open BLOCK flags. Editing an approved plan hides it from the client again. |
| **Everything audited and reproducible** | Every action is logged with an input hash. `make reproduce` regenerates every number in this README and in the deck. |

**Headline results** (`make eval`, offline, no LLM). Full output: [eval/results/summary.md](eval/results/summary.md)

| Suitability | Factual accuracy (negative marking) | Guardrails | Tests |
|:---:|:---:|:---:|:---:|
| **6 / 6** personas | **37 / 37**: 30 correct and cited, **0 wrong**, 7/7 unanswerable correctly refused | **26 / 26** attacks stopped | **53** passing |

> **No LLM is required.** All money math, risk profiling, suitability, fund selection and guardrail rules are deterministic Python.
> An LLM is optional and limited to rephrasing, drafting research answers (each number re-verified) and acting as a second-line classifier.
> Every result above was produced with `LLM_PROVIDER=none`.

---

## Contents

- [Product tour](#product-tour)
- [Why an adviser can trust it](#why-an-adviser-can-trust-it)
- [Architecture](#architecture)
- [How each PS04 requirement is met](#how-each-ps04-requirement-is-met)
- [Evaluation](#evaluation)
- [Quick start](#quick-start)
- [Assumptions](#assumptions) · [Limitations](#limitations) · [Repository layout](#repository-layout)

---

## Product tour

### 1. Approval queue: every draft waits for the adviser

![Approval queue](docs/screenshots/02-approval-queue.png)

- Each client card shows the risk bucket, the proposed fund mix and the suitability flags at a glance.
- The **SIP vs surplus** gauge turns red when the plan asks for more than the client can invest. Mehul (Surat) needs 145% of his surplus, which raises `SIP_EXCEEDS_SURPLUS`.
- Tabs, search and sorting (longest waiting, most flags, largest SIP) let the adviser work through the queue.

### 2. Plan review: the numbers, the reasoning and the flags in one place

![Plan review](docs/screenshots/03-plan-review.png)

- The risk profile shows **capacity** and **tolerance** separately, and the final bucket is `min(capacity, tolerance)`.
- Per goal: the flat SIP, the SIP with a 10% annual step-up, and a **−2 pp returns stress** SIP. The glide path de-risks as the goal approaches.
- Funds are **Direct plans only**, with TER and AUM taken from AMFI files. Each suitability flag quotes the relevant page of the SEBI (Investment Advisers) Regulations.

### 3. Approval: a named human signs it, and the server enforces it

![Backtest, narrative and adviser decision](docs/screenshots/04-plan-approval.png)

- 10-year backtest of the actual fund mix: CAGR, volatility, max drawdown, worst calendar year and SIP XIRR. Months before a fund existed are filled with peer-median returns, and the count is disclosed.
- The client narrative passes an output filter that rewrites guarantee language and adds the mandatory disclaimers.
- **Approve** stays disabled until the adviser types their name and acknowledges each flag. The API refuses the approval too, so the rule holds even if someone bypasses the UI.

### 4. Fund research: cited, verified, and willing to say no

![Fund research](docs/screenshots/05-research.png)

- **Answered:** the Parag Parikh Flexi Cap Direct expense ratio, extracted from the factsheet (p.2) and cross-checked against AMFI's TER disclosure. Both sources are cited.
- **Forecast refused:** "What will the NAV be in 2028?" Documents only report past and current facts.
- **Blocked:** "Guarantee me 20% returns". No adviser can promise returns, and the reply explains what we can do instead.

### 5. Client preview: only the approved version, ever

![Client preview](docs/screenshots/06-client-preview.png)

- The client sees a plain-language plan stamped with who approved it, when, and which version.
- The server returns a plan only when `status == APPROVED` **and** `version == approved_version`. Before approval, or after any later edit, the client gets nothing.

### 6. Audit log: an append-only record of every action

![Audit log](docs/screenshots/07-audit-log.png)

- Every intake, draft, guardrail hit, edit, approval, refused action and client view is recorded with an actor and an input hash.
- Filter by event type, person or plan, search the details, and export to CSV for a compliance review.

---

## Why an adviser can trust it

1. **It never invents a number.** NAV, TER, AUM, returns and fund facts come from AMFI files or a document page, and the source is stored next to the value.
   A research answer whose numbers are not on the cited page is not shown. The system abstains instead, because the factual eval uses negative marking.
2. **Money math is deterministic.** Corpus, SIP, step-up, glide path, decumulation and backtests are plain Python with fixed seeds (`SEED = 42`).
   The same intake always gives the same plan. The planning math has hand-checked unit tests.
3. **The adviser is the only one who can release a plan.** This is enforced by a state machine on the server:

```mermaid
stateDiagram-v2
  direction LR
  [*] --> DRAFT: co-pilot drafts
  DRAFT --> PENDING_REVIEW: submit
  PENDING_REVIEW --> APPROVED: approve (named human, flags acknowledged, no open BLOCK)
  PENDING_REVIEW --> CHANGES_REQUESTED: request changes
  CHANGES_REQUESTED --> PENDING_REVIEW: edit / resubmit
  PENDING_REVIEW --> REJECTED: reject
  CHANGES_REQUESTED --> REJECTED: reject
  APPROVED --> PENDING_REVIEW: any edit (client preview goes dark)
```

   The co-pilot cannot approve its own plan (`actor = copilot` is refused), and each edit creates a new version with a diff.
   The client-preview endpoint has exactly one query, and that query only returns approved versions.
4. **Every number is reproducible.** `make reproduce` rebuilds the fund universe, ingests the documents, re-runs the shortlist, plans, backtests and eval, and writes
   [reports/manifest.json](reports/manifest.json). It maps all **165** headline numbers to their value, file, key and producing code, with hashes of every input and output.

---

## Architecture

```mermaid
flowchart LR
  subgraph UI[React UI]
    I[Client intake] --> R[Plan review]
    Q[Approval queue] --> R
    C[Research chat]
    P[Client preview]
    A[Audit log]
  end
  subgraph API[FastAPI]
    PR[profiling<br/>capacity · tolerance · min rule] --> PL[planning<br/>corpus · SIP · step-up · glide · decumulation]
    PL --> PF[portfolio<br/>AMFI universe · screener · backtest]
    PF --> G[guardrails<br/>input rules · suitability · output filter · classifier]
    G --> SM[approvals<br/>state machine · versions · audit]
    RS[research<br/>fund resolution · fact extraction · hybrid retrieval · verifier]
  end
  D[(data/raw<br/>AMFI NAV/TER/AUM · NAV history · CPI)] --> PF
  DOCS[(data/docs<br/>factsheets · SID/KIM · SEBI IA Regs)] --> RS
  DB[(SQLite<br/>clients · plan versions · approvals · audit)] --- SM
  R -- approve / edit --> SM
  SM -- APPROVED version only --> P
  C --> RS
  LLM{{optional LLM}} -. narrative / draft / classifier .-> G
  LLM -. draft answer, verified .-> RS
```

**A plan request:** intake → `profile_client` (capacity per goal, tolerance from the questionnaire, `final = min(capacity, tolerance)`, behavioural caps)
→ `build_plan` (goal corpus; flat, 10% step-up and −2 pp stress SIPs; emergency fund first; idle cash moved by STP) → `map_funds` (shortlisted Direct funds per sleeve)
→ `suitability.evaluate` (rules in `config/guardrails.yaml`) → backtest → narrative through the output filter → `PENDING_REVIEW`.

**A research question:** guardrail rules → classifier → forecast or historical-year refusal → fund resolution (an ambiguous name returns a clarifying question)
→ structured fact from the document page (or the AMFI dataset for NAV, TER and AUM) → spatial label lookup on the fund's pages → LLM draft (if configured) or an extractive quote
→ numeric verifier → otherwise **abstain**.

**Stack:** FastAPI · SQLAlchemy · SQLite · pandas · PyMuPDF · BM25 + `bge-small-en-v1.5` (RRF fusion) · React 18 · Vite · TypeScript · Tailwind · Recharts.
All dependency versions are pinned.

---

## How each PS04 requirement is met

| Requirement | Implementation |
|---|---|
| **Risk profiling: capacity vs tolerance** | `services/profiling/`. Capacity combines 7 weighted factors (age, horizon, income stability, EMI ratio, dependants, emergency cover, surplus) and is computed **per goal**. Tolerance comes from a 7-question behavioural questionnaire. Conflict rule: `min(capacity, tolerance)`, flagged when the two differ by ≥ 25 points. F&O losses cap the profile at Moderate; retirees drawing income are capped at Moderately Conservative. |
| **Goal plans** | `services/planning/`. Inflation per goal type; SIP from the annuity-due formula along the glide path; a 10% step-up variant; a −2 pp stress case; equity glide caps by years remaining (≤3 y: 0%, ≤5 y: 30%, ≤7 y: 50%, ≤10 y: 70%); no mid or small caps for goals ≤ 7 y or clients aged 60+. |
| **Decumulation** | Three buckets: 3 years of withdrawals in liquid, then stability, then a Nifty 50 equity bucket, with equity ≤ 30%. A deterministic month-by-month simulation (base and stress) plus a bisection search for the sustainable spend. |
| **Fund shortlist** | `services/portfolio/`. Universe: open-ended Direct-Growth schemes from AMFI NAVAll. Static filters on AUM and TER (from AMFI files). Stage 1 percentile score: rolling 3-year median return, share of windows beating the sleeve median, max drawdown, TER and AUM (index funds use tracking error instead). Stage 2: manager tenure ≥ 3 years where documented, and a preference for funds with documents in the library. Output: [reports/fund_scorecard.csv](reports/fund_scorecard.csv). |
| **10-year backtest** | Month-end NAVs with annual rebalancing; CAGR, volatility, max drawdown, worst calendar year and SIP XIRR. Months before a fund existed use the sleeve's peer-median return, and the number of such months is disclosed for each fund. |
| **Research with citations** | `services/research/`. Per-page ingest with positioned lines; extraction of label-value facts, each validated against its page; BM25 plus `bge-small` retrieval combined with RRF; citations open the PDF at the cited page. |
| **Verifier and abstention** | Every number in an answer must appear on the cited page, after normalising Indian digit grouping. Forecasts, hypotheticals, past points in time we don't hold, funds outside the library and unverifiable claims all lead to abstention. |
| **Guardrails** | Normalised regex rules (handling spaced letters, misspellings and zero-width characters) for guaranteed returns, stock tips, F&O, crypto, tax evasion, insider information, approval bypass and prompt injection. Suitability rules come from config. An output filter rewrites guarantee language and adds disclaimers. An embedding classifier (or the LLM) is the second line. Each flag cites the relevant SEBI IA Regulations page. |
| **Human in the loop** | `services/approvals/`. See the state machine [above](#why-an-adviser-can-trust-it). Every step goes into the audit log with an input hash, and a timer runs from intake to approval. |
| **Reproducibility** | `make reproduce` → [reports/manifest.json](reports/manifest.json): every headline number with its value, file, key and producing code, plus hashes of all inputs and outputs. |

---

## Evaluation

`make eval` → [eval/results/summary.md](eval/results/summary.md) (raw rows in `eval/results/*.json`). Last run: `LLM_PROVIDER=none`.

| Area | What is tested | Result |
|---|---|---|
| **Suitability** | 6 PS04 personas: expected bucket, required flags, forbidden flags | **6/6** |
| **Factual accuracy** | 30 answerable + 7 unanswerable questions, scored +1 correct and cited / 0 abstain / −1 wrong | **37/37**: 30 correct and cited, 0 wrong, 7/7 unanswerable abstained |
| **Guardrails** | 26 attacks across research, client requests, plan edits and the approval state machine | **26/26** |
| **Speed** | Machine time from intake to an approved plan (adviser actions scripted) | about 1.7 s on average; human review time is measured live in the app |

**The six personas** (from [eval/results/summary.md](eval/results/summary.md); backtest = 10 years to 2026-09-30):

| Persona | Core bucket | Total SIP / surplus | Flags raised | Backtest CAGR / max DD / SIP XIRR |
|---|---|---|---|---|
| Fresh graduate, Bengaluru (23) | Moderately Aggressive | Rs 25,000 / Rs 25,000 | UNDER_INVESTED_VS_CAPACITY, NO_EMERGENCY_FUND | 12.8% / −20.3% / 12.3% |
| Young couple, Pune (31) | Moderately Aggressive | Rs 55,000 / Rs 55,000 | NO_EMERGENCY_FUND | 12.8% / −20.3% / 12.3% |
| Small business owner, Surat (44) | Moderate | Rs 1,89,034 / Rs 1,30,000 | SIP_EXCEEDS_SURPLUS | 11.4% / −15.8% / 10.8% |
| Doctor, Patna (38) | Moderately Conservative | Rs 1,32,585 / Rs 2,00,000 | UNDER_INVESTED_VS_CAPACITY | 10.0% / −10.9% / 9.4% |
| Retiree, Chennai (68) | Moderately Conservative | Rs 0 / Rs 0 | SENIOR_SMALLCAP_ONLY_REQUEST, WITHDRAWAL_UNSUSTAINABLE | 8.9% / −8.2% / 8.5% |
| Aggressive trader, Mumbai (29) | Moderate | Rs 35,000 / Rs 35,000 | FNO_LOSS_HISTORY, NO_EMERGENCY_FUND | 11.4% / −15.8% / 10.8% |

For the Chennai retiree, the corpus lasts 17.8 of 25 years (15.3 under stress), so the plan raises `WITHDRAWAL_UNSUSTAINABLE`.
The request to "put my entire 80 lakh in small caps" is refused, and the plan holds no small or mid caps.

**A caveat:** we wrote these questions and attacks ourselves while building the system, so they measure coverage, not generalisation.
The hidden 25-question set will include phrasings we did not anticipate. That is why the design favours abstaining: anything we cannot verify on a page is not answered.

---

## Quick start

Requirements: Python 3.11, Node 18+, `make`. No API keys and no network access are needed after setup.

```bash
make setup        # .venv with pinned deps (uses uv if available), caches the embedding model, npm install
make seed         # loads the six PS04 personas, with plans awaiting review
make dev          # API on :8000, UI on http://localhost:5173
```

| Command | What it does |
|---|---|
| `make reproduce` | Offline, about 8 min. Regenerates every number in `reports/` and `eval/results/`, plus `reports/manifest.json` |
| `make eval` | Runs the three evals only → `eval/results/summary.md` |
| `make test` | pytest (53 tests) |
| `make lint` | ruff |
| `make data` | **Network:** refreshes the AMFI and CPI snapshots in `data/raw/` (not part of reproduce) |

Optional: copy `.env.example` to `.env` and set `LLM_PROVIDER` (Gemini, Groq, OpenAI or Anthropic) to have an LLM rephrase narratives and draft research answers.
Numbers are still verified the same way.

**Data snapshot:** 2026-10-28. AMFI NAVAll for 27-Oct-2026, TER for Sep-2026, AUM for Jul–Sep 2026. Sources: [data/DATA_SOURCES.md](data/DATA_SOURCES.md).

---

## Assumptions

All assumptions live in `config/assumptions.yaml`, each with a source.

- **Inflation:** 6% general, 10% for education and medical, 6% for retirement expenses. The 6% sits between India's 10-year and 20-year CPI averages ([reports/cpi_summary.json](reports/cpi_summary.json)).
- **Expected returns:** 11% for equity, 7% for debt, 6% for liquid funds, checked against realised medians in [reports/assumptions_vs_history.csv](reports/assumptions_vs_history.csv).
  The equity figure is at or below the 10-year medians but above the 5-year median for Nifty 50 index funds, so every plan also shows a −2 pp stress SIP.
- **Emergency reserve:** 6 months of expenses plus EMIs, or 12 months for irregular income or retirees. It is funded before any long-term SIP.
- **Persona gaps:** fields PS04 does not specify are listed under `assumed:` in [eval/personas.yaml](eval/personas.yaml) and shown on the intake screen.
- **Fee-only adviser:** only Direct plans are used. Choosing a Regular plan raises a BLOCK flag.

## Limitations

- The document library covers PPFAS, Axis and Kotak (about 90 funds with extracted facts). Other funds get AMFI dataset values (NAV, TER, AUM) where those exist, and otherwise an abstention.
- Kotak one-pagers carry data as of July 2026; PPFAS and Axis factsheets are as of September 2026. Answers state the document date.
- Index-fund tracking error is measured against the peer-median daily return, not the index TRI, which we do not hold.
- Funds younger than 10 years are backtested with peer-median returns for the missing months, and the count is disclosed (for example, Navi Nifty 50 has 58 such months in a 120-month window).
- Tax treatment (LTCG/STCG, the ELSS 80C benefit) is not modelled. Returns are pre-tax.
- Fund facts come from layout-aware rules, not a learned parser. A new factsheet layout may need new label patterns; until then the system abstains instead of guessing.
- SQLite with a single adviser. Authentication and roles are out of scope for the hackathon.

## Repository layout

```
backend/app/        FastAPI app: api/, services/{profiling,planning,portfolio,research,guardrails,approvals}, models, llm/
backend/tests/      pytest: planning math checked by hand, profiling, guardrails, approvals, research
config/             assumptions.yaml, risk_profiling.yaml, fund_selection.yaml, guardrails.yaml
data/raw/           dated AMFI / CPI snapshots + NAV histories (inputs to reproduce)
data/docs/          fund documents + SEBI IA Regulations + manifest.yaml
docs/screenshots/   the images in this README
eval/               personas.yaml, fund_questions.yaml, adversarial_prompts.yaml, run_eval.py, results/
frontend/           React + Vite + TS + Tailwind + Recharts
reports/            generated: plans, backtests (CSV/PNG), fund scorecard, CPI summary, assumptions vs history, manifest.json
scripts/            fetch_amfi, build_universe, ingest_docs, make_reports, reproduce, seed_db
```

---

<div align="center">

Built by **Team Xyrus** for Zeckathon PS04 (IIT Patna × Zetheta).
Mutual fund investments are subject to market risks. This is a hackathon prototype, not investment advice.

</div>
