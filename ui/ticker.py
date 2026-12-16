"""Scrolling stock ticker across the top of every page (like a TV business-channel ticker).

Shows the main indices, the dirham-rupee rate, then every stock the investor is working with
(portfolio holdings, plan and funnel shortlist) followed by the Nifty 100. During NSE market hours
it refreshes itself every 90 seconds without reloading the page; outside market hours it shows the
last close. Prices come from the same source as the rest of the app (broker → Yahoo → demo), so the
data badge stays truthful. Hovering pauses the scroll.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from core import currency as C
from core import state
from core.config import ROOT
from core.market_clock import is_market_open

INDICES = {"^NSEI": "NIFTY 50", "^BSESN": "SENSEX", "^NSEBANK": "BANK NIFTY", "^INDIAVIX": "INDIA VIX"}
REFRESH_SECONDS = 90
MAX_STOCKS = 140


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _nifty100() -> list[str]:
    try:
        return pd.read_csv(ROOT / "data" / "index_lists" / "nifty100.csv")["Symbol"].dropna().tolist()
    except Exception:
        return []


def _app_symbols() -> list[str]:
    """Stocks the investor is working with first, then the Nifty 100."""
    syms: list[str] = []
    try:
        from core.portfolio_store import Store

        s = Store()
        if s.exists():
            syms += list(s.positions().index)
    except Exception:
        pass
    plan = state.get("portfolio_plan") or {}
    syms += list((plan.get("weights") or {}).keys())
    try:
        from ui import screening_ui as sui

        res = sui.latest()
        if res is not None and len(res.shortlist):
            syms += res.shortlist["symbol"].tolist()
    except Exception:
        pass
    syms += _nifty100()
    return list(dict.fromkeys(s for s in syms if s))[:MAX_STOCKS]


def _items_html() -> str:
    from ui import live

    stocks = _app_symbols()
    try:
        q = live.quotes(list(INDICES) + stocks)
    except Exception:
        return ""
    try:
        fx = live.fx_rate().inr_per_aed
    except Exception:
        fx = None
    parts = []

    def item(sym: str, price: str, chg: float | None, other: str = "") -> str:
        cls, arrow = ("u", "▲") if (chg or 0) >= 0 else ("d", "▼")
        c = f'<span class="{cls}">{arrow} {abs(chg) * 100:.2f}%</span>' if chg is not None else ""
        o = f'<span class="o">{html.escape(other)}</span>' if other else ""
        return f'<span class="ticker-item"><span class="s">{html.escape(sym)}</span>' \
               f'<span class="p">{html.escape(price)}</span>{o}{c}</span>'

    for sym, name in INDICES.items():
        qq = q.get(sym)
        if qq:
            parts.append(item(name, f"{qq.ltp:,.2f}", qq.change_pct))
    if fx:
        parts.append(item("AED/INR", f"₹{fx:.3f}", None))
    for sym in stocks:
        qq = q.get(sym)
        if not qq or not qq.ltp:
            continue
        main, other = C.share_price_plain(qq.ltp, fx)
        parts.append(item(sym, main, qq.change_pct, other))
    return "".join(parts)


def _render() -> None:
    body = _items_html()
    if not body:
        return
    n = body.count('class="ticker-item"')
    secs = max(40, int(n * 3.2))
    live_now = is_market_open()
    label = "● LIVE" if live_now and not state.demo_mode() else ("DEMO" if state.demo_mode() else "LAST CLOSE")
    st.markdown(f'<div class="ticker" title="Hover to pause"><div class="ticker-label">{label}</div>'
                f'<div class="ticker-track" style="animation-duration:{secs}s">{body}</div></div>',
                unsafe_allow_html=True)


@st.fragment(run_every=REFRESH_SECONDS)
def _live_ticker() -> None:
    _render()


@st.fragment
def _static_ticker() -> None:
    _render()


def ticker() -> None:
    """Draw the ticker; self-refreshes only while the NSE is open (and not in demo mode)."""
    if state.get("hide_ticker"):
        return
    try:
        (_live_ticker if is_market_open() and not state.demo_mode() else _static_ticker)()
    except Exception:
        pass
