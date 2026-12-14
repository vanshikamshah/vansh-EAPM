"""Add India VIX and the sector indices used by the Market & Macro page to the price cache and the demo snapshot.

Run:  python scripts/add_macro_series.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from core import state  # noqa: E402
from core.config import demo_dir, load_yaml  # noqa: E402
from core.data import get_history  # noqa: E402


def main() -> None:
    state.set("demo_mode", False)
    m = load_yaml("macro")
    syms = [m["volatility_index"], *m["sector_indices"], "^NSEI"]
    h = get_history(syms, years=6)
    print("cached:", sorted(h.close.columns))
    for name, panel in (("prices_close", h.close), ("prices_volume", h.volume)):
        f = demo_dir() / f"{name}.parquet"
        demo = pd.read_parquet(f)
        add = panel[[c for c in panel.columns if c not in demo.columns]]
        if not add.empty:
            demo = demo.join(add.astype("float32").reindex(demo.index), how="left")
            demo.to_parquet(f)
        print(f"{name}: added {list(add.columns)}")


if __name__ == "__main__":
    main()
