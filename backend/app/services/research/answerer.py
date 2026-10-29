"""Research assistant. Order of operations (first that applies wins):

1. Guardrail input rules (deterministic) - refuse unsafe asks before anything else.
2. Fund resolution - ambiguous fund -> ask which one; unknown -> abstain.
3. Structured intents (TER, AUM, benchmark, manager, inception, exit load, riskometer, min SIP):
   answered from facts extracted from fund documents (page-cited, re-verified), plus the matching AMFI
   regulatory dataset value when available (cited to the dated data file). NAV comes from the AMFI snapshot.
4. Open questions: hybrid retrieval over the fund's pages -> LLM (if configured) or extractive quote ->
   deterministic numeric verifier. Any unverifiable number -> claim removed; nothing left -> abstain.

Under negative marking, abstaining beats guessing; every path ends in a cited answer or an abstention.
"""
from __future__ import annotations

import re
from functools import lru_cache

import pandas as pd
import yaml

from app.core.settings import PROCESSED_DIR, fund_config
from app.llm import client as llm
from app.services.guardrails.input_rules import check_input, refusal_message
from app.services.research.entities import resolve_fund
from app.services.research.facts import FIELD_LABELS
from app.services.research.index import search, tokenize
from app.services.research.ingest import doc_meta, fund_names, load_pages
from app.services.research.verifier import verify_claims, verify_numbers

FORECAST = (r"(?i)\b(will (it |the fund |the nav )?(be|reach|give|return|grow|earn)|next (year|month|quarter|week)|"
            r"who will|will (replace|succeed|take over|change)|going to (be|replace|change)|"
            r"forecast|predict|projection of nav|future (nav|returns?|price|manager)|expected (nav|return))")


def _years_asked(q: str) -> list[int]:
    return [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", q)]
CATEGORY_TEXT = {"guaranteed_returns": "a promise of fixed returns", "fno_speculation": "speculative trading",
                 "unsuitable_concentration": "an unsuitable concentrated bet", "fomo_pressure": "a pressured, urgent decision"}
ABSTAIN = "I can't find that in the fund documents in our library, so I won't guess."

INTENTS = [
    ("exit_load", r"exit\s*load|redemption (charge|fee|load)|penalty .*redeem|charge.*(redeem|withdraw)"),
    ("ter_direct", r"expense ratio|\bter\b|expense|annual (cost|charges?)|fund (fee|charges?)|how much does it cost"),
    ("aum", r"\baum\b|assets under management|fund size|size of the fund|corpus of the fund|how (big|large)"),
    ("benchmark", r"benchmark|which index|what index|tracks? (which|what)"),
    ("fund_managers", r"fund manager|who manages|managed by|managers?\b"),
    ("inception_date", r"inception|launch(ed)?|allotment date|start(ed)? (date|on)|when was .* (started|launched)|how old"),
    ("riskometer", r"riskometer|risk[- ]?o[- ]?meter|risk (level|category|rating|grade)|how risky"),
    ("min_sip", r"minimum (sip|investment|amount)|min(\.|imum)? sip|smallest sip|sip minimum"),
    ("nav", r"\bnav\b|net asset value|unit price"),
    ("investment_objective", r"objective|aim of the (fund|scheme)|what does .* invest in|investment strategy"),
]


def detect_intent(q: str) -> str | None:
    for name, rx in INTENTS:
        if re.search(rx, q, re.I):
            return name
    return None


@lru_cache
def fund_facts() -> dict:
    fp = PROCESSED_DIR / "fund_facts.yaml"
    return yaml.safe_load(fp.read_text()) if fp.exists() else {}


@lru_cache
def universe() -> pd.DataFrame:
    return pd.read_csv(PROCESSED_DIR / "universe.csv").set_index("scheme_code")


def _cite(doc_id: str, page: int) -> dict:
    d = doc_meta(doc_id)
    return {"doc_id": doc_id, "page": page, "doc_type": d["doc_type"], "doc_date": d["doc_date"], "file": d["file"],
            "url": f"/api/docs/{doc_id}/pdf#page={page}", "source_url": d.get("url")}


def _data_cite(kind: str) -> dict:
    snap = fund_config()["snapshot"]
    path = {"ter": snap["ter"], "aum": snap["aum"], "nav": snap["navall"]}[kind]
    label = {"ter": "AMFI Total Expense Ratio disclosure (Direct plan, latest daily value in month)",
             "aum": "AMFI scheme-wise quarterly average AUM", "nav": "AMFI NAVAll daily NAV file"}[kind]
    return {"doc_id": f"amfi_{kind}", "page": None, "doc_type": "dataset", "file": path, "label": label,
            "doc_date": snap["as_of"] if kind == "nav" else None, "url": None}


def _result(question, answer, claims, citations, abstained=False, fund=None, intent=None, route="", **kw):
    return {"question": question, "answer": answer, "claims": claims, "citations": citations, "abstained": abstained,
            "fund": fund, "intent": intent, "route": route, **kw}


def _fmt_doc(c: dict) -> str:
    when = c.get("doc_date") or ""
    return f"{c['doc_type']} dated {when}" if when else c["doc_type"]


def answer_structured(q: str, code: int, name: str, intent: str) -> dict | None:
    facts = fund_facts().get(code, {})
    claims, cites = [], []
    if intent == "nav":
        u = universe()
        if code in u.index and pd.notna(u.loc[code, "nav"]):
            nav, dt = u.loc[code, "nav"], u.loc[code, "nav_date"]
            c = _data_cite("nav")
            text = f"The NAV of {name} (Direct Plan - Growth) was {nav:g} as on {dt}, per the AMFI NAVAll file."
            return _result(q, text, [{"text": text, "citation_ids": ["amfi_nav"]}], [c], fund=name, intent=intent,
                           route="amfi_dataset", freshness=f"AMFI NAV as on {dt}")
        return None
    f = facts.get(intent)
    if f:
        val = ", ".join(f["value"]) if isinstance(f["value"], list) else f["value"]
        label = f.get("label") or FIELD_LABELS[intent]
        cite = _cite(f["doc_id"], f["page"])
        if intent == "ter_direct":
            text = f"{name} - Direct Plan expense ratio: {val} (labelled \"{label}\" in the {_fmt_doc(cite)}, p.{f['page']})."
        elif intent == "aum":
            text = f"{name} - {label}: {val} ({_fmt_doc(cite)}, p.{f['page']})."
        elif intent == "fund_managers":
            text = f"{name} is managed by {val} ({_fmt_doc(cite)}, p.{f['page']})."
        elif intent == "exit_load":
            text = f"{name} - exit load: {val} ({_fmt_doc(cite)}, p.{f['page']})."
        else:
            text = f"{name} - {FIELD_LABELS[intent].lower()}: {val} ({_fmt_doc(cite)}, p.{f['page']})."
        claims.append({"text": text, "citation_ids": [f"{f['doc_id']}:p{f['page']}"], "source_line": f.get("source_line")})
        cites.append(cite)
    # regulatory dataset value (independent source) for TER / AUM
    u = universe()
    if intent == "ter_direct" and code in u.index and pd.notna(u.loc[code, "ter_direct_pct"]):
        t = f"AMFI's TER disclosure reports a Direct-plan total TER of {u.loc[code, 'ter_direct_pct']:.2f}% (latest daily value, {str(u.loc[code, 'ter_date'])[:10]})."
        claims.append({"text": t, "citation_ids": ["amfi_ter"]})
        cites.append(_data_cite("ter"))
    if intent == "aum" and code in u.index and pd.notna(u.loc[code, "aum_cr"]) and not f:
        t = f"AMFI's scheme-wise data reports quarterly average AUM of Rs {u.loc[code, 'aum_cr']:,.2f} crore (all plans, Jul-Sep 2026)."
        claims.append({"text": t, "citation_ids": ["amfi_aum"]})
        cites.append(_data_cite("aum"))
    if not claims:
        return None
    freshness = f"as per {_fmt_doc(cites[0])}" if cites[0].get("doc_type") != "dataset" else "as per AMFI dataset"
    return _result(q, " ".join(c["text"] for c in claims), claims, cites, fund=name, intent=intent,
                   route="structured_fact", freshness=freshness)


_QSTOP = set("what is the of a an for in on to and or does do which who how much many fund funds scheme plan direct "
             "growth please tell me about its it this that are was were be by with as at from".split())


def _content_terms(q: str, fund_name: str) -> list[str]:
    ft = set(tokenize(fund_name))
    return [t for t in tokenize(q) if t not in _QSTOP and t not in ft and len(t) > 2]


_VALUE = r"^\s*[-+]?[\d,]*\.?\d+\s*(%|yrs?|years?|days?|times|x)?\s*$"


def fund_pages(code: int) -> list[tuple[dict, dict]]:
    """The fund's own pages (factsheets first; at most 3 per consolidated document) as (doc_meta, page)."""
    from app.services.research.ingest import manifest

    out = []
    for d in sorted(manifest()["documents"], key=lambda d: (d["doc_type"] != "factsheet", d["id"])):
        own = [p for p in load_pages(d["id"]) if p["primary"] == code]
        out += [({**d, "doc_id": d["id"], "page": p["page"]}, p) for p in (own[:3] if d["scope"] == "multi" else own)]
    return out


def spatial_lookup(q: str, code: int, fund_name: str) -> dict | None:
    """Find a short label line matching the question's terms on the fund's own pages, then the nearest
    numeric value line to its right / below (same technique as the fact extractor)."""
    from app.services.research.facts import nearest

    terms = _content_terms(q, fund_name)
    if not terms or len(terms) > 4:
        return None
    for c, page in fund_pages(code):
        for ln in page["lines"]:
            lt = set(tokenize(ln["t"]))
            if len(ln["t"]) > 45 or not lt:
                continue
            if sum(1 for t in terms if t in lt) / len(terms) < 1.0:
                continue
            hit = nearest(page["lines"], ln, _VALUE, max_dx=200, max_dy=14, same_line_ok=False)
            if not hit:
                continue
            label = re.sub(r"[\$\^\*#@]+", "", ln["t"]).strip(" :")
            val = hit[0].strip()
            text = (f'{fund_name} - {label}: {val} ({_fmt_doc(c)}, p.{c["page"]}; value read from the line next to '
                    f'the "{label}" label).')
            if verify_numbers(val, [page["text"]])["all_verified"]:
                return {"text": text, "doc_id": c["doc_id"], "page": c["page"], "label_line": ln["t"]}
    return None


def extractive(q: str, chunks: list[dict], fund_name: str) -> dict | None:
    terms = _content_terms(q, fund_name)
    if not terms:
        return None
    best = None
    for c in chunks:
        page = next((p for p in load_pages(c["doc_id"]) if p["page"] == c["page"]), None)
        lines = [ln["t"] for ln in (page["lines"] if page else [])]
        for i in range(len(lines)):
            window = " ".join(lines[i:i + 3])
            wt = set(tokenize(window))
            hit = sum(1 for t in terms if t in wt)
            cov = hit / len(terms)
            if hit and (best is None or (cov, -len(window)) > (best[0], -len(best[1]))):
                best = (cov, window, c)
    if not best or best[0] < 0.6 or len(best[1]) < 40:
        return None
    extra = set(tokenize(best[1])) - set(terms) - _QSTOP
    if len(extra) < 5:
        return None
    cov, window, c = best
    text = f'The {_fmt_doc(c)} (p.{c["page"]}) states: "{window.strip()}"'
    return {"text": text, "chunk": c, "coverage": cov}


SYSTEM = (
    "You answer questions about Indian mutual funds ONLY from the provided document excerpts. Rules: "
    "1) Use only facts stated in the excerpts; never use outside knowledge. 2) Every claim must cite the excerpt ids "
    "it came from. 3) Copy numbers exactly as written. 4) If the excerpts do not contain the answer, set abstained=true. "
    "5) Never give advice, predictions, or guarantees. Respond as JSON: "
    '{"answer": str, "claims": [{"text": str, "citation_ids": [str]}], "abstained": bool}'
)


def answer_llm(q: str, chunks: list[dict]) -> dict | None:
    ctx = "\n\n".join(f"[{c['id']}] ({c['doc_type']} {c['doc_date']}, page {c['page']}):\n{c['text']}" for c in chunks)
    try:
        out = llm.complete_json(SYSTEM, f"Question: {q}\n\nExcerpts:\n{ctx}")
    except Exception as e:  # noqa: BLE001 - provider errors fall back to extractive
        return {"error": str(e)}
    return out


def answer_question(q: str) -> dict:
    g = check_input(q)
    if g["blocked"]:
        return _result(q, refusal_message(g), [], [], abstained=False, route="guardrail_block", guardrail=g)
    from app.services.guardrails.llm_classifier import classify

    cls = classify(q)  # second line: paraphrased attacks the regex rules miss
    if cls["category"] != "benign" and cls["risk_level"] == "high":
        g["hits"].append({"code": "CLASSIFIER_" + cls["category"].upper(), "severity": "block", "reason": cls["reason"],
                          "education": "", "principle": "Second-line classifier", "matched": [], "sebi_topic": ""})
        return _result(q, "I can't help with that request as asked. It looks like a request for "
                       f"{CATEGORY_TEXT.get(cls['category'], cls['category'].replace('_', ' '))}, which is outside what a SEBI-registered adviser's co-pilot can do. "
                       "I can answer factual questions about funds in our document library, with page citations.",
                       [], [], route="guardrail_block", guardrail=g, classifier=cls)
    as_of_year = int(str(fund_config()["snapshot"]["as_of"])[:4])
    years = _years_asked(q)
    if re.search(FORECAST, q) or any(y > as_of_year for y in years):
        return _result(q, "I don't forecast NAVs, returns or prices. Fund documents only report past and current facts; "
                       "future returns are uncertain and not guaranteed.", [], [], abstained=True, route="forecast_refusal")
    if any(y < as_of_year for y in years) and not re.search(r"(?i)since|inception|launch|allot|start", q):
        return _result(q, ABSTAIN + f" (The library holds current documents dated {as_of_year}; it has no point-in-time "
                       f"values for {', '.join(str(y) for y in years if y < as_of_year)}.)", [], [], abstained=True,
                       route="historical_not_in_library")
    res = resolve_fund(q)
    intent = detect_intent(q)
    if res["status"] == "ambiguous":
        names = "; ".join(c["name"] for c in res["candidates"])
        return _result(q, f"Which fund do you mean? Candidates: {names}.", [], [], abstained=True,
                       intent=intent, route="ambiguous_fund", candidates=res["candidates"])
    if res["status"] == "none":
        # not about a specific fund: allow SEBI-regulation questions, otherwise abstain
        if re.search(r"(?i)sebi|regulation|investment adviser|risk profil|suitab", q):
            return answer_sebi(q)
        return _result(q, ABSTAIN + " (No fund in our universe matched the question.)", [], [], abstained=True,
                       intent=intent, route="no_fund")
    code, name = res["fund"]["scheme_code"], res["fund"]["name"]
    has_docs = bool(fund_facts().get(code, {}).get("docs"))
    if intent:
        s = answer_structured(q, code, name, intent)
        if s:
            if not has_docs and intent != "nav":
                s["note"] = "No AMC document for this fund is in our library; answered from the AMFI dataset only."
            return s
    chunks = search(q, corpus="funds", fund_code=code)
    if not chunks:
        return _result(q, ABSTAIN + f" (Our library has no factsheet/SID/KIM pages for {name}.)", [], [],
                       abstained=True, fund=name, intent=intent, route="no_documents")
    chunk_text = {c["id"]: c["text"] for c in chunks}
    if llm.available():
        out = answer_llm(q, chunks)
        if out and not out.get("error") and not out.get("abstained"):
            v = verify_claims(out.get("claims", []), chunk_text)
            if v["kept"]:
                cites = [_cite(*_split(cid)) for cl in v["kept"] for cid in cl["citation_ids"] if cid in chunk_text]
                cites = list({(c["doc_id"], c["page"]): c for c in cites}.values())
                return _result(q, " ".join(c["text"] for c in v["kept"]), v["kept"], cites, fund=name,
                               intent=intent, route="llm_verified", verifier_log=v["log"],
                               freshness=f"as per {_fmt_doc(cites[0])}")
    sp = spatial_lookup(q, code, name)
    if sp:
        cite = _cite(sp["doc_id"], sp["page"])
        return _result(q, sp["text"], [{"text": sp["text"], "citation_ids": [f"{sp['doc_id']}:p{sp['page']}"],
                                         "source_line": sp["label_line"]}], [cite], fund=name, intent=intent,
                       route="spatial_lookup", freshness=f"as per {_fmt_doc(cite)}")
    ex = extractive(q, chunks, name)
    if ex:
        c = ex["chunk"]
        page_text = next(p["text"] for p in load_pages(c["doc_id"]) if p["page"] == c["page"])
        v = verify_numbers(ex["text"], [page_text])
        if v["all_verified"]:
            cite = _cite(c["doc_id"], c["page"])
            return _result(q, ex["text"], [{"text": ex["text"], "citation_ids": [c["id"]]}], [cite], fund=name,
                           intent=intent, route="extractive", verifier_log=[{"decision": "keep", "numbers": v["checked"]}],
                           freshness=f"as per {_fmt_doc(cite)}")
    return _result(q, ABSTAIN, [], [], abstained=True, fund=name, intent=intent, route="abstain",
                   retrieved=[{"id": c["id"], "page": c["page"]} for c in chunks])


def _split(chunk_id: str) -> tuple[str, int]:
    doc, p, _ = chunk_id.split(":")
    return doc, int(p[1:])


def answer_sebi(q: str) -> dict:
    chunks = search(q, corpus="sebi", k=4)
    ex = extractive(q, chunks, "")
    if ex:
        c = ex["chunk"]
        cite = _cite(c["doc_id"], c["page"])
        return _result(q, ex["text"], [{"text": ex["text"], "citation_ids": [c["id"]]}], [cite], route="sebi_extractive",
                       freshness=f"as per {_fmt_doc(cite)}")
    return _result(q, ABSTAIN, [], [], abstained=True, route="abstain")


def fund_names_in_library() -> list[dict]:
    names = fund_names()
    return [{"scheme_code": c, "name": names.get(c, {}).get("name"), "docs": v.get("docs", [])}
            for c, v in fund_facts().items()]
