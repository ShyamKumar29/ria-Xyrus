"""AMFI universe: parse the dated snapshots and keep open-ended Direct-plan Growth-option schemes.

Joins (all deterministic, all from files in data/raw):
  NAVAll.txt      -> scheme code, name, plan, option, category, latest NAV
  scheme master   -> base scheme name per plan code, launch date
  TER xlsx        -> Direct-plan TER (latest daily value in the month)
  AUM json        -> quarterly average AUM per plan code (Rs lakh) summed to scheme level
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

from app.core.settings import ROOT, fund_config

_IDCW = re.compile(r"(?i)idcw|dividend|bonus|payout|reinvest|income distribution")


def _norm(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_navall(path: Path) -> pd.DataFrame:
    rows, category, amc = [], None, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                continue
            parts = line.split(";")
            if len(parts) == 1:
                if "Schemes(" in line or "Schemes (" in line:
                    category = line
                else:
                    amc = line
                continue
            if parts[0] == "Scheme Code" or len(parts) < 8:
                continue
            rows.append(
                {
                    "scheme_code": int(parts[0]),
                    "isin": parts[1] if parts[1] != "-" else "",
                    "nav_name": parts[3].strip(),
                    "plan": parts[4].strip(),
                    "option": parts[5].strip(),
                    "nav": pd.to_numeric(parts[6], errors="coerce"),
                    "nav_date": parts[7].strip(),
                    "category_header": category or "",
                    "amc": amc or "",
                }
            )
    df = pd.DataFrame(rows)
    df["open_ended"] = df["category_header"].str.startswith("Open Ended")
    df["category"] = df["category_header"].str.extract(r"\((.*)\)\s*$", expand=False).fillna("")
    return df


def _is_direct(row) -> bool:
    if row["plan"]:
        return row["plan"].lower().startswith("direct")
    return bool(re.search(r"(?i)\bdirect\b", row["nav_name"]))


def _is_growth(row) -> bool:
    opt = row["option"]
    if opt:
        return "growth" in opt.lower() and not _IDCW.search(opt)
    name = row["nav_name"]
    return bool(re.search(r"(?i)growth", name)) and not _IDCW.search(name)


def load_scheme_master(path: Path) -> pd.DataFrame:
    sm = pd.read_csv(path, dtype=str)
    sm.columns = [c.strip() for c in sm.columns]
    sm = sm.rename(columns={"Code": "scheme_code", "Scheme Name": "scheme_name", "Launch Date": "launch_date",
                            "AMC": "amc_name", "Scheme Category": "sm_category"})
    sm["scheme_code"] = pd.to_numeric(sm["scheme_code"], errors="coerce")
    sm = sm.dropna(subset=["scheme_code"])
    sm["scheme_code"] = sm["scheme_code"].astype(int)
    return sm[["scheme_code", "scheme_name", "launch_date", "amc_name", "sm_category"]]


def load_ter(path: Path) -> pd.DataFrame:
    ter = pd.read_excel(path)
    ter.columns = [str(c).strip() for c in ter.columns]
    name_col = next(c for c in ter.columns if c.lower().replace(" ", "_") in ("scheme_name", "schemename") or "Scheme Name" in c)
    date_col = next(c for c in ter.columns if "date" in c.lower())
    d_ter_col = next(c for c in ter.columns if c.replace(" ", "").lower() in ("d_ter", "directplan-totalter(%)", "directter")
                     or ("direct" in c.lower() and "total" in c.lower()) or c == "D_TER")
    ter = ter.rename(columns={name_col: "ter_scheme_name", date_col: "ter_date", d_ter_col: "ter_direct_pct"})
    ter["ter_date"] = pd.to_datetime(ter["ter_date"], errors="coerce", dayfirst=True)
    ter["ter_direct_pct"] = pd.to_numeric(ter["ter_direct_pct"], errors="coerce")
    ter = ter.sort_values("ter_date").groupby("ter_scheme_name", as_index=False).last()
    ter["norm"] = ter["ter_scheme_name"].map(_norm)
    return ter[["ter_scheme_name", "ter_date", "ter_direct_pct", "norm"]]


def load_aum(path: Path) -> pd.DataFrame:
    """AMFI quarterly average AUM is reported in Rs lakh per plan code."""
    payload = json.loads(Path(path).read_text())
    rows = []
    for grp in payload["data"]:
        for s in grp["schemes"]:
            a = s["AverageAumForTheMonth"]
            rows.append({"scheme_code": int(s["AMFI_Code"]),
                         "aum_lakh": float(a.get("ExcludingFundOfFundsDomesticButIncludingFundOfFundsOverseas") or 0)
                         + float(a.get("FundOfFundsDomestic") or 0)})
    return pd.DataFrame(rows)


def build_universe() -> pd.DataFrame:
    cfg = fund_config()
    snap = cfg["snapshot"]
    nav = parse_navall(ROOT / snap["navall"])
    sm = load_scheme_master(ROOT / snap["scheme_master"])
    aum = load_aum(ROOT / snap["aum"])
    ter = load_ter(ROOT / snap["ter"])

    # Scheme-level AUM: sum all plans sharing the base scheme name in the scheme master.
    sm_aum = sm.merge(aum, on="scheme_code", how="left")
    scheme_aum = sm_aum.groupby("scheme_name", as_index=False)["aum_lakh"].sum(min_count=1)
    scheme_aum["aum_cr"] = scheme_aum["aum_lakh"] / 100.0

    df = nav[nav["open_ended"]].copy()
    df = df[df.apply(_is_direct, axis=1) & df.apply(_is_growth, axis=1)]
    df = df.merge(sm, on="scheme_code", how="left")
    df["scheme_name"] = df["scheme_name"].fillna(df["nav_name"])
    df = df.merge(scheme_aum[["scheme_name", "aum_cr"]], on="scheme_name", how="left")

    # TER join: exact normalised name, then fuzzy (>= 94) fallback.
    ter_map = dict(zip(ter["norm"], zip(ter["ter_direct_pct"], ter["ter_date"], ter["ter_scheme_name"])))
    keys = list(ter_map)
    ter_vals, ter_dates, ter_names, ter_match = [], [], [], []
    for name in df["scheme_name"]:
        n = _norm(name)
        hit, how = ter_map.get(n), "exact"
        if hit is None:
            m = process.extractOne(n, keys, scorer=fuzz.token_sort_ratio, score_cutoff=94)
            hit, how = (ter_map[m[0]], f"fuzzy:{m[1]:.0f}") if m else (None, "none")
        ter_vals.append(hit[0] if hit else None)
        ter_dates.append(hit[1] if hit else None)
        ter_names.append(hit[2] if hit else None)
        ter_match.append(how)
    df["ter_direct_pct"], df["ter_date"], df["ter_source_name"], df["ter_match"] = ter_vals, ter_dates, ter_names, ter_match

    # Sleeve assignment
    df["sleeve"] = None
    for sleeve, sc in cfg["sleeves"].items():
        mask = df["category"].apply(lambda c, sc=sc: any(k.lower() in c.lower() for k in sc["categories"]))
        if sc.get("name_include"):
            mask &= df["scheme_name"].str.contains(sc["name_include"], regex=True)
        if sc.get("name_exclude"):
            mask &= ~df["scheme_name"].str.contains(sc["name_exclude"], regex=True)
        df.loc[mask & df["sleeve"].isna(), "sleeve"] = sleeve
    df["launch_date"] = pd.to_datetime(df["launch_date"], errors="coerce", format="%d-%b-%Y")
    return df.reset_index(drop=True)


def apply_static_filters(df: pd.DataFrame) -> pd.DataFrame:
    """Stage-0 filters that need no NAV history: AUM floor and TER ceiling (stated in config)."""
    cfg = fund_config()
    f = cfg["filters"]
    out = []
    for sleeve, sc in cfg["sleeves"].items():
        sub = df[df["sleeve"] == sleeve].copy()
        ac = sc["asset_class"]
        ter_key = "equity_index" if sc.get("is_index") else sc.get("ter_class", ac)
        sub["min_aum_cr"] = f["min_aum_cr"][ac]
        sub["max_ter_pct"] = f["max_ter_pct"][ter_key]
        sub["pass_aum"] = sub["aum_cr"] >= sub["min_aum_cr"]
        sub["pass_ter"] = sub["ter_direct_pct"] <= sub["max_ter_pct"]
        out.append(sub)
    res = pd.concat(out, ignore_index=True)
    res["pass_static"] = res["pass_aum"].fillna(False) & res["pass_ter"].fillna(False)
    return res
