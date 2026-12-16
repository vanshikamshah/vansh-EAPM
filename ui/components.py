"""Reusable UI pieces: page header with status badge, KPI cards, chips, tooltips, footer."""
from __future__ import annotations

import html

import streamlit as st

from core import state
from core.market_clock import market_status_text, now_ist

DECISIONS = {
    "proceed": ("🟢", "Proceed"), "investigate": ("🟡", "Investigate"),
    "reduce": ("🟠", "Reduce"), "reject": ("🔴", "Reject"),
}


def aed(x: float | None, decimals: int = 2, *, inr: float | None = None, fx: float | None = None) -> str:
    """Money in the DISPLAY currency (AED or INR, from the top-bar toggle).

    Pass the AED amount (current values convert at the live rate), or for historical amounts the
    native INR amount via `inr=` / that date's rate via `fx=`. Name kept for backwards compatibility.
    """
    from core import currency as C

    if x is None and inr is None:
        return "—"
    return C.money(x, decimals, inr=inr, fx=fx)


def inr_small(x: float | None) -> str:
    """Deprecated: the other currency is no longer shown next to amounts (only next to share prices)."""
    return ""


def fmt_inr_plain(x: float) -> str:
    from core import currency as C

    return C.fmt_inr(x, 0)


def inr_view_note() -> None:
    """Shown on pages with P&L or risk in rupees: the INR view leaves out currency movement."""
    from core import currency as C

    if C.is_inr():
        st.caption("ℹ️ " + C.INR_NOTE)


def tip(text: str, align: str = "") -> str:
    """ⓘ icon whose explanation pops up instantly on hover (or tap on a phone). Pure CSS, no title delay."""
    if not text:
        return ""
    return (f'<span class="tip {align}" tabindex="0" aria-label="{html.escape(text)}">i'
            f'<span class="tip-box">{html.escape(text)}</span></span>')


def badge_html() -> str:
    from core.providers import angel

    s = state.data_status()
    if s and state.demo_mode() != (s["kind"] == "demo"):
        s = None                      # mode was switched; old status no longer applies
    if not s:                         # no prices loaded yet this session → show active source
        if state.demo_mode():
            kind = "demo"
        else:
            kind = "live" if angel.is_connected() else "delayed"
        label, when = state.LABELS[kind], ""
    else:
        kind, label = s["kind"], s["label"]
        when = f"updated {s['updated']:%d %b, %H:%M} IST" if s.get("updated") else ""
    return (f'<span class="badge {kind}" title="Data source for prices on this page">'
            f'<span class="dot"></span>{label}<span class="when">{when}</span></span>')


def _header_html(title: str, subtitle: str, eyebrow: str) -> str:
    left = (f'<div><div class="eyebrow">{eyebrow}</div>' if eyebrow else "<div>") + \
        (f'<h1 class="page-title">{title}</h1>' if title else "") + \
        (f'<div class="page-sub">{subtitle}</div>' if subtitle else "") + "</div>"
    return f'<div class="page-head">{left}<div>{badge_html()}</div></div>'


def page_header(title: str, subtitle: str = "", eyebrow: str = "") -> None:
    """Title block with the data-status badge on the right (on every page).

    The badge is re-drawn by footer() once the page's data has loaded, so it always
    shows the source that actually answered for this page.
    """
    from core import currency as C

    state.set("_ticker_slot", st.empty())          # filled last (footer) so the page never waits for it
    c1, c2 = st.columns([6, 1.15])
    with c1:
        slot = st.empty()
        slot.markdown(_header_html(title, subtitle, eyebrow), unsafe_allow_html=True)
    with c2:                                       # global display-currency toggle (top bar)
        key = f"ccy_toggle_{title or eyebrow}"

        def _changed(k=key):
            C.set_view(st.session_state.get(k) or C.view())

        st.segmented_control("Show amounts in", list(C.CCYS), default=C.view(), key=key, on_change=_changed,
                             help="Display only — calculations and your portfolio never change. Remembered "
                                  "across pages and sessions.")
    state.set("_page_header", {"slot": slot, "args": (title, subtitle, eyebrow)})
    alert = state.get("broker_alert")
    if alert:
        st.warning(alert, icon="🔑")
        state.set("broker_alert", None)


def kpi(label: str, value: str, sub: str = "", help_text: str = "", delta: float | None = None) -> None:
    d = ""
    if delta is not None:
        cls = "up" if delta >= 0 else "down"
        d = f' <span class="{cls}">{"▲" if delta >= 0 else "▼"} {abs(delta) * 100:.2f}%</span>'
    st.markdown(
        f'<div class="card kpi"><div class="kpi-label">{label} {tip(help_text) if help_text else ""}</div>'
        f'<div class="kpi-value"{" style=\"white-space:normal;font-size:1.05rem;line-height:1.25\"" if len(value) > 14 and not value.startswith(("AED", "₹", "-AED")) else ""}>'
        f'{value}</div><div class="kpi-sub">{sub}{d}</div></div>',
        unsafe_allow_html=True)


def chip(decision: str, text: str | None = None) -> str:
    icon, label = DECISIONS.get(decision, ("", decision.title()))
    return f'<span class="chip {decision}">{icon} {html.escape(text or label)}</span>'


EMOJI = {"proceed": "🟢 Proceed", "investigate": "🟡 Investigate", "reduce": "🟠 Reduce", "reject": "🔴 Reject"}


def flag_list(flags: list[tuple[str, str]]) -> None:
    """Render (decision, reason) pairs as chip + sentence lines."""
    if not flags:
        return
    from core import currency as C

    html_rows = "".join(f'<div style="margin:.25rem 0">{chip(d)} <span style="font-size:.9rem">'
                        f'{html.escape(C.localise(r))}</span></div>' for d, r in flags)
    st.markdown(f'<div class="card" style="margin-bottom:.8rem">{html_rows}</div>', unsafe_allow_html=True)


def metric_table(rows: list[tuple[str, object, str | None]]) -> None:
    """rows: (metric_key, value, decision or None). Shows label + ⓘ, value, chip and explanation."""
    from core import currency as C
    from core.metric_info import explain, label
    from core.metric_info import fmt as _fmt

    def fmt(k, v):                       # company-level ₹ amounts follow the display currency
        return C.localise(_fmt(k, v))

    body = []
    for key, val, dec in rows:
        c = chip(dec) if dec else '<span class="chip neutral">info</span>'
        body.append(
            f'<tr><td style="padding:.55rem .6rem;font-weight:500">{label(key)} {tip(explain(key))}</td>'
            f'<td style="padding:.55rem .6rem;text-align:right;font-weight:700;white-space:nowrap">'
            f'{fmt(key, val)}</td><td style="padding:.55rem .6rem">{c}</td>'
            f'<td style="padding:.55rem .6rem;color:#5B6478;font-size:.84rem">{html.escape(explain(key))}</td></tr>')
    st.markdown('<div class="card" style="padding:.3rem .4rem;overflow:visible"><table style="width:100%;'
                'border-collapse:collapse">' + "".join(body).replace("<tr>", '<tr style="border-bottom:1px solid #F1EDE4">')
                + "</table></div>", unsafe_allow_html=True)


def coming_soon(phase: int, what: str, bullets: list[str]) -> None:
    items = "".join(f"<li>{html.escape(b)}</li>" for b in bullets)
    st.markdown(f'<div class="soon"><div class="eyebrow">Arrives in Phase {phase}</div>'
                f'<div class="step-t">{html.escape(what)}</div>'
                f'<ul style="margin:.6rem 0 0; color:#5B6478; font-size:.92rem">{items}</ul></div>',
                unsafe_allow_html=True)


DISCLAIMER = (
    "Educational project for the Equity Analysis & Portfolio Management course, SP Jain School of "
    "Global Management. Not investment advice; not a SEBI-registered investment adviser or portfolio "
    "manager. Paper (simulated) trading only — no real orders are ever placed. Tax, NRI-limit and cost "
    "figures are simplified and must be verified before any real use. The Shariah screen is indicative "
    "and not certified. Backtests are illustrative and subject to survivorship bias."
)


def footer() -> None:
    """Disclaimer footer; also refreshes the header badge with the final data source."""
    slot = state.get("_ticker_slot")
    if slot is not None:
        from ui.ticker import ticker

        try:
            with slot.container():
                ticker()
        except Exception:
            pass
        state.set("_ticker_slot", None)
    hdr = state.get("_page_header")
    if hdr:
        try:
            hdr["slot"].markdown(_header_html(*hdr["args"]), unsafe_allow_html=True)
        except Exception:
            pass
        state.set("_page_header", None)
    st.markdown(f'<div class="disclaimer">{DISCLAIMER}<br>{market_status_text()} · '
                f'{now_ist():%d %b %Y, %H:%M} IST</div>', unsafe_allow_html=True)
