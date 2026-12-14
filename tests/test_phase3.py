"""Phase 3 tests: costs, NRI TDS, holding period, questionnaire, allocation, optimiser constraints."""
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import costs_tax as ct  # noqa: E402
from core import optimise as O  # noqa: E402
from core.allocation import allocate  # noqa: E402
from core.profile import QUESTIONS, profile_from_score, score_answers  # noqa: E402


# ── costs & tax ──────────────────────────────────────────────────────────────

def test_buy_cost_components():
    cb = ct.trade_cost_inr(100000, "buy")
    assert cb.stt == pytest.approx(100)            # 0.1%
    assert cb.stamp == pytest.approx(15)           # 0.015%
    assert cb.brokerage == pytest.approx(500)      # 0.5%
    assert cb.gst == pytest.approx(0.18 * (cb.brokerage + cb.exchange + cb.sebi))
    assert cb.pis == 100
    sell = ct.trade_cost_inr(100000, "sell")
    assert sell.stamp == 0 and sell.stt == pytest.approx(100)


def test_stcg_tds():
    r = ct.nri_tds(stcg_inr=100000, ltcg_inr=0)
    assert r.base_tax_inr == pytest.approx(20000)
    assert r.cess_inr == pytest.approx(800)        # 4% of 20,000
    assert r.total_inr == pytest.approx(20800)


def test_ltcg_exemption():
    r = ct.nri_tds(stcg_inr=0, ltcg_inr=200000)
    assert r.ltcg_exempt_used_inr == pytest.approx(125000)
    assert r.base_tax_inr == pytest.approx(75000 * 0.125)
    r2 = ct.nri_tds(0, 100000)
    assert r2.total_inr == 0


def test_surcharge_capped():
    r = ct.nri_tds(stcg_inr=20_000_000, ltcg_inr=0)            # ₹2 crore gain
    assert r.surcharge_inr == pytest.approx(r.base_tax_inr * 0.15)


def test_holding_period():
    assert not ct.is_long_term(date(2025, 1, 15), date(2026, 1, 15))   # exactly 12 months → short
    assert ct.is_long_term(date(2025, 1, 15), date(2026, 1, 16))
    assert ct.lt_qualifying_date(date(2025, 3, 31)) == date(2026, 4, 1)


# ── questionnaire ────────────────────────────────────────────────────────────

def test_questionnaire_extremes():
    low = {k: opts[0][0] for k, _, opts in QUESTIONS}
    high = {k: opts[-1][0] for k, _, opts in QUESTIONS}
    assert score_answers(low) == 0 and profile_from_score(0) == "Conservative"
    assert score_answers(high) == 100 and profile_from_score(100) == "Aggressive"
    assert profile_from_score(55) == "Moderate"


# ── allocation ───────────────────────────────────────────────────────────────

def test_allocation_whole_shares_within_budget():
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    px = pd.Series({"A": 1500.0, "B": 820.0, "C": 3100.0})
    a = allocate(w, px, amount_aed=10000, inr_per_aed=25.0)
    t = a.table.set_index("symbol")
    assert (t["shares"] == t["shares"].round()).all()
    spent = t["value_inr"].sum() + t["cost_inr"].sum()
    assert spent <= 10000 * 25 * (1 - ct.fx_spread()) + 1e-6
    assert a.cash_inr >= 0
    assert abs(t.loc["A", "weight"] - 0.5) < 0.05             # close to target
    assert a.fx_cost_aed == pytest.approx(10000 * ct.fx_spread())


# ── optimiser ────────────────────────────────────────────────────────────────

@pytest.fixture
def inputs():
    rng = np.random.default_rng(3)
    n, days = 30, 800
    idx = pd.bdate_range("2021-01-01", periods=days)
    market = rng.normal(0.0004, 0.01, days)
    rets = pd.DataFrame({f"S{i}": 0.8 * market + rng.normal(0.0004 + i * 1e-5, 0.012, days) for i in range(n)},
                        index=idx)
    prices = 100 * (1 + rets).cumprod()
    bench = pd.Series(100 * np.cumprod(1 + market), index=idx)
    sectors = pd.Series({f"S{i}": f"Sector{i % 5}" for i in range(n)})
    caps = pd.Series({f"S{i}": ("Small" if i % 3 == 0 else "Large") for i in range(n)})
    mcap = pd.Series({f"S{i}": 1e11 * (i + 1) for i in range(n)})
    score = pd.Series({f"S{i}": 100 - i for i in range(n)})
    return O.build_inputs(prices, bench, sectors, caps, mcap, score, 0.05)


@pytest.mark.parametrize("method", list(O.METHODS))
def test_every_method_respects_constraints(inputs, method):
    cons = O.Constraints(min_stocks=10, max_stocks=20, max_weight=0.10, min_weight=0.02,
                         max_sector_weight=0.30, max_smallcap=0.20)
    r = O.optimise(method, inputs, cons, "Aggressive")
    w = r.weights
    assert w.sum() == pytest.approx(1, abs=1e-6)
    assert w.max() <= 0.10 + 1e-4 and w.min() >= 0.02 - 1e-4
    assert 10 <= r.n <= 20
    assert w.groupby(inputs.sectors[w.index]).sum().max() <= 0.30 + 1e-4
    assert w[inputs.caps[w.index] == "Small"].sum() <= 0.20 + 1e-4


def test_min_variance_is_lowest_vol(inputs):
    cons = O.Constraints()
    res = {m: O.optimise(m, inputs, cons, "Moderate") for m in ("min_variance", "equal_weight", "max_sharpe")}
    assert res["min_variance"].volatility <= res["equal_weight"].volatility + 1e-6
    assert res["max_sharpe"].sharpe >= res["min_variance"].sharpe - 1e-6


def test_reoptimise_keeps_holdings_and_pins(inputs):
    holdings = [f"S{i}" for i in range(12)]
    w = O.reoptimise("max_sharpe", inputs, holdings, O.Constraints(), "Moderate", {"S3": 0.15, "S5": 0.04})
    assert set(w.index) == set(holdings)
    assert w["S3"] == pytest.approx(0.15, abs=1e-4)      # pinned above the normal 10% max — allowed
    assert w["S5"] == pytest.approx(0.04, abs=1e-4)
    assert w.sum() == pytest.approx(1, abs=1e-6)
    with pytest.raises(ValueError):
        O.reoptimise("min_variance", inputs, holdings[:5], O.Constraints(max_weight=0.10), "Moderate", {})


def test_locked_stock_kept(inputs):
    cons = O.Constraints(locked={"S29": 0.05})
    r = O.optimise("max_sharpe", inputs, cons, "Moderate")
    assert r.weights.get("S29", 0) == pytest.approx(0.05, abs=1e-4)
