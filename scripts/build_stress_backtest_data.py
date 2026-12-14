"""Download the long-history data for Stress Tests and Backtest, and copy it into the demo snapshot.

Run (≈ 3–6 minutes):   python scripts/build_stress_backtest_data.py
- Backtest: Nifty 500 (today's list) + benchmarks, daily since 2012 → data/cache/bt_*.parquet
- Stress:   five crisis windows for the Nifty Total Market (~750) + sector proxies → data/cache/stress/
- FX:       AED/INR since 2007 (USDINR ÷ 3.6725 before Yahoo's AEDINR series starts)
Everything is also copied to data/demo/ so the pages work offline.
"""
from __future__ import annotations

import shutil
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import backtest as B  # noqa: E402
from core import state  # noqa: E402
from core import stress as S  # noqa: E402
from core.config import cache_dir, demo_dir  # noqa: E402
from core.pipeline import benchmark_symbols  # noqa: E402
from core.universe import build_universe  # noqa: E402


def prog(f: float, msg: str) -> None:
    print(f"\r   {f * 100:5.1f}%  {msg[:60]:60}", end="", flush=True)


def main() -> None:
    state.set("demo_mode", False)
    t0 = time.time()
    bench = benchmark_symbols()
    print("1/3 Backtest history (Nifty 500 since 2012)…")
    c, _ = B.bt_data(bench, progress=prog, refresh=True)
    print(f"\n   {c.shape[1]} series, {c.index.min():%Y-%m-%d} → {c.index.max():%Y-%m-%d}")

    print("2/3 Stress windows…")
    uni = build_universe()
    syms = uni.loc[uni["in_total_market"], "symbol"].tolist()
    cfg = S.cfg()
    proxies = sorted(set(cfg["sector_proxy"].values()) | set(cfg["fallback_proxies"]) | set(bench))
    for key in cfg["historical"]:
        w = S.window_closes(key, syms + proxies)
        print(f"   {key}: {w.shape[1]} series with data")

    print("3/3 Long FX history…")
    fx = S.fx_long(date(2007, 6, 1), date.today())
    (cache_dir() / "stress").mkdir(exist_ok=True)
    fx.to_frame("AEDINR").to_parquet(cache_dir() / "stress" / "fx_long.parquet")
    print(f"   {len(fx)} days, {fx.index.min():%Y-%m-%d} → {fx.index.max():%Y-%m-%d}")

    # copy to demo snapshot
    dd = demo_dir()
    (dd / "stress").mkdir(exist_ok=True)
    for f in ("bt_close.parquet", "bt_volume.parquet"):
        shutil.copy2(cache_dir() / f, dd / f)
    for f in (cache_dir() / "stress").glob("*"):
        shutil.copy2(f, dd / "stress" / f.name)
    print(f"Done in {time.time() - t0:.0f}s — copied to {dd}")


if __name__ == "__main__":
    main()
