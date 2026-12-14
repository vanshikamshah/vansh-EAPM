"""Data hub: picks the best available source and caches history.

Quotes          : Angel One (live)  →  yfinance (delayed)  →  demo snapshot
Adjusted history: yfinance          →  demo snapshot
                  (Angel candles are NOT dividend/split-adjusted, so all return/risk
                   analytics use yfinance's total-return prices, as the spec requires.)
Raw history     : Angel One         →  yfinance  →  demo

Every successful call records which source answered, for the status badge.
History is cached in data/cache/*.parquet and refreshed incrementally.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Callable

import pandas as pd

from core import state
from core.config import app_cfg, cache_dir
from core.market_clock import last_trading_day
from core.providers.angel import AngelProvider
from core.providers.base import PriceHistory, PriceProvider, ProviderError, Quote, TokenExpired
from core.providers.demo import DemoProvider
from core.providers.yf import YFinanceProvider

log = logging.getLogger(__name__)

ANGEL, YF, DEMO = AngelProvider(), YFinanceProvider(), DemoProvider()


def _chain(purpose: str) -> list[PriceProvider]:
    if state.demo_mode():
        return [DEMO]
    return {"quotes": [ANGEL, YF, DEMO], "raw": [ANGEL, YF, DEMO], "adjusted": [YF, DEMO]}[purpose]


def _note_expired() -> None:
    state.set("broker_alert", "Your Angel One session has expired. Click “Connect to broker” "
                              "in the sidebar to log in again. Showing delayed prices meanwhile.")


# ── quotes ───────────────────────────────────────────────────────────────────

def get_quotes(symbols: list[str]) -> dict[str, Quote]:
    """Latest price per symbol from the best source; gaps are filled from the next source."""
    symbols = list(dict.fromkeys(symbols))
    out: dict[str, Quote] = {}
    primary = None
    errors = []
    for p in _chain("quotes"):
        todo = [s for s in symbols if s not in out]
        if not todo:
            break
        if not p.available():
            continue
        try:
            got = p.quotes(todo)
        except TokenExpired:
            _note_expired()
            continue
        except Exception as e:  # never crash the page on a data problem
            errors.append(f"{p.name}: {e}")
            continue
        out.update(got)
        primary = primary or p
    if primary is None:
        raise ProviderError("No data source answered. " + " | ".join(errors))
    newest = max(q.as_of for q in out.values())
    state.record_source(primary.kind, primary.name, newest)
    return out


# ── history (cached) ─────────────────────────────────────────────────────────

def _cache_paths() -> tuple:
    d = cache_dir()
    return d / "prices_close.parquet", d / "prices_volume.parquet"


def _load_cache() -> tuple[pd.DataFrame, pd.DataFrame]:
    fc, fv = _cache_paths()
    c = pd.read_parquet(fc) if fc.exists() else pd.DataFrame()
    v = pd.read_parquet(fv) if fv.exists() else pd.DataFrame()
    return c, v


def _save_cache(c: pd.DataFrame, v: pd.DataFrame) -> None:
    fc, fv = _cache_paths()
    c.sort_index().to_parquet(fc)
    v.sort_index().to_parquet(fv)


def _nodata_file():
    return cache_dir() / "yahoo_nodata.json"


def _load_nodata() -> set[str]:
    """Symbols Yahoo returned nothing for in the last 7 days (skipped to save time)."""
    import json

    try:
        d = json.loads(_nodata_file().read_text())
        cutoff = (date.today() - timedelta(days=7)).isoformat()
        return {s for s, day in d.items() if day >= cutoff}
    except Exception:
        return set()


def _save_nodata(symbols: list[str]) -> None:
    import json

    try:
        d = json.loads(_nodata_file().read_text())
    except Exception:
        d = {}
    d.update({s: date.today().isoformat() for s in symbols})
    _nodata_file().write_text(json.dumps(d))


def _merge_adjusted(old: pd.Series, new: pd.Series) -> pd.Series:
    """Append new adjusted prices. If a dividend/split re-based Yahoo's adjusted series,
    rescale the old part so the joined series stays consistent."""
    old, new = old.dropna(), new.dropna()
    if old.empty:
        return new
    if new.empty:
        return old
    overlap = old.index.intersection(new.index)
    if len(overlap):
        ratio = new.loc[overlap[0]] / old.loc[overlap[0]]
        if abs(ratio - 1) > 1e-3:
            old = old * ratio
    return pd.concat([old[old.index < new.index[0]], new])


def get_history(symbols: list[str], years: float | None = None,
                progress: Callable[[float, str], None] | None = None,
                force_full: bool = False) -> PriceHistory:
    """Adjusted daily close & volume for symbols (NSE symbols or Yahoo tickers like ^NSEI)."""
    symbols = list(dict.fromkeys(symbols))
    years = years or app_cfg()["data"]["history_years"]
    start = date.today() - timedelta(days=int(365.25 * years) + 5)

    if state.demo_mode():
        h = DEMO.history(symbols, start, date.today())
        state.record_source("demo", DEMO.name, None)
        return h

    close, vol = _load_cache()
    target = pd.Timestamp(last_trading_day())
    have = [s for s in symbols if s in close.columns and not force_full]
    nodata = _load_nodata() if not force_full else set()
    missing = [s for s in symbols if s not in have and s not in nodata]
    stale = [s for s in have if close[s].last_valid_index() is None
             or close[s].last_valid_index() < target]
    covers = close.index.min() <= pd.Timestamp(start) + pd.Timedelta(days=10) if len(close) else False
    if not covers:
        missing, stale = [s for s in symbols if s not in nodata], []

    try:
        if missing:
            try:
                h = YF.history(missing, start, date.today(), progress=progress)
            except ProviderError:
                if len(missing) > 20 or not have:
                    raise
                _save_nodata(missing)            # a handful of dead tickers — remember and move on
                h = PriceHistory(pd.DataFrame(), pd.DataFrame())
            _save_nodata([s for s in missing if s not in h.close.columns])
            close = close.drop(columns=[c for c in h.close if c in close], errors="ignore")
            vol = vol.drop(columns=[c for c in h.volume if c in vol], errors="ignore")
            close, vol = close.join(h.close, how="outer"), vol.join(h.volume, how="outer")
        if stale:
            since = min(close[s].last_valid_index() for s in stale) - pd.Timedelta(days=7)
            h = YF.history(stale, since.date(), date.today(), progress=progress)
            idx = close.index.union(h.close.index)
            close, vol = close.reindex(idx), vol.reindex(idx)
            for s in h.close.columns:
                close[s] = _merge_adjusted(close[s], h.close[s]).reindex(idx)
                if s in h.volume:
                    vol[s] = vol[s].combine_first(h.volume[s]) if s in vol else h.volume[s]
        if missing or stale:
            _save_cache(close, vol)
        kind, name = "delayed", YF.name
    except ProviderError as e:
        log.warning("History refresh failed, using cache/demo: %s", e)
        if not set(symbols) & set(close.columns):
            h = DEMO.history(symbols, start, date.today())
            state.record_source("demo", DEMO.name, None)
            return h
        kind, name = "delayed", YF.name + " (cached)"

    cols = [s for s in symbols if s in close.columns]
    c = close.loc[close.index >= pd.Timestamp(start), cols].dropna(how="all")
    v = vol.reindex(index=c.index, columns=[x for x in cols if x in vol.columns])
    if not state.get("data_status") or state.get("data_status")["kind"] != "live":
        state.record_source(kind, name, None)
    return PriceHistory(c, v, adjusted=True, source=kind)


def get_raw_history(symbols: list[str], start: date, end: date | None = None) -> PriceHistory:
    """Unadjusted candles (broker first) — for charts of actual traded prices."""
    end = end or date.today()
    for p in _chain("raw"):
        if not p.available():
            continue
        try:
            return p.history(symbols, start, end)
        except TokenExpired:
            _note_expired()
        except Exception as e:
            log.info("%s raw history failed: %s", p.name, e)
    raise ProviderError("No source could provide history")


def cache_info() -> dict:
    c, _ = _load_cache()
    if c.empty:
        return {"symbols": 0, "first": None, "last": None}
    return {"symbols": c.shape[1], "first": c.index.min().date(), "last": c.index.max().date()}
