"""Save a news snapshot for demo mode: market headlines + the stocks that have a Screener demo snapshot.

    python scripts/build_news_snapshot.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from core import news as N  # noqa: E402
from core.config import demo_dir  # noqa: E402

if __name__ == "__main__":
    uni = pd.read_parquet(demo_dir() / "universe.parquet")
    names = dict(zip(uni["symbol"], uni["name"]))
    syms = sorted(p.stem for p in (demo_dir() / "screener").glob("*.json"))
    n = N.snapshot_to_demo(syms, names)
    print(f"Saved {n} headlines for {len(syms)} stocks + market news to {demo_dir() / 'news'}")
