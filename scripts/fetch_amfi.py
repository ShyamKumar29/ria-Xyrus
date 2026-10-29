"""Fetch dated AMFI / CPI snapshots into data/raw (network step; `make reproduce` never calls this).

Usage:
  python scripts/fetch_amfi.py snapshots      # scheme master, NAVAll, TER, AUM, CPI
  python scripts/fetch_amfi.py nav-history    # NAV histories for static-filter survivors (needs snapshots)
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.settings import RAW_DIR  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (Zeckathon PS04 research; contact via repo)"}
TODAY = date.today().isoformat()


def get(url: str, timeout: int = 180) -> bytes:
    for attempt in range(4):
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            print(f"  retry {attempt + 1} {url}: {e}")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed: {url}")


def snapshots() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    targets = {
        f"amfi_scheme_master_{TODAY}.csv": "https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0",
        f"amfi_navall_{TODAY}.txt": "https://www.amfiindia.com/spages/NAVAll.txt",
        "worldbank_india_cpi_inflation.json":
            "https://api.worldbank.org/v2/country/IND/indicator/FP.CPI.TOTL.ZG?format=json&per_page=100",
    }
    # Latest TER month and latest AUM quarter are discovered via AMFI's public JSON APIs.
    months = json.loads(get("https://www.amfiindia.com/api/populate-ter-month?year=2026-2027"))
    m = months[1]["MonthNumber"] if len(months) > 1 else months[0]["MonthNumber"]  # last complete month
    mm, yy = m.split("-")
    targets[f"amfi_ter_{yy}-{mm}.xlsx"] = (
        f"https://www.amfiindia.com/api/populate-te-rdata-revised?MF_ID=All&Month={m}&strCat=-1&strType=-1&excel=true")
    targets["amfi_aum_schemewise_latest.json"] = (
        "https://www.amfiindia.com/api/average-aum-schemewise?fyId=1&periodId=1&strType=Categorywise&MF_ID=0")
    for fname, url in targets.items():
        print(f"GET {url}")
        (RAW_DIR / fname).write_bytes(get(url))
    print("Snapshots written. Update config/fund_selection.yaml `snapshot:` paths if file names changed.")


def nav_history() -> None:
    from app.services.portfolio.universe import apply_static_filters, build_universe

    out_dir = RAW_DIR / "nav_history"
    out_dir.mkdir(parents=True, exist_ok=True)
    uni = apply_static_filters(build_universe())
    codes = sorted(set(uni.loc[uni["pass_static"], "scheme_code"].tolist()))
    print(f"{len(codes)} static-filter survivors need NAV history")
    for i, code in enumerate(codes, 1):
        fp = out_dir / f"{code}.json.gz"
        if fp.exists():
            continue
        data = get(f"https://api.mfapi.in/mf/{code}", timeout=60)
        with gzip.open(fp, "wb") as f:
            f.write(data)
        print(f"  [{i}/{len(codes)}] {code}")
        time.sleep(0.2)
    (out_dir / "_fetched_on.txt").write_text(TODAY + "\n")


if __name__ == "__main__":
    {"snapshots": snapshots, "nav-history": nav_history}[sys.argv[1]]()
