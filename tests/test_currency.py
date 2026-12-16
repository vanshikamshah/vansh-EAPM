"""Display-currency toggle: formatting, conversion rules, persistence — and that it never changes calculations."""
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import currency as C  # noqa: E402
from core import paper, state  # noqa: E402
from core.portfolio_store import Store  # noqa: E402


@pytest.fixture(autouse=True)
def prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "PREF_FILE", tmp_path / "prefs.json")
    monkeypatch.setattr(C, "live_fx", lambda: 25.0)
    state.set("ccy_view", None)
    state.set("investor_profile", None)
    yield
    state.set("ccy_view", None)


def test_default_is_aed_then_goal_currency():
    assert C.view() == "AED"
    state.set("ccy_view", None)
    state.set("investor_profile", {"goal_currency": "INR"})
    assert C.view() == "INR"


def test_choice_persists_across_sessions():
    C.set_view("INR")
    state.set("ccy_view", None)              # a new session: nothing in memory
    assert C.view() == "INR"


def test_formatting_and_indian_grouping():
    assert C.fmt_aed(-1234.5) == "-AED 1,234.50"
    assert C.fmt_inr(12345678.9, 0) == "₹1,23,45,679"
    C.set_view("INR")
    assert C.money(100.0, 0) == "₹2,500"                     # current value at the live rate
    assert C.money(100.0, 0, fx=24.0) == "₹2,400"            # historical value at its own date's rate
    assert C.money(inr=5000.0) == "₹5,000.00"                # rupee-native amount, no conversion
    C.set_view("AED")
    assert C.money(inr=5000.0, fx=20.0) == "AED 250.00"


def test_localise_sentences():
    C.set_view("INR")
    assert C.localise("Net benefit AED 1,000 after costs", 25.0) == "Net benefit ₹25,000 after costs"
    C.set_view("AED")
    assert C.localise("Median traded value ₹10 cr/day", 25.0) == "Median traded value AED 4.0m/day"
    assert C.localise("Gain ₹2,500 here", 25.0) == "Gain AED 100 here"


def test_share_price_shows_other_currency_small_grey():
    C.set_view("AED")
    s = C.share_price(2500.0, 25.0)
    assert s.startswith("AED 100.00") and "₹2,500.00" in s and "color:#8C93A6" in s


def test_toggle_never_changes_portfolio_calculations(tmp_path):
    st_ = Store(tmp_path / "p.sqlite")
    paper.fund(st_, date(2025, 1, 2), 10000, 25.0, pd.Series({"A": 0.6, "B": 0.4}),
               pd.Series({"A": 1000.0, "B": 400.0}), set(), {})
    px = pd.Series({"A": 1100.0, "B": 380.0})
    C.set_view("AED")
    a = paper.valuation(st_, px, 26.0, date(2025, 6, 1))
    C.set_view("INR")
    b = paper.valuation(st_, px, 26.0, date(2025, 6, 1))
    for k in ("total_aed", "total_pnl", "price_effect", "fx_effect", "costs_aed", "invested_aed"):
        assert a[k] == b[k]
    assert a["inr"]["invested"] == pytest.approx(10000 * 25.0)          # rupees at the deposit date's rate
    assert a["inr"]["total"] == pytest.approx(a["total_aed"] * 26.0)     # current value at the live rate
