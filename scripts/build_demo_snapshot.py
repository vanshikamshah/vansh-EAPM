"""Build the offline demo snapshot in data/demo/ so the app runs with no internet.

Run (takes ~3–8 minutes the first time):
    python scripts/build_demo_snapshot.py                 # Nifty Total Market (~750 stocks)
    python scripts/build_demo_snapshot.py --universe all  # every NSE equity (~2,000; slower, bigger)

Writes: universe.parquet, prices_close.parquet, prices_volume.parquet, fx_aedinr.parquet,
meta.json. Later phases add fundamentals and stress-window data here too.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml  # noqa: E402

from core import fx, state  # noqa: E402
from core.config import CONFIG_DIR, demo_dir  # noqa: E402
from core.data import get_history  # noqa: E402
from core.market_clock import now_ist  # noqa: E402
from core.universe import build_universe  # noqa: E402

BENCHMARKS = ["^NSEI", "^CRSLDX", "^NSEBANK", "^CNXIT", "^CNXPHARMA", "^CNXFMCG",
              "^CNXINFRA", "^CNXENERGY", "^NSMIDCP"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", choices=["total_market", "all"], default="all")
    ap.add_argument("--years", type=float, default=6)
    a = ap.parse_args()
    state.set("demo_mode", False)
    t0 = time.time()

    uni = build_universe()
    syms = uni["symbol"].tolist() if a.universe == "all" else uni.loc[uni["in_total_market"], "symbol"].tolist()
    from core.pipeline import benchmark_symbols

    bench = sorted(set(BENCHMARKS) | set(benchmark_symbols()))
    print(f"Universe rows: {len(uni)} · snapshot symbols: {len(syms)} + {len(bench)} benchmarks")

    def prog(f: float, msg: str) -> None:
        print(f"\r  downloading prices… {f * 100:5.1f}%  {msg}   ", end="", flush=True)

    h = get_history(syms + bench, years=a.years, progress=prog)
    print()
    out = demo_dir()
    keep = h.close.columns
    uni["in_demo_prices"] = uni["symbol"].isin(keep)
    uni.to_parquet(out / "universe.parquet", index=False)   # full NSE list (metadata only)
    h.close.astype("float32").to_parquet(out / "prices_close.parquet")
    h.volume.astype("float32").to_parquet(out / "prices_volume.parquet")
    f = fx.history(date.today() - timedelta(days=int(365.25 * a.years) + 10))
    f.to_frame("AEDINR").to_parquet(out / "fx_aedinr.parquet")

    # Fundamentals for every stock that can reach Stage 8 under the LOOSEST settings
    # (Aggressive, whole market, 5+ years) — a superset of what any theme/profile needs.
    print("Running the loosest funnel to collect fundamentals…")
    from core.fundamentals import get_fundamentals
    from core.screening import ScreenSettings, run_funnel

    bench_cols = [c for c in bench if c in h.close.columns]
    res = run_funnel(uni, h.close, h.volume, h.close[bench_cols],
                     ScreenSettings(profile="Aggressive", theme="all_market", horizon="5+"),
                     get_fundamentals, lambda fr, msg: print(f"\r  {msg[:60]:60}", end="", flush=True))
    print()
    res.fundamentals.to_parquet(out / "fundamentals.parquet")
    print(f"Fundamentals saved for {len(res.fundamentals)} stocks")
    meta = {"built_at": now_ist().isoformat(timespec="seconds"), "universe": a.universe,
            "symbols": int(len(keep)), "first": str(h.close.index.min().date()),
            "last": str(h.close.index.max().date()), "fx_last": float(f.dropna().iloc[-1])}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"Done in {time.time() - t0:.0f}s → {out}")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
