"""Yahoo Finance (yfinance) provider — delayed quotes, adjusted history, fundamentals.

NSE symbols get the ".NS" suffix. Indices (^NSEI) and FX (AEDINR=X) pass through unchanged.
Downloads are batched with pauses and retries because Yahoo rate-limits bulk requests.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import Callable

import pandas as pd

from core.config import app_cfg, cache_dir
from core.market_clock import IST, is_market_open, now_ist
from core.providers.base import PriceHistory, PriceProvider, ProviderError, Quote

log = logging.getLogger(__name__)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

try:
    import yfinance as yf

    try:  # private tz cache inside the project avoids "database is locked" clashes
        yf.set_tz_cache_location(str(cache_dir() / "yf_tz"))
    except Exception:
        pass
except Exception:  # pragma: no cover
    yf = None


def to_yahoo(sym: str) -> str:
    if sym.startswith("^") or "=" in sym or sym.endswith((".NS", ".BO")):
        return sym
    return f"{sym}.NS"


def from_yahoo(t: str) -> str:
    return t[:-3] if t.endswith(".NS") else t


def _split(df: pd.DataFrame, tickers: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """yfinance returns (field, ticker) MultiIndex columns; turn into close/volume panels."""
    if df is None or df.empty:
        return pd.DataFrame(), pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        close = df["Close"] if "Close" in df.columns.get_level_values(0) else pd.DataFrame()
        vol = df["Volume"] if "Volume" in df.columns.get_level_values(0) else pd.DataFrame()
    else:
        close = df[["Close"]].set_axis(tickers[:1], axis=1)
        vol = df[["Volume"]].set_axis(tickers[:1], axis=1) if "Volume" in df else pd.DataFrame()
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    if not vol.empty:
        vol.index = close.index
    return close.dropna(how="all", axis=1), vol


def download(tickers: list[str], start: date | None = None, end: date | None = None,
             period: str | None = None, progress: Callable[[float, str], None] | None = None,
             ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Batched, throttled, retried download. Returns (close, volume) with Yahoo tickers as columns."""
    if yf is None:
        raise ProviderError("yfinance not installed")
    cfg = app_cfg()["data"]
    n, pause, retries = cfg["yf_batch_size"], cfg["yf_pause_seconds"], cfg["yf_retries"]
    kw = {"period": period} if period else {"start": start, "end": (end or date.today()) + timedelta(days=1)}
    closes, vols = [], []
    batches = [tickers[i:i + n] for i in range(0, len(tickers), n)]
    for b, batch in enumerate(batches):
        todo = list(batch)
        for attempt in range(retries):
            try:
                raw = yf.download(todo, auto_adjust=True, progress=False, threads=True,
                                  group_by="column", **kw)
                c, v = _split(raw, todo)
            except Exception as e:  # network/parse problems → retry
                log.info("yfinance batch failed (%s), retrying", e)
                c, v = pd.DataFrame(), pd.DataFrame()
            if not c.empty:
                closes.append(c)
                if not v.empty:
                    vols.append(v[[x for x in c.columns if x in v.columns]])
                break   # partial success: the missing tickers simply have no data on Yahoo
            if attempt < retries - 1:   # whole batch failed → likely network / rate limit: back off
                time.sleep(pause * (attempt + 1) * 2)
        if progress:
            progress((b + 1) / len(batches), f"Batch {b + 1} of {len(batches)}")
        if b < len(batches) - 1:
            time.sleep(pause)
    close = pd.concat(closes, axis=1) if closes else pd.DataFrame()
    vol = pd.concat(vols, axis=1) if vols else pd.DataFrame()
    close = close.loc[:, ~close.columns.duplicated()]
    vol = vol.loc[:, ~vol.columns.duplicated()] if not vol.empty else vol
    return close.sort_index(), vol.sort_index()


class YFinanceProvider(PriceProvider):
    kind = "delayed"
    name = "Yahoo Finance (yfinance)"

    def available(self) -> bool:
        return yf is not None

    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        tick = [to_yahoo(s) for s in symbols]
        close, vol = download(tick, period="5d")
        if close.empty:
            raise ProviderError("Yahoo returned no prices")
        open_now = is_market_open()
        out = {}
        for t in close.columns:
            s = close[t].dropna()
            if s.empty:
                continue
            d = s.index[-1]
            as_of = now_ist() if (open_now and d.date() == now_ist().date()) else \
                datetime(d.year, d.month, d.day, 15, 30, tzinfo=IST)
            v = vol[t].dropna().iloc[-1] if t in vol else None
            out[from_yahoo(t)] = Quote(from_yahoo(t), float(s.iloc[-1]),
                                       float(s.iloc[-2]) if len(s) > 1 else None,
                                       float(v) if v is not None else None, as_of, self.kind)
        return out

    def history(self, symbols: list[str], start: date, end: date,
                progress: Callable[[float, str], None] | None = None) -> PriceHistory:
        close, vol = download([to_yahoo(s) for s in symbols], start=start, end=end, progress=progress)
        if close.empty:
            raise ProviderError("Yahoo returned no history")
        close.columns = [from_yahoo(c) for c in close.columns]
        if not vol.empty:
            vol.columns = [from_yahoo(c) for c in vol.columns]
        return PriceHistory(close, vol, adjusted=True, source=self.kind)
