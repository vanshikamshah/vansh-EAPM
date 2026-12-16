"""Display currency (AED or INR) — a VIEW setting only. It never changes any calculation or the portfolio.

Rules
- One currency per screen. The other currency appears only as small grey text next to share prices.
- Current values (market value, live prices) convert at the live AED/INR rate.
- Historical amounts (cost, invested amount, realised P&L, costs, tax) convert at the rate on the
  transaction date: callers pass the native INR amount (recorded on that date) or that date's FX.
- INR view shows risk and P&L in rupees, i.e. WITHOUT the currency effect.

The preference lives in session state and data/prefs.json (persists across pages and sessions);
its default is the goal currency chosen during onboarding, else AED.
"""
from __future__ import annotations

import json
import re

from core import state
from core.config import ROOT

CCYS = ("AED", "INR")
PREF_FILE = ROOT / "data" / "prefs.json"
INR_NOTE = ("INR view: amounts in rupees, as an investor in India would see them — this excludes the effect of "
            "the rupee's movement against the dirham. Switch to AED to see the currency effect.")


def _prefs() -> dict:
    try:
        return json.loads(PREF_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def view() -> str:
    v = state.get("ccy_view")
    if v in CCYS:
        return v
    v = _prefs().get("ccy_view")
    if v not in CCYS:
        v = (state.get("investor_profile") or {}).get("goal_currency") or "AED"
    state.set("ccy_view", v)
    return v


def set_view(v: str) -> None:
    if v not in CCYS:
        return
    state.set("ccy_view", v)
    p = _prefs()
    p["ccy_view"] = v
    PREF_FILE.write_text(json.dumps(p), encoding="utf-8")


def is_inr() -> bool:
    return view() == "INR"


def live_fx() -> float:
    """INR per AED now (cached a few minutes by core.fx)."""
    from core.fx import live_rate

    try:
        return float(live_rate().inr_per_aed)
    except Exception:
        return 25.0


def code() -> str:
    return view()


def prefix() -> str:
    """Axis / table prefix: 'AED ' or '₹'."""
    return "₹" if is_inr() else "AED "


def col_fmt(decimals: int = 0) -> str:
    """st.column_config number format for money columns."""
    return f"{prefix()}%,.{decimals}f"


def label(text: str) -> str:
    """Swap 'AED' in a label for the view currency, e.g. 'Value (AED)' → 'Value (INR)'."""
    return text.replace("AED", "INR") if is_inr() else text


# ── number formatting ────────────────────────────────────────────────────────

def _indian(n: float, decimals: int) -> str:
    """Indian digit grouping: 12,34,56,789.00"""
    neg = n < 0
    s = f"{abs(n):.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    return ("-" if neg else "") + whole + ("." + frac if frac else "")


def fmt_aed(v: float, decimals: int = 2) -> str:
    return f"{'-' if v < 0 else ''}AED {abs(v):,.{decimals}f}"


def fmt_inr(v: float, decimals: int = 2) -> str:
    s = _indian(abs(v), decimals)
    return f"{'-' if v < 0 else ''}₹{s}"


def to_view(amount_aed: float | None = None, *, inr: float | None = None, fx: float | None = None) -> float | None:
    """Numeric value in the view currency. Give the native amount you have (AED or INR) and, for
    historical amounts, the FX rate of that date (default: live rate)."""
    if amount_aed is None and inr is None:
        return None
    if is_inr():
        return float(inr) if inr is not None else float(amount_aed) * (fx or live_fx())
    return float(amount_aed) if amount_aed is not None else float(inr) / (fx or live_fx())


def money(amount_aed: float | None = None, decimals: int = 2, *, inr: float | None = None,
          fx: float | None = None) -> str:
    """Formatted amount in the view currency (see to_view)."""
    v = to_view(amount_aed, inr=inr, fx=fx)
    if v is None or v != v:
        return "—"
    return fmt_inr(v, decimals) if is_inr() else fmt_aed(v, decimals)


def big(inr: float, fx: float | None = None) -> str:
    """Large company-level amounts (market cap, traded value, cash flows): '₹1,234 cr' or 'AED 4.9bn'."""
    if inr is None or inr != inr:
        return "—"
    if is_inr():
        return f"₹{_indian(inr / 1e7, 0)} cr"
    a = inr / (fx or live_fx())
    return f"AED {a / 1e9:,.1f}bn" if abs(a) >= 1e9 else f"AED {a / 1e6:,.1f}m"


def share_price(inr_price: float, fx: float | None = None) -> str:
    """Share price in the view currency with the OTHER currency as small grey text (the only place mixing is allowed)."""
    f = fx or live_fx()
    if is_inr():
        return f'{fmt_inr(inr_price)} <span style="color:#8C93A6;font-size:.78em">· {fmt_aed(inr_price / f)}</span>'
    return f'{fmt_aed(inr_price / f)} <span style="color:#8C93A6;font-size:.78em">· {fmt_inr(inr_price)}</span>'


def share_price_plain(inr_price: float, fx: float | None = None) -> tuple[str, str]:
    """(primary, secondary) text for places that style the secondary part themselves."""
    f = fx or live_fx()
    if is_inr():
        return fmt_inr(inr_price), fmt_aed(inr_price / f)
    return fmt_aed(inr_price / f), fmt_inr(inr_price)


# ── text localisation (amounts embedded in generated sentences) ──────────────
_AED_RE = re.compile(r"(-?)AED ([\d,]+(?:\.\d+)?)")
_INR_CR_RE = re.compile(r"₹([\d,]+(?:\.\d+)?) cr")
_INR_RE = re.compile(r"(-?)₹([\d,]+(?:\.\d+)?)(?! cr)")


def localise(text: str, fx: float | None = None) -> str:
    """Rewrite money amounts inside a sentence into the view currency (at `fx`, default live)."""
    if not text:
        return text
    f = fx or live_fx()
    if is_inr():
        return _AED_RE.sub(lambda m: fmt_inr((-1 if m.group(1) else 1) * float(m.group(2).replace(",", "")) * f, 0), text)
    text = _INR_CR_RE.sub(lambda m: big(float(m.group(1).replace(",", "")) * 1e7, f), text)
    return _INR_RE.sub(lambda m: fmt_aed((-1 if m.group(1) else 1) * float(m.group(2).replace(",", "")) / f, 0), text)
