"""Mark-to-market P&L in AED, split into a stock-price effect and a currency effect.

For a lot of q shares bought at price P0 (INR) when 1 AED = FX0 INR, now priced P1 at FX1:

    cost_aed        = q·P0 / FX0
    value_aed       = q·P1 / FX1
    price_effect    = q·(P1 − P0) / FX0           (price move, at the purchase FX rate)
    currency_effect = q·P1 · (1/FX1 − 1/FX0)      (rupee move vs AED on today's INR value)
    price_effect + currency_effect = value_aed − cost_aed   (exact, no residual)
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PnL:
    cost_aed: float
    value_aed: float
    price_effect_aed: float
    fx_effect_aed: float

    @property
    def total_aed(self) -> float:
        return self.value_aed - self.cost_aed

    @property
    def total_pct(self) -> float:
        return self.total_aed / self.cost_aed if self.cost_aed else 0.0


def lot_pnl(qty: float, buy_price_inr: float, buy_fx: float, price_inr: float, fx: float) -> PnL:
    """P&L of one lot in AED with the price / currency split (see module docstring)."""
    cost = qty * buy_price_inr / buy_fx
    value = qty * price_inr / fx
    price_eff = qty * (price_inr - buy_price_inr) / buy_fx
    fx_eff = qty * price_inr * (1 / fx - 1 / buy_fx)
    return PnL(cost, value, price_eff, fx_eff)


def combine(items: list[PnL]) -> PnL:
    return PnL(sum(i.cost_aed for i in items), sum(i.value_aed for i in items),
               sum(i.price_effect_aed for i in items), sum(i.fx_effect_aed for i in items))
