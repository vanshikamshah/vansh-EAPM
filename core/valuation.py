"""Intrinsic value (checkpoint 30): a simple two-stage free-cash-flow-to-equity (FCFE) DCF.

Yahoo's `freeCashflow` is LEVERED free cash flow (after interest), i.e. cash available to
shareholders — so it is discounted at the cost of equity and debt is NOT subtracted again.

    Stage 1 (years 1..N):  FCFE_t = FCFE_0 · (1 + g)^t,  discounted at r
    Terminal value:         TV = FCFE_N · (1 + g_T) / (r − g_T),  discounted at (1 + r)^N
    Equity value           = PV(FCFE) + PV(TV)
    Value per share        = equity value ÷ shares,  shares = market cap ÷ price
    Discount rate r        = CAPM cost of equity: r_f + β · ERP  (floored at 10%)
    Growth g               = latest revenue growth, clipped to 0–15%
    Margin of safety       = value per share ÷ price − 1

Not meaningful for banks/lenders (their 'free cash flow' is not comparable) or loss-makers with
negative FCF — the function returns None in those cases.
"""
from __future__ import annotations

import math


def dcf_value(fcf0: float, growth: float, discount: float, terminal_growth: float = 0.05, years: int = 5) -> float:
    """Present value of the firm's free cash flows (stage 1 + terminal)."""
    if discount <= terminal_growth:
        raise ValueError("discount rate must exceed terminal growth")
    pv = sum(fcf0 * (1 + growth) ** t / (1 + discount) ** t for t in range(1, years + 1))
    fcf_n = fcf0 * (1 + growth) ** years
    tv = fcf_n * (1 + terminal_growth) / (discount - terminal_growth)
    return pv + tv / (1 + discount) ** years


def intrinsic_value(f: dict, price: float, beta: float, rf: float, erp: float, industry: str = "",
                    terminal_growth: float = 0.05) -> dict | None:
    def ok(x):
        return x is not None and not (isinstance(x, float) and math.isnan(x))

    fcf, mcap = f.get("free_cf"), f.get("market_cap")
    if industry == "Financial Services" or not (ok(fcf) and ok(mcap) and ok(price)) or fcf <= 0 or price <= 0:
        return None
    g = f.get("revenue_growth")
    g = min(max(g if ok(g) else 0.08, 0.0), 0.15)
    r = max(rf + (beta if ok(beta) else 1.0) * erp, 0.10)
    equity = dcf_value(fcf, g, r, terminal_growth)          # FCFE → equity value directly
    shares = mcap / price
    per_share = equity / shares
    mos = per_share / price - 1
    # FCF yield far below/above normal usually means a heavy-investment (or one-off) year
    unreliable = not (-0.8 < mos < 3.0)
    return {"value_per_share": per_share, "margin_of_safety": mos, "growth": g, "discount": r,
            "terminal_growth": terminal_growth, "fcf_yield": fcf / mcap, "unreliable": unreliable}
