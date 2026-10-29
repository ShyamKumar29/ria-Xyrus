"""NAV history loading from the dated mfapi.in (AMFI mirror) snapshots in data/raw/nav_history."""
from __future__ import annotations

import gzip
import json
from functools import lru_cache

import pandas as pd

from app.core.settings import ROOT, fund_config


def nav_dir():
    return ROOT / fund_config()["snapshot"]["nav_history_dir"]


@lru_cache(maxsize=2048)
def load_nav(code: int) -> pd.Series:
    fp = nav_dir() / f"{code}.json.gz"
    if not fp.exists():
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    with gzip.open(fp, "rb") as f:
        payload = json.loads(f.read())
    data = payload.get("data") or []
    if not data:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    df = pd.DataFrame(data)
    s = pd.Series(pd.to_numeric(df["nav"], errors="coerce").values,
                  index=pd.to_datetime(df["date"], format="%d-%m-%Y"), name=code)
    s = s[~s.index.duplicated()].sort_index().dropna()
    s = s[s > 0]
    as_of = pd.Timestamp(fund_config()["snapshot"]["as_of"])
    return s[s.index <= as_of]


def load_meta(code: int) -> dict:
    fp = nav_dir() / f"{code}.json.gz"
    if not fp.exists():
        return {}
    with gzip.open(fp, "rb") as f:
        return json.loads(f.read()).get("meta", {})


def month_end(s: pd.Series) -> pd.Series:
    return s.resample("ME").last().dropna()
