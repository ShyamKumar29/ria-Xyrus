"""Layout-aware fact extraction from factsheet pages (positions of label and value lines).

Factsheet PDFs separate labels from values in the text stream, so we locate a label line and take the nearest
matching value line to its right (same row) or below (same column). Every extracted fact records doc, page, the
document's own label for the number (e.g. "Base Expense Ratio" vs "Total Expense Ratio") and the source line.
Each candidate value is re-verified against the page text; field validators reject implausible values.
When nothing passes, the fact is simply absent and the research assistant abstains.
"""
from __future__ import annotations

import re

from dateutil import parser as dparser

from app.services.research.ingest import fund_names, load_pages, manifest, name_variants, squash
from app.services.research.verifier import verify_numbers

PCT = r"\d{1,2}\.\d{1,3}\s*%"
NUMDEC = r"^\s*\d{1,2}\.\d{1,3}\s*%?\s*$"
AMOUNT_CR = r"(?:₹|`|Rs\.?|INR)?\s*[\d,]+(?:\.\d+)?\s*(?:Cr\.?|crs?\.?|Crores?|crore)(?![a-z])"
DATE = (r"(?:\d{1,2}(?:st|nd|rd|th)?[\s\-/]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s\-/,]+\d{2,4}"
        r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s*\d{4})")
PERSON = r"(?:Mr|Ms|Mrs|Dr)\.?\s+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,3}"
PERSON_STRICT = r"\b(?:Mr|Ms|Mrs|Dr)\.\s*[A-Z][a-z]+(?:\s+(?!Mr\b|Ms\b|Mrs\b|Dr\b)[A-Z][a-z]+){0,3}"

FIELD_LABELS = {
    "ter_direct": "Expense ratio (Direct plan)",
    "aum": "AUM",
    "benchmark": "Benchmark",
    "fund_managers": "Fund manager(s)",
    "inception_date": "Inception / allotment date",
    "exit_load": "Exit load",
    "riskometer": "Riskometer",
    "min_sip": "Minimum SIP amount",
    "investment_objective": "Investment objective",
}


def _cx(ln):
    return (ln["x0"] + ln["x1"]) / 2


def _row_overlap(a: dict, b: dict) -> bool:
    ca, cb = (a["y0"] + a["y1"]) / 2, (b["y0"] + b["y1"]) / 2
    return abs(ca - cb) <= max(a["y1"] - a["y0"], b["y1"] - b["y0"]) * 0.7


def nearest(lines: list[dict], label: dict, value_re: str, max_dx: float = 260, max_dy: float = 90,
            same_line_ok: bool = True) -> tuple[str, dict] | None:
    """Nearest line matching value_re to the right of (same row) or below (same column) the label line."""
    vr = re.compile(value_re, re.I)
    if same_line_ok:
        m = vr.search(_after_colon(label["t"]))
        if m:
            return m.group(0), label
    best = None
    for ln in lines:
        if ln is label:
            continue
        m = vr.search(ln["t"])
        if not m:
            continue
        if _row_overlap(label, ln) and -5 <= ln["x0"] - label["x1"] <= max_dx:
            score = max(ln["x0"] - label["x1"], 0)
        elif 0 <= ln["y0"] - label["y1"] + 3 <= max_dy and ln["x0"] < label["x1"] + 40 and ln["x1"] > label["x0"] - 40:
            score = 1000 + 2.0 * (ln["y0"] - label["y1"])  # same-row matches always win
        else:
            continue
        if best is None or score < best[0]:
            best = (score, m.group(0), ln)
    return (best[1], best[2]) if best else None


def _labels(lines, rx):
    r = re.compile(rx, re.I)
    return [ln for ln in lines if r.search(ln["t"])]


def _right(lines, lab, max_dx=260):
    return sorted([ln for ln in lines if ln is not lab and _row_overlap(lab, ln) and -5 <= ln["x0"] - lab["x1"] <= max_dx],
                  key=lambda x: x["x0"])


def _below(lines, lab, max_dy=40, slack=35):
    return sorted([ln for ln in lines if 0 <= ln["y0"] - lab["y1"] + 2 <= max_dy
                   and ln["x1"] > lab["x0"] - slack and ln["x0"] < lab["x1"] + slack and ln is not lab],
                  key=lambda x: (x["y0"], x["x0"]))


def _after_colon(t):
    return t.split(":", 1)[1].strip() if ":" in t else ""


def _first_match(rx, cands):
    r = re.compile(rx, re.I)
    for ln in cands:
        m = r.search(ln["t"])
        if m:
            return m.group(0), ln
    return None


# ---------- validators ----------
def _valid_date(s: str) -> bool:
    try:
        d = dparser.parse(re.sub(r"(\d)(st|nd|rd|th)", r"\1", s), fuzzy=True)
    except (ValueError, OverflowError):
        return False
    return 1960 <= d.year <= 2026


def _valid_benchmark(s: str) -> bool:
    s2 = re.sub(r"(?i)\(tier \d\)", "", s)
    return len(s2.strip()) >= 8 and bool(re.search(r"(?i)nifty|bse|sensex|crisil|s&p|msci|index|\btri\b", s2)) and \
        not re.search(r"(?i)tier|tracking error|^[\-\d]|\bltd\b|limited|bank of|investors should|benchmark:", s2)


def _valid_exit_load(s: str) -> bool:
    return bool(re.search(r"(?i)redeem|redemption|switch|allotment|^nil\b", s)) and \
        not re.search(r"(?i)\bLtd\b|TRI\)|alpha|data as on", s)


def _clean_benchmark(s: str) -> str:
    s = re.sub(r"\s+(January|February|March|April|May|June|July|August|September|October|November|December)\b.*$", "", s.strip())
    s = re.sub(r"\s+[\d,]+(\.\d+)?\s*$", "", s)
    return re.sub(r"\s+", " ", s).strip(" :")


# ---------- field extractors (each returns list of (value, src_line, doc_label, priority)) ----------
def ter_from_page(lines):
    out = []
    anchors = _labels(lines, r"^\s*(base |total )?expense(s)? ratio")
    for lab in _labels(lines, r"^\s*Direct(\s+Plan)?\s*[:\-]?\s*$|^\s*Direct(\s+Plan)?\s*:"):
        anc = [a for a in anchors if abs(a["y0"] - lab["y0"]) < 120 and abs(a["x0"] - lab["x0"]) < 300]
        if not anc:
            continue
        val = None
        m = re.search(PCT, _after_colon(lab["t"]))
        if m:
            val = m.group(0)
        else:
            hit = _first_match(PCT, _right(lines, lab, 300))
            val = hit[0] if hit else None
        if val:
            label = min(anc, key=lambda a: abs(a["y0"] - lab["y0"]))["t"].strip(" *:")
            out.append((val, lab, label, 1))
    return out


def ter_from_table(lines, codes):
    """TER disclosure tables (e.g. Axis 'Total Expenses Ratio' page): rightmost 'Direct' column = total TER."""
    if not _labels(lines, r"total\s*expenses?\s*ratio"):
        return {}
    heads = _labels(lines, r"^\s*Direct\s*$")
    if len(heads) < 2:
        return {}
    total_col = max(heads, key=_cx)
    out = {}
    for ln in lines:
        s = squash(ln["t"])
        for c in codes:
            if c in out:
                continue
            if any(s == v or s == v + "fund" or s.startswith(v) and len(s) - len(v) < 3 for v in name_variants(c)):
                vals = [x for x in lines if _row_overlap(ln, x) and re.match(NUMDEC, x["t"]) and abs(_cx(x) - _cx(total_col)) < 18]
                if vals:
                    out[c] = (vals[0]["t"].strip().rstrip("%") + "%", vals[0], "Total Expense Ratio - Direct (TER disclosure table)", 0)
    return out


def aum_from_page(lines):
    out = []
    for lab in _labels(lines, r"^\s*AUM\b\s*(as on[^:]*)?:"):
        if re.search(r"(?i)average|aaum", lab["t"]):
            continue
        m = re.search(AMOUNT_CR, _after_colon(lab["t"]))
        hit = (m.group(0), lab) if m else _first_match(AMOUNT_CR, _right(lines, lab, 320))
        if hit:
            asof = re.search(DATE, lab["t"])
            out.append((hit[0], hit[1], lab["t"].strip(" :") if asof else "AUM", 0))
    for lab in _labels(lines, r"^\s*AS ON\s+\d"):  # Axis: "AUM / AS ON 30th September, 2026" then value below
        hit = _first_match(AMOUNT_CR, _below(lines, lab, 14, 25))
        if hit:
            out.append((hit[0], hit[1], "AUM " + re.sub(r"\s+", " ", lab["t"].strip().lower()), 0))
    return out


def benchmark_from_page(lines):
    out = []
    for lab in _labels(lines, r"^\s*Benchmark(\s+Name)?\s*\**\s*:"):
        parts = [_after_colon(lab["t"])] if _after_colon(lab["t"]) else []
        r = _right(lines, lab, 200)
        if r and not parts:
            parts.append(r[0]["t"])
            cur = r[0]
            for _ in range(2):  # wrapped continuation lines in the same value column
                nxt = [x for x in _below(lines, cur, 10, 5) if abs(x["x0"] - r[0]["x0"]) < 6]
                if not nxt or ":" in nxt[0]["t"]:
                    break
                parts.append(nxt[0]["t"])
                cur = nxt[0]
        txt = _clean_benchmark(" ".join(parts))
        if _valid_benchmark(txt):
            out.append((txt, lab, "Benchmark", 0))
    for lab in _labels(lines, r"^\s*BENCHMARK\s*$"):
        b = [ln for ln in _below(lines, lab, 30, 30) if abs(_cx(ln) - _cx(lab)) < 40]
        if b:
            txt = _clean_benchmark(b[0]["t"])
            if _valid_benchmark(txt):
                out.append((txt, b[0], "Benchmark", 0))
    return out


_NOT_NAME = {"Issuer", "Portfolio", "Rating", "Chief", "Fund", "Executive", "Senior", "Associate", "Total", "Managing",
             "Dedicated", "Equity", "Debt", "Tata", "Steel", "Kotak", "Mahindra", "Consultancy", "Cummins", "India",
             "Limited", "Bank", "Industries", "Motors", "Finance", "Housing", "Power", "Corporation", "Services", "Name",
             "Since", "Experience", "Vice", "President", "Manager", "Head", "Investment", "Officer"}


def _clean_name(n: str) -> str:
    toks = n.split()
    keep = [toks[0]]
    for t in toks[1:]:
        if t in _NOT_NAME or len(keep) >= 4:
            break
        keep.append(t)
    return " ".join(keep)


def managers_from_page(lines):
    out = []
    for lab in _labels(lines, r"fund manager"):
        if re.search(r"(?i)performance|managed by|other schemes|refer", lab["t"]):
            continue
        names = re.findall(PERSON, lab["t"])
        header = ":" not in lab["t"]
        lo, hi = (-45, 45) if header else (-5, 45)
        block = [ln for ln in lines if 0 < ln["y0"] - lab["y0"] <= 220 and lo < ln["x0"] - lab["x0"] < hi]
        # wrapped continuation of names written after the label's colon (e.g. "Kurian &" / "Mr. X")
        cont = sorted([ln for ln in lines if 0 < ln["y0"] - lab["y0"] <= 26 and lab["x1"] - 10 < ln["x0"] < lab["x1"] + 200
                       and re.fullmatch(r"[A-Za-z.&,\s]{2,40}", ln["t"].strip())], key=lambda x: x["y0"])
        head = re.sub(r"\s+", " ", " ".join([lab["t"]] + [c["t"] for c in cont]))
        names = re.findall(PERSON_STRICT, head)
        since = {}
        for ln in sorted(block, key=lambda x: (x["y0"], x["x0"])):
            if re.match(r"(?i)\s*(minimum|benchmark|entry load|exit load|load structure|allotment|date of|a?aum\b|folio|portfolio)", ln["t"]):
                break
            found = re.findall(PERSON_STRICT, ln["t"])
            names += found
            m = re.search(r"(?i)managing since\s*:?\s*(.+)$", ln["t"])
            if m and names:
                since.setdefault(names[-1].strip(), m.group(1).strip())
        names = [_clean_name(n) for n in names]
        names = list(dict.fromkeys(n.strip() for n in names))
        if names:
            out.append((names, lab, "Fund Manager(s)", 0, since))
    return out


def inception_from_page(lines):
    out = []
    for lab in _labels(lines, r"date\s*of\s*(inception|allotment)|(inception|allotment)\s*date|scheme inception"):
        m = re.search(DATE, lab["t"])
        cands = [(m.group(0), lab)] if m else []
        if not cands:
            for ln in _right(lines, lab, 300) + _below(lines, lab, 20, 30):
                mm = re.search(DATE, ln["t"])
                if mm:
                    cands.append((mm.group(0), ln))
                    break
        for v, src in cands:
            if _valid_date(v):
                out.append((re.sub(r"\s+", " ", v), src, lab["t"].split(":")[0].strip(" :-/"), 0))
                break
    return out


def exit_load_from_page(lines):
    out = []
    for lab in _labels(lines, r"^\s*Exit Load\s*:?"):
        head = [_after_colon(lab["t"])] if _after_colon(lab["t"]) else []
        col = sorted([ln for ln in lines if 0 < ln["y0"] - lab["y0"] <= 110 and abs(ln["x0"] - lab["x0"]) < 15],
                     key=lambda x: x["y0"])
        for seq in (col, _right(lines, lab, 250)[:1] + col):
            buf = list(head)
            for ln in seq:
                if re.search(r"(?i)^(entry load|load structure|data as on|minimum|available plans|benchmark|"
                             r"folio|scan|investment objective|fund manager)", ln["t"].strip()):
                    break
                buf.append(ln["t"].strip())
                if len(" ".join(buf)) > 450:
                    break
            txt = re.sub(r"\s+", " ", " ".join(buf)).strip(" :")
            if txt.lower().startswith("nil"):
                txt = "Nil"
            pcts = re.findall(PCT.replace("{1,3}", "{1,4}"), txt)
            if len(pcts) >= 5:
                txt = "Graded exit load on redemption by day of holding (Day 1 onwards): " + ", ".join(pcts)
            elif txt != "Nil" and len(txt) < 40:
                continue
            if txt and _valid_exit_load(txt):
                out.append((txt, lab, "Exit Load", 0))
                break
    return out


def riskometer_from_text(text):
    t = re.sub(r"\s+", " ", text)
    for rx in (r"(?i)risk of the scheme is ((?:low to moderate|moderately high|moderate|very high|high|low))\b",
               r"(?i)principal will be at ((?:low to moderate|moderately high|moderate|very high|high|low)) risk"):
        m = re.search(rx, t)
        if m:
            return [(m.group(1).title() + " risk", {"t": m.group(0)}, "Scheme riskometer", 0)]
    return []


def min_sip_from_page(lines):
    out = []
    for lab in [x for x in _labels(lines, r"^\s*(monthly\s+)?SIP\b|^\s*Systematic Investment Plan")
                if len(x["t"]) < 45 and not re.search(r"(?i)performance|return", x["t"])]:
        hit = _first_match(r"(?:₹|`|Rs\.?)\s*[\d,]+", [lab] + _right(lines, lab, 200) + _below(lines, lab, 25, 20))
        if hit:
            out.append((hit[0], hit[1], lab["t"].strip(" :"), 0))
            break
    return out


def objective_from_text(text):
    t = re.sub(r"\s+", " ", text)
    m = re.search(r"(?i)investment objective\s*(of the scheme)?\s*:?\s*(?:is\s+)?(.{40,600}?(?:not be achieved|will be achieved|be realized|achieved)\.?)", t)
    if m:
        return [(m.group(2).strip(), {"t": "Investment Objective"}, "Investment Objective", 0)]
    return []


def candidates_for_page(page: dict) -> dict[str, list]:
    lines = page["lines"]
    return {
        "ter_direct": ter_from_page(lines),
        "aum": aum_from_page(lines),
        "benchmark": benchmark_from_page(lines),
        "fund_managers": managers_from_page(lines),
        "inception_date": inception_from_page(lines),
        "exit_load": exit_load_from_page(lines),
        "riskometer": riskometer_from_text(page["text"]),
        "min_sip": min_sip_from_page(lines),
        "investment_objective": objective_from_text(page["text"]),
    }


def _display(v):
    return ", ".join(v) if isinstance(v, list) else str(v).replace("`", "₹").strip()


def build_fund_facts() -> dict:
    """{scheme_code: {field: {value, label, doc_id, doc_type, doc_date, page, source_line}}}."""
    names = fund_names()
    docs = sorted(manifest()["documents"], key=lambda d: (d["doc_type"] != "factsheet", d["id"]))
    best: dict[int, dict] = {}
    for di, d in enumerate(docs):
        pages = load_pages(d["id"])
        run_count: dict[int, int] = {}
        doc_codes = sorted({c for p in pages for c in p["funds"]})
        for p in pages:
            # consolidated TER tables cover many funds on one page
            for code, (val, src, label, prio) in ter_from_table(p["lines"], doc_codes).items():
                _offer(best, names, code, "ter_direct", val, src, label, prio, di, d, p)
            code = p["primary"]
            if code is None:
                continue
            run_count[code] = run_count.get(code, 0) + 1
            if d["scope"] == "multi" and run_count[code] > 3:  # only the fund's own section, not annexures
                continue
            for field, cands in candidates_for_page(p).items():
                for cand in cands:
                    val, src, label, prio = cand[:4]
                    _offer(best, names, code, field, val, src, label, prio, di, d, p)
                    if field == "fund_managers" and len(cand) > 4 and cand[4]:
                        best[code].setdefault("_since", cand[4])
    out = {}
    for code, fields in best.items():
        since = fields.pop("_since", None)
        out[code] = {"scheme_name": names.get(code, {}).get("name"),
                     "docs": sorted({f["doc_id"] for f in fields.values()})}
        for field, f in fields.items():
            out[code][field] = {k: v for k, v in f.items() if k != "_rank"}
        out[code].update(manager_tenure(out[code], since))
    return out


def manager_tenure(facts: dict, since: dict | None) -> dict:
    """Longest-serving named manager's tenure in years as of the document date (stage-2 screen input)."""
    if not since or "fund_managers" not in facts:
        return {}
    ref = dparser.parse(facts["fund_managers"]["doc_date"])
    years = []
    for name, s in since.items():
        if re.search(r"(?i)inception", s) and "inception_date" in facts:
            start = dparser.parse(re.sub(r"(\d)(st|nd|rd|th)", r"\1", facts["inception_date"]["value"]), fuzzy=True)
        else:
            try:
                start = dparser.parse(s, fuzzy=True)
            except (ValueError, OverflowError):
                continue
        years.append((name, round((ref - start).days / 365.25, 1), s))
    if not years:
        return {}
    name, yrs, s = max(years, key=lambda x: x[1])
    return {"manager_tenure_years": yrs,
            "manager_tenure_source": f"{name}, managing since {s} ({facts['fund_managers']['doc_id']} p.{facts['fund_managers']['page']})"}


def _offer(best, names, code, field, val, src, label, prio, di, d, p):
    disp = val if isinstance(val, list) else _display(val)
    if not verify_numbers(_display(val), [p["text"]])["all_verified"]:
        return
    rank = (prio, di, p["page"])
    slot = best.setdefault(code, {})
    if field in slot and slot[field]["_rank"] <= rank:
        return
    slot[field] = {"value": disp, "label": label, "doc_id": d["id"], "doc_type": d["doc_type"],
                   "doc_date": d["doc_date"], "page": p["page"], "source_line": (src or {}).get("t"), "_rank": rank}
