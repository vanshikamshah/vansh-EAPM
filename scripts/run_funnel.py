"""Run the screening funnel from the command line (also warms the price & fundamentals caches).

    python scripts/run_funnel.py --theme quality_compounders --profile Moderate
    python scripts/run_funnel.py --demo          # use the offline snapshot
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import pipeline, state  # noqa: E402
from core.screening import ScreenSettings  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="all_market")
    ap.add_argument("--profile", default="Moderate")
    ap.add_argument("--horizon", default="3-5")
    ap.add_argument("--scope", default="all", choices=list(pipeline.SCOPES))
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    state.set("demo_mode", a.demo)
    t0 = time.time()
    last = [""]

    def prog(f, msg):
        if msg != last[0]:
            print(f"\r[{f * 100:5.1f}%] {msg[:70]:70}", end="", flush=True)
            last[0] = msg

    res = pipeline.run(ScreenSettings(profile=a.profile, theme=a.theme, horizon=a.horizon), a.scope, prog)
    print(f"\n\nFunnel ({a.theme}, {a.profile}, benchmark {res.benchmark}, prices to {res.as_of}) "
          f"in {time.time() - t0:.0f}s")
    for st in res.stages:
        print(f"  {st['stage']:>2} {st['name']:26} in {st['entered']:>5}  pass {st['passed']:>5}  "
              f"rejected {st['rejected']:>5}  flagged {st['flagged']:>4}")
    print("\nTop 15 of the shortlist:")
    cols = ["symbol", "industry", "cap_bucket", "composite", "decision", "sharpe", "max_drawdown"]
    print(res.shortlist[cols].head(15).round(2).to_string(index=False))
    for stg in (1, 2, 5, 8):
        d = res.drops(stg)["reason"].str.replace(r"[\d.,₹%]+", "#", regex=True).value_counts().head(3)
        print(f"\nTop stage-{stg} drop reasons:\n{d.to_string()}")


if __name__ == "__main__":
    main()
