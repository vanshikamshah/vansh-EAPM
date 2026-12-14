"""AED budget → INR (after the bank's FX spread) → whole shares, with buy costs reserved.

Steps
1. INR available = AED amount × (INR per AED) × (1 − FX spread).
2. Target rupees per stock = weight × INR available ÷ (1 + variable buy-cost rate).
3. Buy floor(target ÷ price) shares of each stock.
4. Greedy top-up: while cash remains, buy one more share of the stock that is furthest
   below its target weight and still affordable (including its costs).
5. Leftover cash is reported in AED.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core.costs_tax import fx_spread, trade_cost_inr, variable_cost_rate


@dataclass
class Allocation:
    table: pd.DataFrame        # symbol, shares, price_inr, value_inr, value_aed, cost_inr, cost_aed, weight, target
    cash_inr: float            # rupees left after buying
    cash_aed: float
    amount_aed: float
    inr_per_aed: float
    fx_cost_aed: float         # AED lost to the conversion spread
    total_cost_aed: float      # all buy charges (excl. FX spread) in AED

    @property
    def invested_aed(self) -> float:
        return float(self.table["value_aed"].sum())


def allocate(weights: pd.Series, prices_inr: pd.Series, amount_aed: float, inr_per_aed: float,
             smallcaps: set[str] | None = None) -> Allocation:
    smallcaps = smallcaps or set()
    w = weights[weights > 0]
    w = w / w.sum()
    px = prices_inr.reindex(w.index).astype(float)
    if px.isna().any():
        missing = ", ".join(px[px.isna()].index)
        raise ValueError(f"No current price for: {missing}")
    spread = fx_spread()
    inr_total = amount_aed * inr_per_aed * (1 - spread)
    fx_cost_aed = amount_aed * spread

    def buy_cost(sym: str, value: float) -> float:
        return trade_cost_inr(value, "buy", sym in smallcaps).total if value > 0 else 0.0

    rate = variable_cost_rate("buy")
    targets = w * inr_total / (1 + rate)
    shares = np.floor(targets / px).astype(int)
    shares = shares.clip(lower=0)

    def spent(sh: pd.Series) -> float:
        vals = sh * px
        return float(vals.sum() + sum(buy_cost(s, vals[s]) for s in sh.index))

    # if fixed charges pushed us over budget, trim the most overweight name until it fits
    while spent(shares) > inr_total and shares.sum() > 0:
        over = (shares * px / inr_total - w).idxmax()
        shares[over] -= 1
    # greedy top-up toward targets
    for _ in range(10000):
        cash = inr_total - spent(shares)
        gap = (targets - shares * px) / px          # shares short of target
        affordable = [s for s in gap.sort_values(ascending=False).index
                      if px[s] + (buy_cost(s, (shares[s] + 1) * px[s]) - buy_cost(s, shares[s] * px[s])) <= cash]
        if not affordable or gap[affordable[0]] < 0.5:
            break
        shares[affordable[0]] += 1

    value = shares * px
    cost = pd.Series({s: buy_cost(s, value[s]) for s in w.index})
    tbl = pd.DataFrame({"symbol": w.index, "target_weight": w.values, "shares": shares.values,
                        "price_inr": px.values, "value_inr": value.values, "cost_inr": cost.values})
    invested = tbl["value_inr"].sum()
    tbl["weight"] = tbl["value_inr"] / invested if invested else 0.0
    tbl["value_aed"] = tbl["value_inr"] / inr_per_aed
    tbl["cost_aed"] = tbl["cost_inr"] / inr_per_aed
    cash_inr = inr_total - float(value.sum() + cost.sum())
    return Allocation(tbl, cash_inr, cash_inr / inr_per_aed, amount_aed, inr_per_aed, fx_cost_aed,
                      float(cost.sum()) / inr_per_aed)
