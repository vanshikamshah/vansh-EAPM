"""Add India VIX, the sector indices and the macro-factor series (USD/INR, Brent, US 10y, gold) used by the
Market & Macro page to the price cache and the demo snapshot; also copy the latest RBI / World Bank data
and Screener statements for the plan, shortlist and a set of large companies into the snapshot.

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
    syms = [m["volatility_index"], *m["sector_indices"], "^NSEI", "^BSESN", *m.get("factor_tickers", [])]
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

    from core import macro_data as MD

    MD.rbi_current(force=True)
    for k in MD.WB:
        MD.worldbank(k, force=True)
    MD.snapshot_to_demo()
    print("macro: RBI + World Bank copied to snapshot")

    import json
    import time

    from core import screener as SC
    from core.config import ROOT

    want: list[str] = []
    try:
        want += list(json.loads((ROOT / "data" / "plan.json").read_text(encoding="utf-8"))["weights"])
    except Exception:
        pass
    try:
        want += pd.read_csv(ROOT / "data" / "index_lists" / "nifty100.csv")["Symbol"].tolist()[:100]
    except Exception:
        pass
    ok = 0
    for s in dict.fromkeys(want):
        if SC.save_to_demo(s):
            ok += 1
        time.sleep(1.0)                      # be polite to Screener
    print(f"fundamentals: {ok} companies saved to the snapshot")

if __name__ == "__main__":
    main()
