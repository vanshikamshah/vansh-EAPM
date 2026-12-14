"""Demo snapshot provider — reads the pre-built offline snapshot in data/demo/.

Built by scripts/build_demo_snapshot.py. Lets the app run instantly with no internet
(e.g. during the class presentation).
"""
from __future__ import annotations

import json
from datetime import date, datetime
from functools import lru_cache

import pandas as pd

from core.config import demo_dir
from core.market_clock import IST
from core.providers.base import PriceHistory, PriceProvider, ProviderError, Quote


@lru_cache(maxsize=1)
def _panel(name: str) -> pd.DataFrame:
    f = demo_dir() / f"{name}.parquet"
    if not f.exists():
        raise ProviderError("Demo snapshot not built yet (run scripts/build_demo_snapshot.py)")
    return pd.read_parquet(f)


def meta() -> dict:
    f = demo_dir() / "meta.json"
    return json.loads(f.read_text()) if f.exists() else {}


def snapshot_exists() -> bool:
    return (demo_dir() / "prices_close.parquet").exists()


class DemoProvider(PriceProvider):
    kind = "demo"
    name = "Demo snapshot"

    def available(self) -> bool:
        return snapshot_exists()

    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        close, vol = _panel("prices_close"), _panel("prices_volume")
        out = {}
        for s in symbols:
            if s in close:
                c = close[s].dropna()
                if len(c):
                    d = c.index[-1]
                    out[s] = Quote(s, float(c.iloc[-1]), float(c.iloc[-2]) if len(c) > 1 else None,
                                   float(vol[s].dropna().iloc[-1]) if s in vol else None,
                                   datetime(d.year, d.month, d.day, 15, 30, tzinfo=IST), self.kind)
        if not out:
            raise ProviderError("Symbols not in demo snapshot")
        return out

    def history(self, symbols: list[str], start: date, end: date) -> PriceHistory:
        close, vol = _panel("prices_close"), _panel("prices_volume")
        cols = [s for s in symbols if s in close.columns]
        if not cols:
            raise ProviderError("Symbols not in demo snapshot")
        sl = slice(pd.Timestamp(start), pd.Timestamp(end))
        return PriceHistory(close.loc[sl, cols], vol.loc[sl, [c for c in cols if c in vol]],
                            adjusted=True, source=self.kind)

    def fx_history(self) -> pd.Series:
        return _panel("fx_aedinr")["AEDINR"]
