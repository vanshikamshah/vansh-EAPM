"""Portfolio risk tests on hand-checkable cases."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import risk as R  # noqa: E402


def cov_diag(vols, names=None):
    names = names or [f"S{i}" for i in range(len(vols))]
    return pd.DataFrame(np.diag(np.square(vols)), index=names, columns=names)


def test_risk_contributions_sum_to_vol():
    c = pd.DataFrame([[0.04, 0.01], [0.01, 0.09]], index=["A", "B"], columns=["A", "B"])
    w = pd.Series({"A": 0.6, "B": 0.4})
    rc = R.risk_contributions(w, c)
    vol = math.sqrt(0.36 * 0.04 + 0.16 * 0.09 + 2 * 0.24 * 0.01)
    assert rc["ccr"].sum() == pytest.approx(vol)
    assert rc["pct_risk"].sum() == pytest.approx(1.0)


def test_equal_weight_uncorrelated():
    c = cov_diag([0.2] * 4)
    w = pd.Series(0.25, index=c.index)
    assert R.hhi(w) == pytest.approx(0.25)
    assert R.effective_n(w) == pytest.approx(4)
    assert R.effective_number_of_bets(w, c) == pytest.approx(4, rel=1e-6)
    assert R.diversification_ratio(w, c) == pytest.approx(2.0)      # Σwσ / σ_p = 0.2 / 0.1


def test_single_asset_has_no_diversification():
    c = cov_diag([0.3])
    w = pd.Series({"S0": 1.0})
    assert R.diversification_ratio(w, c) == pytest.approx(1.0)


def test_aed_returns_constant_fx():
    idx = pd.bdate_range("2024-01-01", periods=5)
    r = pd.Series([0.0, 0.01, -0.02, 0.03, 0.0], index=idx)
    fx = pd.Series(25.0, index=idx)
    assert np.allclose(R.to_aed_returns(r, fx).to_numpy(), r.iloc[1:].to_numpy())


def test_aed_returns_rupee_falls():
    idx = pd.bdate_range("2024-01-01", periods=2)
    r = pd.Series([0.0, 0.0], index=idx)
    fx = pd.Series([25.0, 25.5], index=idx)          # rupee weakens 2%
    assert R.to_aed_returns(r, fx).iloc[0] == pytest.approx(25 / 25.5 - 1)


def test_parametric_es():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0, 0.01, 200000))
    v, e = R.var_es_parametric(r, 0.95)
    assert v == pytest.approx(-1.6449 * 0.01, rel=0.02)
    assert e == pytest.approx(-2.0627 * 0.01, rel=0.02)


def test_tail_dependence_identical_series():
    rng = np.random.default_rng(1)
    s = pd.Series(rng.normal(0, 0.01, 500))
    t = R.tail_dependence(pd.DataFrame({"A": s, "B": s, "C": -s}))
    assert t.at["A", "B"] == pytest.approx(1.0)
    assert t.at["A", "C"] == pytest.approx(0.0)


def test_correlated_groups_and_days_to_liquidate():
    c = pd.DataFrame([[1, .9, .1], [.9, 1, .2], [.1, .2, 1]], index=list("ABC"), columns=list("ABC"))
    assert R.correlated_groups(c, 0.75) == [["A", "B"]]
    d = R.days_to_liquidate(pd.Series({"A": 1000}), pd.Series({"A": 2500}))
    assert d["A"] == pytest.approx(2.0)       # 1000 / (0.2 × 2500)
