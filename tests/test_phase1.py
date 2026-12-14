"""Phase 1 tests: P&L split, formatting, market clock, read-only broker client, secrets."""
import re
import sys
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.market_clock import IST, is_market_open  # noqa: E402
from core.pnl import combine, lot_pnl  # noqa: E402
from ui.components import aed, inr_small  # noqa: E402


def test_pnl_split_adds_up_exactly():
    # 10 shares bought at ₹1,000 when 1 AED = ₹22; now ₹1,100 and 1 AED = ₹24
    p = lot_pnl(10, 1000, 22, 1100, 24)
    assert p.cost_aed == pytest.approx(10 * 1000 / 22)
    assert p.value_aed == pytest.approx(10 * 1100 / 24)
    assert p.price_effect_aed == pytest.approx(10 * 100 / 22)          # +45.45
    assert p.fx_effect_aed == pytest.approx(11000 * (1 / 24 - 1 / 22))  # rupee weaker → negative
    assert p.fx_effect_aed < 0
    assert p.price_effect_aed + p.fx_effect_aed == pytest.approx(p.total_aed)


def test_pnl_no_fx_move_means_zero_currency_effect():
    p = lot_pnl(5, 200, 25, 180, 25)
    assert p.fx_effect_aed == pytest.approx(0)
    assert p.total_aed == pytest.approx(5 * -20 / 25)


def test_combine():
    a, b = lot_pnl(1, 100, 20, 110, 20), lot_pnl(2, 50, 20, 40, 25)
    t = combine([a, b])
    assert t.total_aed == pytest.approx(a.total_aed + b.total_aed)


def test_formatting():
    from core import state
    state.set("ccy_view", "AED")              # independent of the user's saved display preference
    assert aed(12345.678) == "AED 12,345.68"
    assert aed(-5) == "-AED 5.00"
    assert inr_small(123456) == ""            # retired: amounts are never shown in two currencies at once
    from core.currency import fmt_inr
    assert fmt_inr(12345678, 0) == "₹1,23,45,678"
    assert fmt_inr(999, 0) == "₹999"


def test_market_hours():
    mon = datetime(2026, 12, 14, 10, 0, tzinfo=IST)     # Monday 10:00 IST
    assert is_market_open(mon)
    assert not is_market_open(mon.replace(hour=9, minute=0))
    assert not is_market_open(mon.replace(hour=15, minute=31))
    assert not is_market_open(datetime(2026, 12, 13, 11, 0, tzinfo=IST))  # Sunday
    assert not is_market_open(datetime(2026, 12, 25, 11, 0, tzinfo=IST))  # Christmas holiday


def test_no_order_functions_anywhere():
    """The app must be read-only: no broker order endpoints or calls in any source file."""
    pattern = re.compile(r"placeOrder|modifyOrder|cancelOrder|/order/|orderbook|gtt", re.I)
    for f in list((ROOT / "core").rglob("*.py")) + list((ROOT / "pages").rglob("*.py")) + \
            list((ROOT / "ui").rglob("*.py")) + [ROOT / "app.py"]:
        assert not pattern.search(f.read_text(encoding="utf-8")), f"order code found in {f}"


def test_env_is_gitignored():
    ignored = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in ignored and ".streamlit/secrets.toml" in ignored


def test_angel_login_without_keys_is_friendly(monkeypatch):
    for n in ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET"):
        monkeypatch.delenv(n, raising=False)
    from core.providers import angel

    ok, msg = angel.login()
    assert not ok and "not set" in msg


def test_secret_scrubbing(monkeypatch):
    monkeypatch.setenv("ANGEL_API_KEY", "SUPERSECRETKEY123")
    from core.providers import angel

    assert "SUPERSECRETKEY123" not in angel._scrub("error with key SUPERSECRETKEY123 in header")
