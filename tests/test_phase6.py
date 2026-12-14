"""Phase 6 tests: SQLite paper portfolio, lot-level NRI TDS, M2M split, monitoring engine."""
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import costs_tax as ct  # noqa: E402
from core import optimise as O  # noqa: E402
from core import paper  # noqa: E402
from core import rebalance as RB  # noqa: E402
from core.portfolio_store import Store  # noqa: E402


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "p.sqlite")


def test_fund_whole_shares_and_contributions(store):
    w = pd.Series({"A": 0.5, "B": 0.5})
    px = pd.Series({"A": 1000.0, "B": 500.0})
    paper.fund(store, date(2025, 1, 2), 10000, 25.0, w, px, set(), {})
    pos = store.positions()
    assert (pos == pos.round()).all() and pos.sum() > 0
    assert store.contributions_aed() == pytest.approx(10000)
    v = paper.valuation(store, px, 25.0, date(2025, 1, 2))
    assert v["unrealised"] == pytest.approx(0, abs=1e-6)
    assert v["total_aed"] < 10000                                  # FX spread + buy costs
    assert v["costs_aed"] == pytest.approx(10000 - v["total_aed"], rel=1e-6)


def test_price_and_fx_split(store):
    paper.fund(store, date(2025, 1, 2), 10000, 25.0, pd.Series({"A": 1.0}), pd.Series({"A": 1000.0}), set(), {})
    v = paper.valuation(store, pd.Series({"A": 1100.0}), 26.0, date(2025, 6, 1))   # price +10%, rupee weaker
    assert v["price_effect"] > 0 and v["fx_effect"] < 0
    assert v["price_effect"] + v["fx_effect"] == pytest.approx(v["unrealised"])


def test_sell_long_term_lots_first_and_exemption(store):
    store.add_cash(date(2023, 1, 2), 10_000_000, 25.0, "deposit_gross")
    paper.buy(store, "A", 100, 1000.0, date(2023, 1, 2), 25.0, False, "old lot")     # long-term by 2025
    paper.buy(store, "A", 100, 1500.0, date(2025, 3, 1), 25.0, False, "new lot")     # short-term
    sp = paper.sell(store, "A", 100, 2000.0, date(2025, 4, 10), 25.0, False, "test")
    assert sp.stcg_inr == 0 and sp.ltcg_inr > 0                                       # used the old lot
    assert sp.ltcg_inr < 125000 and sp.tax_inr == pytest.approx(0)                   # within ₹1.25 lakh exemption
    left = store.lots()
    assert left["open_shares"].sum() == 100 and left["price_inr"].iloc[0] == 1500.0
    sp2 = paper.sell(store, "A", 100, 3000.0, date(2025, 4, 11), 25.0, False, "test2")   # short-term gain
    assert sp2.stcg_inr > 0
    assert sp2.tax_inr == pytest.approx(sp2.stcg_inr * 0.208, rel=1e-6)


def test_exemption_used_once_per_financial_year(store):
    store.add_cash(date(2023, 1, 2), 10_000_000, 25.0, "deposit_gross")
    paper.buy(store, "A", 1000, 100.0, date(2023, 1, 2), 25.0, False, "x")
    a = paper.sell(store, "A", 500, 300.0, date(2025, 5, 1), 25.0, False, "1")   # ~₹1 lakh LTCG
    b = paper.sell(store, "A", 500, 300.0, date(2025, 6, 1), 25.0, False, "2")   # same FY: exemption mostly used
    assert a.tax_inr == pytest.approx(0)
    assert b.tax_inr > 0
    taxable = b.ltcg_inr - (125000 - a.ltcg_inr)
    assert b.tax_inr == pytest.approx(taxable * 0.125 * 1.04, rel=1e-3)


def test_wait_for_long_term_flag(store):
    store.add_cash(date(2024, 1, 2), 1_000_000, 25.0, "deposit_gross")
    paper.buy(store, "A", 100, 1000.0, date(2024, 5, 1), 25.0, False, "x")
    sp = paper.plan_sale(store, "A", 100, 1500.0, date(2025, 4, 20), False)   # LT from 2025-05-02
    assert 0 < sp.wait_days <= 45 and sp.wait_saving_inr > 0


def _engine_setup(store, restricted=False):
    idx = pd.bdate_range("2022-01-03", periods=800)
    rng = np.random.default_rng(5)
    syms = [f"S{i}" for i in range(12)]
    close = pd.DataFrame({s: 100 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(idx))) for s in syms}, index=idx)
    close["^NSEI"] = 100 * np.cumprod(1 + rng.normal(0.0003, 0.008, len(idx)))
    meta = pd.DataFrame({"name": syms, "industry": [f"Ind{i % 4}" for i in range(12)], "cap_bucket": "Large",
                         "nri_restricted": False}, index=syms)
    w = pd.Series(1 / 12, index=syms)
    d0 = idx[700]
    paper.fund(store, d0, 100000, 25.0, w, close.loc[d0], set(), {"benchmark": "^NSEI"})
    if restricted:
        meta.loc["S3", "nri_restricted"] = True
    d = idx[705]
    ctx = RB.CheckContext(as_of=d.date(), prices=close.loc[d], fx=25.0, close=close.loc[:d], bench="^NSEI", meta=meta,
                          profile="Aggressive", theme="all_market", horizon="5+",
                          cons=O.Constraints(min_stocks=10, max_stocks=12, max_weight=0.15, min_weight=0.02,
                                             max_sector_weight=0.5, max_smallcap=0.5),
                          method="min_variance", candidates=lambda: [])
    return ctx, close, d


def test_quiet_week_means_no_trade(store):
    ctx, close, d = _engine_setup(store)
    rep = RB.run_check(store, ctx, "manual")
    assert rep["trades"] == [] and "no trade needed" in rep["decision_text"]
    assert store.checks()["status"].iloc[-1] == "no_trade"


def test_nri_restricted_holding_is_sold_even_if_costly(store):
    ctx, close, d = _engine_setup(store, restricted=True)
    rep = RB.run_check(store, ctx, "manual")
    sells = [t for t in rep["trades"] if t["side"] == "SELL" and t["symbol"] == "S3"]
    assert sells and sells[0]["mandatory"]
    n = RB.apply_check(store, rep["check_id"], close.loc[d], 25.0, d.date())
    assert n >= 1 and "S3" not in store.positions().index
    assert store.checks()["status"].iloc[-1] == "approved"


def test_value_history_matches_valuation(store):
    ctx, close, d = _engine_setup(store)
    fx = pd.Series(25.0, index=close.index)
    vh = paper.value_history(store, close.loc[:d], fx)
    v = paper.valuation(store, close.loc[d], 25.0, d.date())
    assert vh.iloc[-1] == pytest.approx(v["total_aed"], rel=1e-9)


def test_is_due(store):
    ctx, close, d = _engine_setup(store)
    created = pd.Timestamp(store.meta()["created"]).date()
    assert not RB.is_due(store, "Weekly", created + timedelta(days=3))
    assert RB.is_due(store, "Weekly", created + timedelta(days=8))
    assert not RB.is_due(store, "Manual", created + timedelta(days=100))
