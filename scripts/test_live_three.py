"""Three-stock live-data check: RELIANCE, TCS, HDFCBANK through the provider chain.

Run:   python scripts/test_live_three.py            (uses broker if keys are in .env)
Shows which source answered (Live / Delayed / Demo), quotes in INR and AED,
1-year history length and the AED/INR rate used. Never prints any secret.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import fx, state  # noqa: E402
from core.config import broker_secrets_present  # noqa: E402
from core.data import get_history, get_quotes  # noqa: E402
from core.market_clock import market_status_text, now_ist  # noqa: E402
from core.providers import angel  # noqa: E402

SYMBOLS = ["RELIANCE", "TCS", "HDFCBANK"]


def main() -> None:
    print(f"Time: {now_ist():%Y-%m-%d %H:%M:%S} IST · {market_status_text()}")
    if broker_secrets_present():
        ok, msg = angel.login()
        print("Broker login:", msg)
    else:
        print("Broker keys not set in .env → broker skipped, falling back to yfinance.")

    rate = fx.live_rate(force=True)
    print(f"\nAED/INR: 1 AED = ₹{rate.inr_per_aed:.4f}  (method: {rate.method})")

    quotes = get_quotes(SYMBOLS)
    st = state.data_status()
    print(f"Quotes source: {st['label']} — {st['detail']}\n")
    print(f"{'Symbol':10} {'LTP ₹':>10} {'Chg %':>7} {'LTP AED':>9}  {'As of (IST)':16} source")
    for s in SYMBOLS:
        q = quotes.get(s)
        if not q:
            print(f"{s:10} (no quote)")
            continue
        chg = f"{q.change_pct * 100:+.2f}" if q.change_pct is not None else "—"
        print(f"{s:10} {q.ltp:>10,.2f} {chg:>7} {rate.to_aed(q.ltp):>9,.2f}  "
              f"{q.as_of:%Y-%m-%d %H:%M} {q.source}")

    h = get_history(SYMBOLS, years=1)
    print(f"\n1-year adjusted history ({h.source}): {len(h.close)} trading days, "
          f"{h.close.index.min():%d %b %Y} → {h.close.index.max():%d %b %Y}")
    print("1-year total return (INR):",
          ", ".join(f"{c} {(h.close[c].dropna().iloc[-1] / h.close[c].dropna().iloc[0] - 1) * 100:+.1f}%"
                    for c in h.close.columns))
    print("\nOrders placed: none (the app has no order functions).")


if __name__ == "__main__":
    main()
