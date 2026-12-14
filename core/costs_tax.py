"""Transaction costs and NRI tax (TDS) on listed-equity sales.

All rates come from config/tax_and_costs.yaml ("verify current rates before use").
Costs are computed in INR (Indian charges) and converted to AED by the caller.

Buy cost (delivery):  brokerage + STT + exchange + SEBI + GST(on brokerage+exchange+SEBI)
                      + stamp duty + PIS charge + slippage
Sell cost (delivery): brokerage + STT + exchange + SEBI + GST + PIS charge + slippage
FX conversion:        AED↔INR spread charged by the bank on the converted amount
NRI TDS (on gains):   STCG (≤12m) 20%, LTCG (>12m) 12.5% above ₹1.25 lakh/FY,
                      + surcharge (capped 15%) + 4% cess on (tax + surcharge)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from core.config import load_yaml


def _c() -> dict:
    return load_yaml("tax_and_costs")["costs"]


def _t() -> dict:
    return load_yaml("tax_and_costs")["tax"]


@dataclass(frozen=True)
class CostBreakdown:
    brokerage: float
    stt: float
    exchange: float
    sebi: float
    gst: float
    stamp: float
    pis: float
    slippage: float

    @property
    def total(self) -> float:
        return (self.brokerage + self.stt + self.exchange + self.sebi + self.gst + self.stamp
                + self.pis + self.slippage)


def trade_cost_inr(value_inr: float, side: str, smallcap: bool = False) -> CostBreakdown:
    """All charges for one delivery trade of `value_inr` rupees. side = 'buy' or 'sell'."""
    c = _c()
    if value_inr <= 0:
        return CostBreakdown(0, 0, 0, 0, 0, 0, 0, 0)
    brok = max(value_inr * c["brokerage_pct"], c["brokerage_min_inr"])
    stt = value_inr * (c["stt_delivery_buy"] if side == "buy" else c["stt_delivery_sell"])
    exch = value_inr * c["exchange_txn_pct"]
    sebi = value_inr / 1e7 * c["sebi_fee_per_crore_inr"]
    gst = (brok + exch + sebi) * c["gst_rate"]
    stamp = value_inr * c["stamp_duty_buy"] if side == "buy" else 0.0
    slip = value_inr * (c["slippage_pct_smallcap"] if smallcap else c["slippage_pct"])
    return CostBreakdown(brok, stt, exch, sebi, gst, stamp, c["pis_charge_per_trade_inr"], slip)


def variable_cost_rate(side: str, smallcap: bool = False) -> float:
    """Cost as a fraction of trade value, excluding the fixed per-trade PIS charge."""
    big = 1e9
    cb = trade_cost_inr(big, side, smallcap)
    return (cb.total - cb.pis) / big


def fx_spread() -> float:
    return _c()["fx_spread_pct"]


# ── NRI capital-gains TDS ────────────────────────────────────────────────────

def months_held(buy: date, sell: date) -> float:
    return (sell - buy).days / 30.4375


def lt_qualifying_date(buy: date) -> date:
    """First sale date that counts as long-term: buy date + 12 calendar months + 1 day."""
    import pandas as pd

    m = _t()["holding_period_months_for_lt"]
    return (pd.Timestamp(buy) + pd.DateOffset(months=m) + pd.Timedelta(days=1)).date()


def is_long_term(buy: date, sell: date) -> bool:
    """Listed equity is long-term if held for MORE than 12 months."""
    return sell >= lt_qualifying_date(buy)


def surcharge_rate(total_income_inr: float) -> float:
    t = _t()["surcharge"]
    rate = 0.0
    for threshold, r in t["slabs"]:
        if total_income_inr > threshold:
            rate = r
    return min(rate, t["cap"])


@dataclass(frozen=True)
class TaxResult:
    stcg_inr: float
    ltcg_inr: float
    ltcg_exempt_used_inr: float
    base_tax_inr: float
    surcharge_inr: float
    cess_inr: float

    @property
    def total_inr(self) -> float:
        return self.base_tax_inr + self.surcharge_inr + self.cess_inr


def nri_tds(stcg_inr: float, ltcg_inr: float, ltcg_exemption_left_inr: float | None = None,
            other_income_inr: float = 0.0) -> TaxResult:
    """TDS on realised gains in one financial year. Losses are NOT carried here (simplified):
    negative gains reduce gains of the same type only."""
    t = _t()
    exempt = t["ltcg"]["annual_exemption_inr"] if ltcg_exemption_left_inr is None else ltcg_exemption_left_inr
    st = max(stcg_inr, 0.0)
    lt = max(ltcg_inr, 0.0)
    used = min(lt, max(exempt, 0.0))
    base = st * t["stcg"]["rate"] + (lt - used) * t["ltcg"]["rate"]
    sur = base * surcharge_rate(other_income_inr + st + lt)
    cess = (base + sur) * t["cess"]
    return TaxResult(st, lt, used, base, sur, cess)


def effective_stcg_rate() -> float:
    """All-in short-term rate with no surcharge: 20% × 1.04 = 20.8%."""
    t = _t()
    return t["stcg"]["rate"] * (1 + t["cess"])
