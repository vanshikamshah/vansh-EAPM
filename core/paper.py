"""Paper trading on the SQLite store: fund, buy, sell (lot-level NRI TDS), mark-to-market in AED.

Sales are holding-period aware: long-term lots (held > 12 months) are sold first, oldest first,
then short-term lots. Capital gain per lot = proceeds − cost of acquisition − its share of the buy
costs − its share of the sell costs (all INR). TDS follows core/costs_tax.nri_tds, using the
₹1.25 lakh LTCG exemption still unused in that Indian financial year (April–March).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from core import costs_tax as ct
from core.allocation import allocate
from core.config import load_yaml
from core.pnl import lot_pnl
from core.portfolio_store import Store


def indian_fy(d) -> int:
    d = pd.Timestamp(d)
    return d.year if d.month >= 4 else d.year - 1


def _d(x) -> date:
    return pd.Timestamp(x).date()


# ── funding ──────────────────────────────────────────────────────────────────

def fund(store: Store, d, amount_aed: float, fx: float, weights: pd.Series, prices: pd.Series,
         smallcaps: set[str], meta: dict) -> pd.DataFrame:
    """Start a paper portfolio: convert AED → INR (less the bank's FX spread) and buy whole shares."""
    store.reset()
    gross = amount_aed * fx
    store.add_cash(_d(d), gross, fx, "deposit_gross", f"AED {amount_aed:,.2f} converted at ₹{fx:.4f}")
    store.add_cash(_d(d), -gross * ct.fx_spread(), fx, "fx_spread", "Bank AED→INR conversion spread")
    al = allocate(weights, prices, amount_aed, fx, smallcaps)
    for _, r in al.table.iterrows():
        if r["shares"] > 0:
            buy(store, r["symbol"], int(r["shares"]), float(r["price_inr"]), d, fx, r["symbol"] in smallcaps,
                "Initial purchase")
    store.set_meta(created=str(_d(d)), amount_aed=amount_aed, inception_fx=fx, targets=weights.to_dict(),
                   smallcaps=sorted(smallcaps), ltcg_exempt_used={}, **meta)
    return al.table


def deposit(store: Store, d, amount_aed: float, fx: float, note: str = "Top-up") -> None:
    gross = amount_aed * fx
    store.add_cash(_d(d), gross, fx, "deposit_gross", note)
    store.add_cash(_d(d), -gross * ct.fx_spread(), fx, "fx_spread", "Bank AED→INR conversion spread")


# ── trading ──────────────────────────────────────────────────────────────────

def buy(store: Store, sym: str, qty: int, price: float, d, fx: float, smallcap: bool, reason: str,
        check_id: int | None = None) -> float:
    if qty <= 0:
        return 0.0
    value = qty * price
    cost = ct.trade_cost_inr(value, "buy", smallcap).total
    store.add_lot(sym, _d(d), qty, price, fx, cost)
    store.add_cash(_d(d), -(value + cost), fx, "buy", f"{qty} {sym}")
    store.add_trade(date=_d(d), symbol=sym, side="BUY", shares=qty, price_inr=price, fx=fx, value_inr=value,
                    cost_inr=cost, tax_inr=0.0, gain_inr=0.0, stcg_inr=0.0, ltcg_inr=0.0, reason=reason,
                    check_id=check_id)
    return cost


@dataclass
class SalePlan:
    symbol: str
    qty: int
    value_inr: float
    cost_inr: float
    stcg_inr: float
    ltcg_inr: float
    tax_inr: float
    lots_used: list            # [(lot_id, qty, is_long_term)]
    wait_saving_inr: float     # TDS saved by waiting for short-term lots to turn long-term (if within flag window)
    wait_days: int


def plan_sale(store: Store, sym: str, qty: int, price: float, d, smallcap: bool,
              exempt_used: dict | None = None) -> SalePlan:
    """Work out which lots a sale would use and the TDS it would trigger — without writing anything."""
    d = _d(d)
    lots = store.lots()
    lots = lots[lots["symbol"] == sym].copy()
    lots["lt"] = [d >= ct.lt_qualifying_date(b.date()) for b in lots["buy_date"]]
    lots = lots.sort_values(["lt", "buy_date"], ascending=[False, True])    # long-term first, oldest first
    qty = int(min(qty, lots["open_shares"].sum()))
    value = qty * price
    sell_cost = ct.trade_cost_inr(value, "sell", smallcap).total if qty else 0.0
    cps = sell_cost / qty if qty else 0.0
    left, st, lt, used = qty, 0.0, 0.0, []
    wait_days, st_gain_waitable = 0, 0.0
    flag_days = load_yaml("tax_and_costs")["tax"]["ltcg_wait_flag_days"]
    for _, l in lots.iterrows():
        if left <= 0:
            break
        q = int(min(left, l["open_shares"]))
        buy_cost_ps = l["cost_inr"] / l["shares"]
        g = q * (price - l["price_inr"] - buy_cost_ps - cps)
        if l["lt"]:
            lt += g
        else:
            st += g
            days = (ct.lt_qualifying_date(l["buy_date"].date()) - d).days
            if g > 0 and days <= flag_days:
                wait_days = max(wait_days, days)
                st_gain_waitable += g
        used.append((int(l["id"]), q, bool(l["lt"])))
        left -= q
    if st < 0:
        lt, st = lt + st, 0.0
    if lt < 0:
        st, lt = max(st + lt, 0.0), 0.0
    fy = indian_fy(d)
    ex_total = load_yaml("tax_and_costs")["tax"]["ltcg"]["annual_exemption_inr"]
    used_fy = float((exempt_used or store.meta().get("ltcg_exempt_used", {})).get(str(fy), 0.0))
    tx = ct.nri_tds(st, lt, max(ex_total - used_fy, 0.0))
    saving = 0.0
    if st_gain_waitable > 0:
        tx2 = ct.nri_tds(max(st - st_gain_waitable, 0), lt + st_gain_waitable, max(ex_total - used_fy, 0.0))
        saving = tx.total_inr - tx2.total_inr
    return SalePlan(sym, qty, value, sell_cost, st, lt, tx.total_inr, used, saving, wait_days)


def sell(store: Store, sym: str, qty: int, price: float, d, fx: float, smallcap: bool, reason: str,
         check_id: int | None = None) -> SalePlan:
    sp = plan_sale(store, sym, qty, price, d, smallcap)
    if sp.qty <= 0:
        return sp
    for lot_id, q, _ in sp.lots_used:
        store.reduce_lot(lot_id, q)
    m = store.meta()
    used = m.get("ltcg_exempt_used", {})
    fy = str(indian_fy(d))
    ex_total = load_yaml("tax_and_costs")["tax"]["ltcg"]["annual_exemption_inr"]
    used[fy] = min(ex_total, float(used.get(fy, 0.0)) + max(sp.ltcg_inr, 0.0))
    store.set_meta(ltcg_exempt_used=used)
    store.add_cash(_d(d), sp.value_inr - sp.cost_inr - sp.tax_inr, fx, "sell", f"{sp.qty} {sym} (after costs & TDS)")
    store.add_trade(date=_d(d), symbol=sym, side="SELL", shares=sp.qty, price_inr=price, fx=fx, value_inr=sp.value_inr,
                    cost_inr=sp.cost_inr, tax_inr=sp.tax_inr, gain_inr=sp.stcg_inr + sp.ltcg_inr,
                    stcg_inr=sp.stcg_inr, ltcg_inr=sp.ltcg_inr, reason=reason, check_id=check_id)
    return sp


# ── mark-to-market ───────────────────────────────────────────────────────────

def valuation(store: Store, prices: pd.Series, fx_now: float, as_of=None) -> dict:
    """Holdings, P&L (price vs currency effect), realised P&L, costs and tax — all in AED."""
    as_of = _d(as_of or date.today())
    lots = store.lots()
    rows = []
    for _, l in lots.iterrows():
        p = float(prices.get(l["symbol"], np.nan))
        if not p == p:
            p = l["price_inr"]
        pl = lot_pnl(l["open_shares"], l["price_inr"], l["fx"], p, fx_now)
        lt_date = ct.lt_qualifying_date(l["buy_date"].date())
        rows.append({"symbol": l["symbol"], "shares": l["open_shares"], "cost_inr": l["open_shares"] * l["price_inr"],
                     "value_inr": l["open_shares"] * p, "price_inr": p, "cost_aed": pl.cost_aed,
                     "value_aed": pl.value_aed, "price_effect": pl.price_effect_aed, "fx_effect": pl.fx_effect_aed,
                     "lt_shares": l["open_shares"] if as_of >= lt_date else 0,
                     "days_to_lt": max((lt_date - as_of).days, 0), "buy_date": l["buy_date"]})
    lots_df = pd.DataFrame(rows)
    if len(lots_df):
        h = lots_df.groupby("symbol").agg(shares=("shares", "sum"), cost_inr=("cost_inr", "sum"),
                                          value_inr=("value_inr", "sum"), price_inr=("price_inr", "last"),
                                          cost_aed=("cost_aed", "sum"), value_aed=("value_aed", "sum"),
                                          price_effect=("price_effect", "sum"), fx_effect=("fx_effect", "sum"),
                                          lt_shares=("lt_shares", "sum"), first_buy=("buy_date", "min"))
        st_lots = lots_df[lots_df["days_to_lt"] > 0]
        h["next_lt_days"] = st_lots.groupby("symbol")["days_to_lt"].min().reindex(h.index)
        h["avg_cost_inr"] = h["cost_inr"] / h["shares"]
        h["unrealised"] = h["value_aed"] - h["cost_aed"]
    else:
        h = pd.DataFrame(columns=["shares", "value_aed", "cost_aed", "price_effect", "fx_effect", "unrealised"])
    cash_inr = store.cash_inr()
    cash_aed = cash_inr / fx_now
    tr = store.trades()
    sells = tr[tr["side"] == "SELL"]
    realised = float(((sells["gain_inr"] - sells["tax_inr"]) / sells["fx"]).sum()) if len(sells) else 0.0
    costs = float((tr["cost_inr"] / tr["fx"]).sum()) if len(tr) else 0.0
    cl = store.cash_ledger()
    spread = float((-cl.loc[cl["kind"] == "fx_spread", "amount_inr"] / cl.loc[cl["kind"] == "fx_spread", "fx"]).sum()) \
        if len(cl) else 0.0
    taxes = float((tr["tax_inr"] / tr["fx"]).sum()) if len(tr) else 0.0
    hv = float(h["value_aed"].sum()) if len(h) else 0.0
    total = hv + cash_aed
    invested = store.contributions_aed()
    if len(h):
        h["weight"] = h["value_aed"] / total
        h["unrealised_inr"] = h["value_inr"] - h["cost_inr"]
    # rupee-native figures for the INR display view (historical amounts at their transaction-date values)
    dep_inr = float(cl.loc[cl["kind"] == "deposit_gross", "amount_inr"].sum()) if len(cl) else 0.0
    total_inr = (float(h["value_inr"].sum()) if len(h) else 0.0) + cash_inr
    inr = {"total": total_inr, "invested": dep_inr, "pnl": total_inr - dep_inr,
           "return": total_inr / dep_inr - 1 if dep_inr else 0.0,
           "unrealised": float(h["unrealised_inr"].sum()) if len(h) else 0.0,
           "realised_net": float((sells["gain_inr"] - sells["tax_inr"]).sum()) if len(sells) else 0.0,
           "costs": float(tr["cost_inr"].sum() if len(tr) else 0.0)
           - float(cl.loc[cl["kind"] == "fx_spread", "amount_inr"].sum() if len(cl) else 0.0),
           "taxes": float(tr["tax_inr"].sum()) if len(tr) else 0.0, "cash": cash_inr}
    return {"holdings": h, "lots": lots_df, "cash_inr": cash_inr, "cash_aed": cash_aed, "holdings_aed": hv,
            "total_aed": total, "invested_aed": invested, "total_pnl": total - invested,
            "total_return": total / invested - 1 if invested else 0.0,
            "unrealised": float(h["unrealised"].sum()) if len(h) else 0.0,
            "price_effect": float(h["price_effect"].sum()) if len(h) else 0.0,
            "fx_effect": float(h["fx_effect"].sum()) if len(h) else 0.0,
            "realised_net": realised, "costs_aed": costs + spread, "taxes_aed": taxes, "inr": inr}


def value_history(store: Store, close: pd.DataFrame, fx: pd.Series) -> pd.Series:
    """Daily total AED value since inception, rebuilt from the trade and cash ledgers."""
    m = store.meta()
    if not m.get("created"):
        return pd.Series(dtype=float)
    start = pd.Timestamp(m["created"])
    tr = store.trades()
    cl = store.cash_ledger()
    if tr.empty:
        return pd.Series(dtype=float)
    idx = close.index[close.index >= start]
    if len(idx) == 0:
        return pd.Series(dtype=float)
    tr["date"] = pd.to_datetime(tr["date"])
    tr["signed"] = np.where(tr["side"] == "BUY", tr["shares"], -tr["shares"])
    pos = tr.pivot_table(index="date", columns="symbol", values="signed", aggfunc="sum").reindex(
        idx.union(tr["date"].unique())).fillna(0).cumsum().reindex(idx).ffill().fillna(0)
    cl["date"] = pd.to_datetime(cl["date"])
    cash = cl.groupby("date")["amount_inr"].sum().reindex(idx.union(cl["date"].unique())).fillna(0).cumsum() \
        .reindex(idx).ffill()
    px = close.reindex(index=idx, columns=pos.columns).ffill()
    fxd = fx.reindex(fx.index.union(idx)).ffill().reindex(idx).bfill()
    return ((pos * px).sum(axis=1) + cash) / fxd
