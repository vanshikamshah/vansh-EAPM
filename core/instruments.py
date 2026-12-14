"""NSE symbol → Angel One instrument token, from Angel's public ScripMaster file.

The master file (~40 MB JSON) is downloaded at most once per day and cached as a small
Parquet holding only NSE cash-equity rows (series EQ / BE).
"""
from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import requests

from core.config import app_cfg, cache_dir

log = logging.getLogger(__name__)


def _cache_file(d: date):
    return cache_dir() / f"instruments_{d:%Y%m%d}.parquet"


def _download_master() -> pd.DataFrame:
    url = app_cfg()["broker"]["instrument_master_url"]
    r = requests.get(url, timeout=90)
    r.raise_for_status()
    df = pd.DataFrame(r.json())
    df = df[df["exch_seg"] == "NSE"]
    sym = df["symbol"].astype(str)
    df = df[sym.str.endswith("-EQ") | sym.str.endswith("-BE")].copy()
    df["nse_symbol"] = df["symbol"].str.rsplit("-", n=1).str[0]
    df["series"] = df["symbol"].str.rsplit("-", n=1).str[1]
    return df[["nse_symbol", "series", "symbol", "token", "name", "tick_size"]].reset_index(drop=True)


def load_instruments(today: date | None = None) -> pd.DataFrame:
    """Today's cached instrument table; downloads if missing. Falls back to the newest cache."""
    today = today or date.today()
    f = _cache_file(today)
    if f.exists():
        return pd.read_parquet(f)
    try:
        df = _download_master()
        df.to_parquet(f, index=False)
        for old in cache_dir().glob("instruments_*.parquet"):  # keep only today's copy
            if old != f:
                old.unlink(missing_ok=True)
        return df
    except Exception as e:  # network down → use any older cache
        log.warning("Instrument master download failed: %s", e)
        olds = sorted(cache_dir().glob("instruments_*.parquet"))
        if olds:
            return pd.read_parquet(olds[-1])
        raise


def token_map(symbols: list[str]) -> dict[str, str]:
    """{NSE symbol: Angel token}. Prefers the EQ series over BE when both exist."""
    df = load_instruments()
    df = df[df["nse_symbol"].isin(symbols)].sort_values("series", key=lambda s: s.ne("EQ"))
    df = df.drop_duplicates("nse_symbol")
    return dict(zip(df["nse_symbol"], df["token"].astype(str)))
