"""Phase 5 tests: stress maths, Monte Carlo, walk-forward backtest (synthetic data, no internet)."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import backtest as B  # noqa: E402
from core import costs_tax as ct  # noqa: E402
from core import stress as S  # noqa: E402


# ── stress ───────────────────────────────────────────────────────────────────

def test_stock_shocks_beta_sector_cap_floor():
    betas = pd.Series({"A": 1.2, "B": 0.5, "C": 3.0})
    sectors = pd.Series({"A": "Information Technology", "B": "Healthcare", "C": "Realty"})
    caps = pd.Series({"A": "Large", "B": "Small", "C": "Small"})
    sc = {"market": -0.30, "sectors": {"Information Technology": -0.10}, "caps": {"Small": -0.05}}
    r = S.stock_shocks(sc, betas, sectors, caps)
    assert r["A"] == pytest.approx(-0.46)            # 1.2 × −30% − 10%
    assert r["B"] == pytest.approx(-0.20)            # 0.5 × −30% − 5%
    sc2 = {"market": -0.60, "caps": {"Small": -0.40}}
    assert S.stock_shocks(sc2, betas, sectors, caps)["C"] == pytest.approx(-0.95)   # floored


def test_nri_currency_and_combined():
    w = pd.Series({"A": 0.5, "B": 0.5})
    betas = pd.Series({"A": 1.0, "B": 1.0})
    sec = pd.Series({"A": "x", "B": "y"})
    caps = pd.Series({"A": "Large", "B": "Large"})
    fx_only = S.apply_shock("inr", {"label": "x", "fx": -0.10}, "NRI", w, betas, sec, caps)
    assert fx_only.port_aed == pytest.approx(-0.10)
    both = S.apply_shock("c", {"label": "x", "market": -0.20, "fx": -0.10}, "NRI", w, betas, sec, caps)
    assert both.port_aed == pytest.approx(0.8 * 0.9 - 1)          # −28%


def test_months_to_recover():
    assert S.months_to_recover(-0.20, 0.12) == pytest.approx(math.log(1.25) / math.log(1.12 ** (1 / 12)))
    assert S.months_to_recover(0.05, 0.12) == 0
    assert math.isinf(S.months_to_recover(-0.1, 0.0))


def test_correlation_shock_is_worse():
    cov = pd.DataFrame([[0.04, 0.0], [0.0, 0.04]], index=list("AB"), columns=list("AB"))
    sh = S.correlation_shock(pd.Series({"A": 0.5, "B": 0.5}), cov)
    normal = -2.326 * math.sqrt(0.02) * math.sqrt(21 / 252)
    assert sh.port_aed < normal < 0


def test_monte_carlo_deterministic_when_no_volatility():
    mc = S.monte_carlo(100000, 2, 0.10, 0.0, method="normal", paths=200)
    assert mc.bands["p50"].iloc[-1] == pytest.approx(100000 * 1.10 ** 2, rel=1e-6)
    assert mc.prob_loss == 0
    mc2 = S.monte_carlo(1000, 1, 0.0, 0.0, method="normal", topup=100, paths=10)
    assert mc2.invested == 1000 + 12 * 100
    assert mc2.final.mean() == pytest.approx(2200, rel=1e-6)


def test_window_return_requires_listing_at_start():
    idx = pd.bdate_range("2020-01-01", periods=60)
    s = pd.Series(np.linspace(100, 80, 60), index=idx)
    r, path = S._window_return(s, idx[0], idx[-1])
    assert r == pytest.approx(-0.20)
    late = s[idx >= idx[30]]
    assert S._window_return(late, idx[0], idx[-1]) is None       # not listed at window start → proxy
    bad = s.copy()
    bad.iloc[:20] = 2.9                                          # corrupt: a 30-fold one-day "jump"
    assert S._window_return(bad, idx[0], idx[-1]) is None        # rejected as bad data → proxy


# ── backtest ─────────────────────────────────────────────────────────────────

def test_schedule_quarterly():
    d = pd.bdate_range("2024-01-01", "2024-12-31")
    s = B.schedule(d, "Q")
    assert [x.month for x in s] == [1, 4, 7, 10] and s[0] == d[0]


def _flat_market(days=300, syms=("A", "B")):
    idx = pd.bdate_range("2023-01-02", periods=days)
    return pd.DataFrame({s: 100.0 for s in syms}, index=idx), pd.Series(25.0, index=idx)


def test_buyhold_flat_prices_only_costs():
    close, fx = _flat_market()
    cfg = B.BTConfig(amount_aed=100000)
    t0 = close.index[0]
    res = B.simulate("bh", close, fx, {t0: (pd.Series({"A": 0.5, "B": 0.5}), None)}, "buyhold", cfg, set())
    start_inr = 100000 * 25 * (1 - ct.fx_spread())
    assert res.taxes_aed == 0
    assert res.value_aed.iloc[-1] == pytest.approx(res.value_aed.iloc[0])            # nothing moves after day 1
    assert res.value_aed.iloc[0] < start_inr / 25                                       # buy costs paid
    assert res.n_trades == 2


def test_selling_a_short_term_gain_pays_stcg():
    close, fx = _flat_market()
    close.loc[close.index[100]:, "A"] = 200.0                     # A doubles
    t0, t1 = close.index[0], close.index[150]
    targets = {t0: (pd.Series({"A": 1.0}), None), t1: (pd.Series({"B": 1.0}), None)}
    res = B.simulate("x", close, fx, targets, "rule", B.BTConfig(amount_aed=100000), set())
    sells = res.trades[res.trades["side"] == "SELL"]
    assert len(sells) == 1 and sells["tax_inr"].iloc[0] > 0
    gain = sells["shares"].iloc[0] * 100.0                          # ₹100 gain per share before costs
    assert sells["tax_inr"].iloc[0] == pytest.approx(gain * 0.208, rel=0.02)      # 20% + 4% cess


def test_weekly_trades_more_than_rule():
    close, fx = _flat_market(260)
    rng = np.random.default_rng(0)
    close["A"] = 100 * np.cumprod(1 + rng.normal(0, 0.02, len(close)))
    close["B"] = 100 * np.cumprod(1 + rng.normal(0, 0.02, len(close)))
    targets = {close.index[0]: (pd.Series({"A": 0.5, "B": 0.5}), None)}
    cfg = B.BTConfig(amount_aed=100000)
    rule = B.simulate("r", close, fx, targets, "rule", cfg, set())
    weekly = B.simulate("w", close, fx, targets, "weekly", cfg, set())
    assert weekly.n_trades > rule.n_trades
    assert weekly.costs_aed > rule.costs_aed


def test_no_look_ahead_in_targets():
    idx = pd.bdate_range("2019-01-01", periods=900)
    rng = np.random.default_rng(1)
    syms = [f"S{i}" for i in range(15)]
    close = pd.DataFrame({s: 100 * np.cumprod(1 + rng.normal(0.0005, 0.012, len(idx))) for s in syms}, index=idx)
    vol = pd.DataFrame(1e7, index=idx, columns=syms)
    bench = pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(idx))), index=idx)
    meta = pd.DataFrame({"name": syms, "industry": [f"Ind{i % 5}" for i in range(15)], "cap_bucket": "Large",
                         "nri_restricted": False}, index=syms)
    cfg = B.BTConfig(lookback_years=2, shortlist=12, cons={"min_stocks": 10, "max_stocks": 12, "max_weight": 0.15,
                                                           "min_weight": 0.02, "max_sector_weight": 0.4,
                                                           "max_smallcap": 0.3})
    t1 = B.build_targets(close, vol, bench, meta, cfg)
    first = sorted(t1)[0]
    future = close.copy()
    future.loc[first:, :] *= np.linspace(1, 3, len(future.loc[first:]))[:, None] * (1 + np.arange(15) / 10)
    t2 = B.build_targets(future, vol, bench, meta, cfg)
    pd.testing.assert_series_equal(t1[first][0].sort_index(), t2[first][0].sort_index())
