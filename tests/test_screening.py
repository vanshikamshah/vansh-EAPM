"""Funnel engine tests on a synthetic market (no internet)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.screening import ScreenSettings, rate, run_funnel, worst  # noqa: E402
from core.themes import business_check, factor_checks, themes  # noqa: E402

DAYS = pd.bdate_range("2021-01-01", periods=1000)


def _px(seed, drift=0.0005, vol=0.015):
    rng = np.random.default_rng(seed)
    return 100 * np.cumprod(1 + rng.normal(drift, vol, len(DAYS)))


@pytest.fixture
def market():
    syms = {f"S{i}": ("Information Technology" if i % 2 else "Healthcare") for i in range(12)}
    close = pd.DataFrame({s: _px(i) for i, s in enumerate(syms)}, index=DAYS)
    close["SHORT"] = np.nan
    close.loc[DAYS[-200:], "SHORT"] = _px(99)[-200:]           # too little history
    close["ILLIQ"] = _px(50)                                    # fails liquidity
    close["WILD"] = _px(77, drift=0.0, vol=0.06)                # extreme volatility
    vol = pd.DataFrame(1e6, index=DAYS, columns=close.columns)
    vol["ILLIQ"] = 10
    vol["WILD"] = 1e10      # keep it liquid even if its price collapses, so Stage 5 judges it
    bench = pd.DataFrame({"^NSEI": _px(1000, 0.0004, 0.01)}, index=DAYS)
    rows = [(s, f"Company {s}", ind, "Large") for s, ind in syms.items()] + \
        [("SHORT", "Short Co", "Healthcare", "Mid"), ("ILLIQ", "Illiq Co", "Healthcare", "Small"),
         ("WILD", "Wild Co", "Healthcare", "Small"), ("NODATA", "Ghost Co", "Healthcare", "Small")]
    uni = pd.DataFrame(rows, columns=["symbol", "name", "industry", "cap_bucket"])
    uni["nri_restricted"] = uni["symbol"].eq("S3")
    return uni, close, vol, bench


def fake_fund(symbols, progress=None):
    return pd.DataFrame({"market_cap": 5e11, "roe": 0.2, "roic": 0.15, "debt_to_equity": 0.3,
                         "interest_coverage": 10.0, "current_ratio": 1.5, "cash_conversion": 1.0,
                         "operating_cf": 1e9, "net_income": 1e9, "pe": 25.0, "pb": 4.0, "fcf_yield": 0.03,
                         "revenue_growth": 0.1, "earnings_growth": 0.1, "dividend_yield": 0.01,
                         "payout_ratio": 0.3, "error": None}, index=pd.Index(symbols, name="symbol"))


def test_funnel_end_to_end(market):
    uni, close, vol, bench = market
    res = run_funnel(uni, close, vol, bench, ScreenSettings(profile="Moderate", shortlist_size=5,
                                                            max_per_industry=3), fake_fund)
    st = {s["stage"]: s for s in res.stages}
    assert st[0]["entered"] == len(uni)
    assert [s["stage"] for s in res.stages] == list(range(11))
    # counts are consistent stage to stage
    for i in range(1, 11):
        assert st[i]["entered"] == st[i - 1]["passed"]
        assert st[i]["passed"] + st[i]["rejected"] == st[i]["entered"]
    def dec(sym, stage):
        lg = res.log[(res.log["symbol"] == sym) & (res.log["stage"] == stage)]
        return worst(list(zip(lg["decision"], lg["reason"])))

    assert dec("NODATA", 1) == "reject"
    assert dec("SHORT", 1) == "reject"
    assert dec("ILLIQ", 2) == "reject"
    assert dec("S3", 3) == "reject"                                 # NRI restricted
    assert "WILD" in set(res.drops(5)["symbol"])                    # too volatile
    assert len(res.shortlist) == 5
    assert res.shortlist["industry"].value_counts().max() <= 3      # sector diversity cap
    assert res.shortlist["composite"].is_monotonic_decreasing


def test_theme_and_exclusions(market):
    uni, close, vol, bench = market
    res = run_funnel(uni, close, vol, bench, ScreenSettings(theme="healthcare", exclude_symbols=("S0",)),
                     fake_fund)
    assert set(res.shortlist["industry"]) == {"Healthcare"}
    assert "S0" not in set(res.shortlist["symbol"])


def test_rate_bands():
    rule = {"reject": -0.6, "investigate": -0.4}            # low is bad
    assert rate("max_drawdown", -0.7, rule)[0] == "reject"
    assert rate("max_drawdown", -0.55, rule)[0] == "reduce"
    assert rate("max_drawdown", -0.45, rule)[0] == "investigate"
    assert rate("max_drawdown", -0.2, rule)[0] == "proceed"
    rule = {"reject": 0.5, "investigate": 0.3}              # high is bad
    assert rate("volatility", 0.6, rule)[0] == "reject"
    assert rate("volatility", 0.32, rule)[0] == "investigate"
    assert rate("volatility", 0.1, rule)[0] == "proceed"
    assert rate("volatility", float("nan"), rule) is None
    assert worst([("proceed", ""), ("reduce", ""), ("investigate", "")]) == "reduce"


def test_shariah_rules():
    t = themes()["shariah"]
    assert business_check("HDFC Bank Ltd", "Financial Services", "Large", t)[0] == "reject"
    assert business_check("United Breweries Ltd", "Fast Moving Consumer Goods", "Mid", t)[0] == "reject"
    assert business_check("Infosys Ltd", "Information Technology", "Large", t)[0] == "proceed"
    ok = {"market_cap": 100.0, "total_debt": 10.0, "cash_and_investments": 20.0, "receivables": 30.0}
    assert all(d != "reject" for d, _ in factor_checks(ok, t, None, None))
    bad = dict(ok, total_debt=40.0)
    assert any(d == "reject" for d, _ in factor_checks(bad, t, None, None))


def test_cap_bucket_guardrail():
    t = themes()["core_large_cap"]
    assert business_check("X", "Healthcare", "Small", t)[0] == "reject"
    assert business_check("X", "Healthcare", "Large", t)[0] == "proceed"
