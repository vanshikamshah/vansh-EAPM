"""AED/INR exchange rate (INR per 1 AED) — live and historical.

Order of preference:
  1. Yahoo direct cross AEDINR=X
  2. Derived: USD/INR (INR=X) ÷ 3.6725 (AED is pegged to USD at 3.6725 AED per USD)
  3. Demo snapshot
Live rate is cached for `fx_refresh_seconds` (default 5 minutes).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from core import state
from core.config import app_cfg
from core.market_clock import now_ist


@dataclass
class FxRate:
    inr_per_aed: float
    as_of: datetime
    method: str          # "AEDINR=X" | "USDINR ÷ 3.6725" | "demo"
    kind: str            # "delayed" | "demo"

    def to_aed(self, inr: float) -> float:
        return inr / self.inr_per_aed

    def to_inr(self, aed: float) -> float:
        return aed * self.inr_per_aed


_cache: dict[str, tuple[float, FxRate]] = {}


def _from_demo() -> FxRate:
    from core.providers.demo import DemoProvider, meta

    s = DemoProvider().fx_history().dropna()
    d = s.index[-1]
    return FxRate(float(s.iloc[-1]), datetime.fromisoformat(meta().get("built_at", d.isoformat())),
                  "demo", "demo")


def live_rate(force: bool = False) -> FxRate:
    """Current INR per AED, refreshed every few minutes."""
    if state.demo_mode():
        return _from_demo()
    ttl = app_cfg()["currency"]["fx_refresh_seconds"]
    hit = _cache.get("live")
    if hit and not force and time.monotonic() - hit[0] < ttl:
        return hit[1]
    from core.providers import yf as yfp

    c = app_cfg()["currency"]
    rate = None
    try:
        close, _ = yfp.download([c["fx_tickers"]["direct"]], period="5d")
        s = close.iloc[:, 0].dropna() if not close.empty else pd.Series(dtype=float)
        if len(s) and 15 < s.iloc[-1] < 40:  # sanity band
            rate = FxRate(float(s.iloc[-1]), now_ist(), "AEDINR=X", "delayed")
    except Exception:
        pass
    if rate is None:
        try:
            close, _ = yfp.download([c["fx_tickers"]["usd_inr"]], period="5d")
            s = close.iloc[:, 0].dropna()
            rate = FxRate(float(s.iloc[-1]) / c["aed_usd_peg"], now_ist(),
                          f"USDINR ÷ {c['aed_usd_peg']}", "delayed")
        except Exception:
            rate = _from_demo()
    _cache["live"] = (time.monotonic(), rate)
    return rate


def history(start: date, end: date | None = None) -> pd.Series:
    """Daily INR per AED between dates (forward-filled over holidays)."""
    if state.demo_mode():
        from core.providers.demo import DemoProvider

        s = DemoProvider().fx_history()
        return s.loc[pd.Timestamp(start): pd.Timestamp(end or date.today())]
    from core.providers import yf as yfp

    c = app_cfg()["currency"]
    try:
        close, _ = yfp.download([c["fx_tickers"]["direct"]], start=start, end=end)
        if not close.empty and close.iloc[:, 0].notna().sum() > 10:
            s = close.iloc[:, 0]
        else:
            close, _ = yfp.download([c["fx_tickers"]["usd_inr"]], start=start, end=end)
            s = close.iloc[:, 0] / c["aed_usd_peg"]
    except Exception:  # Yahoo down → demo snapshot path
        from core.providers.demo import DemoProvider

        s = DemoProvider().fx_history().loc[pd.Timestamp(start): pd.Timestamp(end or date.today())]
    s = s[(s > 15) & (s < 40)]  # drop bad ticks
    return s.rename("AEDINR").ffill()
