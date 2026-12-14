"""The investable universe: every NSE main-board equity (series EQ / BE).

- Equity list: NSE's EQUITY_L.csv. If NSE blocks the download, the bundled copy in
  data/nse_equity_list.csv is used. (To refresh it by hand: open
  https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv in a browser and save it
  over data/nse_equity_list.csv.)
- Industry labels and a first cap bucket come from NSE index constituent files
  (Nifty 100 → Large, Midcap 150 → Mid, everything else → Small). Phase 2 refines the
  bucket by full market-cap rank (SEBI/AMFI: 1–100 Large, 101–250 Mid, 251+ Small).
- An official AMFI list can override buckets: data/amfi_market_cap.csv (Symbol,Category).
- NRI restricted list: data/nri_restricted.csv (editable; see notes inside the file).
"""
from __future__ import annotations

import io
import logging
from datetime import date

import pandas as pd
import requests

from core import state
from core.config import ROOT, app_cfg, cache_dir, demo_dir

log = logging.getLogger(__name__)
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/120 Safari/537.36"}


def _fetch_csv(url: str) -> pd.DataFrame:
    r = requests.get(url, headers=_UA, timeout=30)
    r.raise_for_status()
    return pd.read_csv(io.StringIO(r.text))


def _daily(name: str, url: str, bundled) -> pd.DataFrame:
    """Download once per day into cache; else newest cache; else bundled copy."""
    today = cache_dir() / f"{name}_{date.today():%Y%m%d}.csv"
    if today.exists():
        return pd.read_csv(today)
    try:
        df = _fetch_csv(url)
        df.to_csv(today, index=False)
        df.to_csv(bundled, index=False)     # keep bundled copy fresh for offline use
        for old in cache_dir().glob(f"{name}_*.csv"):
            if old != today:
                old.unlink(missing_ok=True)
        return df
    except Exception as e:
        log.warning("Download of %s failed (%s); using bundled copy", name, e)
        return pd.read_csv(bundled)


def equity_list() -> pd.DataFrame:
    url = app_cfg()["data"]["equity_list_url"]
    df = _daily("equity_list", url, ROOT / app_cfg()["data"]["equity_list_fallback"])
    df.columns = [c.strip().upper() for c in df.columns]
    df = df[df["SERIES"].astype(str).str.strip().isin(["EQ", "BE"])]
    out = pd.DataFrame({
        "symbol": df["SYMBOL"].str.strip(),
        "name": df["NAME OF COMPANY"].str.strip(),
        "series": df["SERIES"].str.strip(),
        "isin": df["ISIN NUMBER"].str.strip(),
        "listed": pd.to_datetime(df["DATE OF LISTING"], format="%d-%b-%Y", errors="coerce"),
    })
    return out.drop_duplicates("symbol").reset_index(drop=True)


def index_lists() -> dict[str, pd.DataFrame]:
    out = {}
    folder = ROOT / "data" / "index_lists"
    folder.mkdir(parents=True, exist_ok=True)
    for key, url in app_cfg()["data"]["index_lists"].items():
        try:
            out[key] = _daily(f"idx_{key}", url, folder / f"{key}.csv")
        except Exception as e:
            log.warning("Index list %s unavailable: %s", key, e)
            out[key] = pd.DataFrame(columns=["Symbol", "Industry"])
    return out


def nri_restricted() -> set[str]:
    f = ROOT / "data" / "nri_restricted.csv"
    try:
        df = pd.read_csv(f, comment="#")
        return set(df["symbol"].astype(str).str.strip().str.upper())
    except Exception:
        return set()


def build_universe() -> pd.DataFrame:
    """Full NSE universe with industry, cap bucket and NRI-restriction flag."""
    if state.demo_mode():
        return pd.read_parquet(demo_dir() / "universe.parquet")
    eq = equity_list()
    idx = index_lists()
    industry = {}
    for key in ["total_market", "smallcap250", "midcap150", "nifty100"]:  # later wins
        df = idx.get(key)
        if df is not None and not df.empty:
            industry.update(dict(zip(df["Symbol"].str.strip(), df["Industry"].str.strip())))
    large = set(idx["nifty100"]["Symbol"].str.strip()) if not idx["nifty100"].empty else set()
    mid = set(idx["midcap150"]["Symbol"].str.strip()) if not idx["midcap150"].empty else set()
    eq["industry"] = eq["symbol"].map(industry).fillna("Unclassified")
    eq["cap_bucket"] = eq["symbol"].map(lambda s: "Large" if s in large else "Mid" if s in mid else "Small")
    eq["cap_source"] = "NSE index membership"
    amfi = ROOT / app_cfg()["data"]["amfi_cap_file"]
    if amfi.exists():
        a = pd.read_csv(amfi)
        m = dict(zip(a["Symbol"].str.strip(), a["Category"].str.strip().str.title()))
        hit = eq["symbol"].isin(m)
        eq.loc[hit, "cap_bucket"] = eq.loc[hit, "symbol"].map(m)
        eq.loc[hit, "cap_source"] = "AMFI list"
    eq["in_total_market"] = eq["symbol"].isin(industry)
    eq["nri_restricted"] = eq["symbol"].isin(nri_restricted())
    return eq
