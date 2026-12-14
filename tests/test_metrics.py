"""Metrics tests on small, hand-calculable examples."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import metrics as m  # noqa: E402


def px(values, start="2024-01-01"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_sharpe_brief_example():
    # Brief: 20% return, 30% volatility, 4% risk-free → 0.53
    assert m.sharpe_ratio(0.20, 0.30, 0.04) == pytest.approx(0.5333, abs=1e-4)


def test_sortino_treynor_calmar():
    assert m.sortino_ratio(0.15, 0.10, 0.05) == pytest.approx(1.0)
    assert m.treynor_ratio(0.15, 1.25, 0.05) == pytest.approx(0.08)
    assert m.calmar_ratio(0.12, -0.30) == pytest.approx(0.4)
    assert math.isnan(m.treynor_ratio(0.15, 0, 0.05))


def test_returns_and_cagr():
    p = px([100, 110, 99])
    r = m.returns(p)
    assert list(r.round(6)) == [0.1, -0.1]
    # 252 daily returns doubling → CAGR exactly 100%
    p2 = px(np.linspace(100, 200, 253))
    assert m.cagr(p2) == pytest.approx(1.0)


def test_mean_and_volatility():
    r = pd.Series([0.01, -0.01, 0.01, -0.01])
    assert m.mean_return(r) == pytest.approx(0.0)
    # std (ddof=1) of ±1% alternating, 4 obs = sqrt(4*0.0001/3)
    assert m.volatility(r) == pytest.approx(math.sqrt(0.0004 / 3) * math.sqrt(252))
    assert m.variance(r) == pytest.approx(0.0004 / 3 * 252)


def test_downside_deviation():
    r = pd.Series([0.02, -0.02, 0.0, -0.04])
    # squared shortfalls below 0: 0, 0.0004, 0, 0.0016 → mean 0.0005
    assert m.downside_deviation(r) == pytest.approx(math.sqrt(0.0005) * math.sqrt(252))


def test_drawdown_and_recovery():
    p = px([100, 120, 90, 60, 90, 120, 130])
    assert m.max_drawdown(p) == pytest.approx(-0.5)        # 120 → 60
    assert m.recovery_days(p) == 2                         # trough at 60, back to 120 two days later
    assert m.longest_underwater_days(p) == 3               # 90, 60, 90
    assert math.isnan(m.recovery_days(px([100, 80, 90])))  # never recovered


def test_var_es():
    r = pd.Series(np.arange(-10, 10) / 100)                # −10% … +9%, 20 values
    v = m.var_historical(r, 0.95)
    assert v == pytest.approx(np.quantile(r, 0.05))
    assert m.expected_shortfall(r, 0.95) <= v
    assert m.expected_shortfall(r, 0.95) == pytest.approx(-0.10)


def test_pct_positive_months():
    idx = pd.date_range("2024-01-31", periods=5, freq="ME")
    p = pd.Series([100, 110, 105, 120, 130], index=idx, dtype=float)
    assert m.pct_positive_months(p) == pytest.approx(3 / 4)


def test_beta_alpha_r2_when_stock_is_2x_market():
    rng = np.random.default_rng(0)
    rb = pd.Series(rng.normal(0.0005, 0.01, 500), index=pd.bdate_range("2022-01-01", periods=500))
    r = 2 * rb
    assert m.beta(r, rb) == pytest.approx(2.0)
    assert m.r_squared(r, rb) == pytest.approx(1.0)
    sys_v, unsys_v = m.risk_split(r, rb)
    assert unsys_v == pytest.approx(0.0, abs=1e-10)
    # α = R − [rf + β(R_b − rf)] with R = 2R_b  →  α = rf(β − 1) = rf
    assert m.jensen_alpha(r, rb, 0.05) == pytest.approx(0.05)
    assert m.tracking_error(rb, rb) == pytest.approx(0.0)


def test_capture_ratios():
    idx = pd.date_range("2024-01-31", periods=5, freq="ME")
    b = pd.Series([100, 110, 99, 108.9, 98.01], index=idx)    # +10, −10, +10, −10
    s = pd.Series([100, 105, 99.75, 104.7375, 99.500625], index=idx)  # +5, −5 …
    up, dn = m.capture_ratios(s, b)
    assert up == pytest.approx(0.5) and dn == pytest.approx(0.5)


def test_omega_and_skew():
    r = pd.Series([0.02, -0.01, 0.03, -0.02])
    assert m.omega_ratio(r) == pytest.approx(0.05 / 0.03)
    sym = pd.Series([-0.02, -0.01, 0.0, 0.01, 0.02])
    assert m.skewness(sym) == pytest.approx(0.0, abs=1e-12)


def test_multi_beta_recovers_known_slopes():
    rng = np.random.default_rng(7)
    n = 1000
    f = pd.DataFrame({"mkt": rng.normal(0, 0.01, n), "fx": rng.normal(0, 0.004, n)})
    r = 0.9 * f["mkt"] - 1.5 * f["fx"] + rng.normal(0, 0.0005, n)
    b = m.multi_beta(r, f)
    assert b["mkt"] == pytest.approx(0.9, abs=0.02) and b["fx"] == pytest.approx(-1.5, abs=0.05)


def test_dcf_value():
    from core.valuation import dcf_value, intrinsic_value

    # zero growth, 10% discount, 0% terminal growth → perpetuity 100/0.10 = 1000
    assert dcf_value(100, 0.0, 0.10, 0.0, 5) == pytest.approx(1000, rel=1e-9)
    iv = intrinsic_value({"free_cf": 100.0, "market_cap": 1000.0, "revenue_growth": 0.0, "total_debt": 5000.0,
                          "cash_and_investments": 0.0}, price=10.0, beta=1.0, rf=0.05, erp=0.05,
                         terminal_growth=0.0)
    assert iv["value_per_share"] == pytest.approx(10.0)        # 1000 equity ÷ 100 shares; levered FCF → debt not re-subtracted
    assert iv["margin_of_safety"] == pytest.approx(0.0) and not iv["unreliable"]
    assert intrinsic_value({"free_cf": 5.0, "market_cap": 1.0}, 1.0, 1.0, 0.05, 0.05, "Financial Services") is None


def test_stock_metrics_runs():
    rng = np.random.default_rng(1)
    b = px(100 * np.cumprod(1 + rng.normal(0.0004, 0.01, 800)))
    s = px(100 * np.cumprod(1 + rng.normal(0.0006, 0.02, 800)))
    out = m.stock_metrics(s, b, 0.06)
    assert set(["sharpe", "beta", "max_drawdown", "var_95_daily", "omega"]) <= set(out)
    assert out["max_drawdown"] < 0 and out["volatility"] > 0
