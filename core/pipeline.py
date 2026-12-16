"""Glue: load the universe + prices + benchmarks, then run the screening funnel."""
from __future__ import annotations

from typing import Callable

from core.config import app_cfg
from core.data import get_history
from core.fundamentals import get_fundamentals
from core.screening import FunnelResult, ScreenSettings, run_funnel
from core.themes import themes
from core.universe import build_universe

SCOPES = {"all": "Entire NSE", "total_market": "Nifty Total Market (~750)"}


def benchmark_symbols() -> list[str]:
    b = set(app_cfg()["benchmarks"]) | {t["benchmark"] for t in themes().values()}
    return sorted(b)


def run(settings: ScreenSettings, scope: str = "all",
        progress: Callable[[float, str], None] | None = None) -> FunnelResult:
    prog = progress or (lambda f, m: None)
    uni = build_universe()
    if scope == "total_market":
        uni = uni[uni["in_total_market"]]
    prog(0.0, "Loading prices (first run downloads missing stocks)…")
    h = get_history(uni["symbol"].tolist() + benchmark_symbols(),
                    progress=lambda f, m: prog(0.0, f"Loading prices · {m}"))
    bench = h.close[[c for c in benchmark_symbols() if c in h.close.columns]]
    from core import news

    return run_funnel(uni, h.close, h.volume, bench, settings, get_fundamentals, progress,
                      news_fn=news.funnel_scores)
