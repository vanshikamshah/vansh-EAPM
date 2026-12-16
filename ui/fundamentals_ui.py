"""Fundamentals tab of the Stock Scorecard: key ratios, pros & cons, growth, and 10+ years of statements
with charts — Screener.in first, Yahoo as backup. Amounts follow the display currency; each period is
converted at that period's own exchange rate (historical amounts at historical rates)."""
from __future__ import annotations

import html
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import currency as C
from core import screener as SC
from core import state
from ui.theme import BURGUNDY, CHAMPAGNE, EMERALD, INK_SOFT, MUTED, NAVY, OLIVE, SAPPHIRE, SKY

# Approximate calendar-year average INR per AED (RBI reference USD/INR ÷ 3.6725); used only for
# periods older than the exchange-rate history the app has loaded.
_FX_YEAR = {2010: 12.40, 2011: 12.70, 2012: 14.55, 2013: 15.96, 2014: 16.62, 2015: 17.47, 2016: 18.30,
            2017: 17.73, 2018: 18.62, 2019: 19.17, 2020: 20.17, 2021: 20.12, 2022: 21.40, 2023: 22.49,
            2024: 22.79, 2025: 23.82}


@st.cache_data(ttl=3600, show_spinner=False)
def _get(sym: str, demo: bool, nonce: int = 0) -> dict:
    return SC.get(sym, force=nonce > 0)


def data(sym: str) -> dict:
    return _get(sym, state.demo_mode(), state.get(f"fund_refresh_{sym}") or 0)


def _period_date(col: str) -> pd.Timestamp:
    try:
        return pd.Timestamp(pd.to_datetime(col, format="%b %Y")) + pd.offsets.MonthEnd(0)
    except Exception:
        return pd.Timestamp(date.today())


def _fx_for(cols: list[str]) -> dict[str, float]:
    from ui import live

    out = {}
    try:
        fxh = live.fx_history(date(2012, 1, 1)).dropna()
    except Exception:
        fxh = pd.Series(dtype=float)
    now = C.live_fx()
    for c in cols:
        d = _period_date(c)
        if c == "TTM" or d >= pd.Timestamp(date.today()) - pd.Timedelta(days=5):
            out[c] = now
        elif len(fxh) and d >= fxh.index[0]:
            out[c] = float(fxh.loc[:d].iloc[-1])
        else:
            out[c] = _FX_YEAR.get(d.year, _FX_YEAR[min(_FX_YEAR)] if d.year < min(_FX_YEAR) else now)
    return out


def _is_money(label: str, table: str) -> bool:
    l_ = label.lower()
    if table in ("shareholding", "ratios"):
        return False
    return not any(k in l_ for k in ("%", "growth", "days", "cycle", "no. of", "cfo/ebitda"))


def convert(df: pd.DataFrame, table: str) -> tuple[pd.DataFrame, str]:
    """₹ crore → display currency (AED million at each period's rate). Returns (frame, unit text)."""
    if df.empty or C.is_inr():
        return df, "₹ crore (per-share lines in ₹)"
    fx = _fx_for(list(df.columns))
    out = df.copy()
    for r in out.index:
        if not _is_money(r, table):
            continue
        per_share = "eps" in r.lower()
        for c in out.columns:
            out.at[r, c] = df.at[r, c] / fx[c] if per_share else df.at[r, c] * 10 / fx[c]
    return out, "AED million, each period at its own exchange rate (per-share lines in AED)"


def _styled(df: pd.DataFrame, table: str):
    money = [r for r in df.index if _is_money(r, table)]
    other = [r for r in df.index if r not in money]
    dec = 1 if not C.is_inr() else 0

    def fmt_m(v):
        return "" if pd.isna(v) else f"{v:,.{dec}f}"

    def fmt_o(v):
        return "" if pd.isna(v) else f"{v:,.1f}" if abs(v) < 1e5 else f"{v:,.0f}"

    sty = df.style.format(fmt_m, subset=pd.IndexSlice[money, :]).format(fmt_o, subset=pd.IndexSlice[other, :])
    return sty.map(lambda v: "color:#C2364A" if isinstance(v, (int, float)) and v < 0 else "")


def _row(df: pd.DataFrame, *names: str) -> pd.Series | None:
    for n in names:
        if n in df.index:
            return df.loc[n]
    return None


def _bars_line(df: pd.DataFrame, bars: list[tuple[tuple[str, ...], str, str]], line: tuple[tuple[str, ...], str] | None,
               title: str, unit: str) -> go.Figure | None:
    fig = go.Figure()
    for names, label, color in bars:
        s = _row(df, *names)
        if s is not None:
            fig.add_bar(x=list(df.columns), y=s.values, name=label, marker_color=color)
    if line:
        s = _row(df, *line[0])
        if s is not None:
            fig.add_scatter(x=list(df.columns), y=s.values, name=line[1], yaxis="y2", mode="lines+markers",
                            line=dict(color=CHAMPAGNE, width=2.6), marker=dict(size=7))
            fig.update_layout(yaxis2=dict(overlaying="y", side="right", ticksuffix="%", tickformat=".0f", showgrid=False,
                                          rangemode="tozero"))
    if not fig.data:
        return None
    fig.update_layout(height=330, barmode="group", title=dict(text=title), yaxis_title=unit, bargap=.25)
    return fig


def _ratio_cards(d: dict) -> None:
    fx = C.live_fx()
    R = d.get("ratios", {})
    cards = []

    def val(name):
        r = R.get(name)
        if not r:
            return None
        v = r["values"]
        if name == "Market Cap" and v:
            return C.big(v[0] * 1e7)
        if name in ("Current Price", "Book Value", "Face Value") and v:
            return C.share_price_plain(v[0], fx)[0]
        if name == "High / Low" and len(v) == 2 and v[1] is not None:
            a, b = C.share_price_plain(v[0], fx)[0], C.share_price_plain(v[1], fx)[0]
            strip = (lambda x: x.split(".")[0]) if C.is_inr() else (lambda x: x)
            return f"{strip(a)} / {strip(b).replace('AED ', '').replace('₹', '')}"
        return r["text"]

    tips = {
        "Market Cap": "Total value of all the company's shares at today's price.",
        "Current Price": "Last traded share price.",
        "High / Low": "Highest and lowest share price over the past 52 weeks.",
        "Stock P/E": "Price ÷ earnings per share: how many years of today's profit you pay for. Compare with peers.",
        "Book Value": "Net assets (equity) per share as per the balance sheet.",
        "Dividend Yield": "Annual dividend ÷ share price.",
        "ROCE": "Return on capital employed: operating profit ÷ (equity + debt). Above ~15% is strong.",
        "ROE": "Return on equity: net profit ÷ shareholders' equity. Above ~15% is strong.",
        "Face Value": "Nominal value of one share (used for dividends declared as a % of face value).",
    }
    from ui.components import tip

    for name in ["Market Cap", "Current Price", "High / Low", "Stock P/E", "Book Value", "Dividend Yield", "ROCE",
                 "ROE", "Face Value"]:
        v = val(name)
        if v:
            cards.append(f'<div class="card kpi" style="padding:.75rem .9rem"><div class="kpi-label">{name} '
                         f'{tip(tips.get(name, ""))}</div><div class="kpi-value" style="font-size:{'.95rem' if len(str(v)) > 14 else '1.12rem'};white-space:normal">'
                         f'{html.escape(str(v))}</div></div>')
    px, bv = SC.ratio(d, "Current Price"), SC.ratio(d, "Book Value")
    if px == px and bv == bv and bv > 0:
        cards.append(f'<div class="card kpi" style="padding:.75rem .9rem"><div class="kpi-label">Price / Book '
                     f'{tip("Share price ÷ book value per share. Above 1 means the market values the company above its accounting net worth.")}'
                     f'</div><div class="kpi-value" style="font-size:1.12rem">{px / bv:.2f}×</div></div>')
    st.markdown('<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:.7rem;'
                f'margin:.4rem 0 1rem">{"".join(cards)}</div>', unsafe_allow_html=True)


def render(sym: str) -> dict:
    """Draws the company fundamentals; returns the data dict (for the checkpoint fallback)."""
    with st.spinner(f"Fetching {sym}'s financial statements…"):
        d = data(sym)
    if "error" in d:
        st.info(f"Detailed statements: {d['error']}")
        return d
    src = d.get("source", "")
    when = str(d.get("fetched_at", ""))[:16].replace("T", " ")
    c1, c2 = st.columns([5, 1.2])
    c1.markdown(f'<div class="kpi-sub" style="margin-top:.2rem">Source: <a href="{html.escape(d.get("url", ""))}" '
                f'target="_blank"><b>{html.escape(src)}</b></a> · {html.escape(d.get("basis", ""))} figures · '
                f'fetched {when} · refreshed daily'
                + (" · <i>offline snapshot</i>" if state.demo_mode() else "") + "</div>", unsafe_allow_html=True)
    if not state.demo_mode() and c2.button("↻ Refresh", key=f"fr_{sym}", help="Fetch the latest figures now"):
        state.set(f"fund_refresh_{sym}", (state.get(f"fund_refresh_{sym}") or 0) + 1)
        st.rerun()
    if d.get("warning"):
        st.caption("⚠️ " + d["warning"])

    _ratio_cards(d)

    a, b = st.columns([3, 2])
    with a:
        if d.get("about"):
            st.markdown(f'<div class="card"><div class="eyebrow">About the company'
                        f'{" · " + html.escape(d["sector"]) if d.get("sector") else ""}</div>'
                        f'<div style="font-size:.9rem;line-height:1.55">{html.escape(d["about"])}</div></div>',
                        unsafe_allow_html=True)
    with b:
        if d.get("pros") or d.get("cons"):
            pros = "".join(f"<li>{html.escape(p)}</li>" for p in d["pros"]) or "<li>—</li>"
            cons = "".join(f"<li>{html.escape(p)}</li>" for p in d["cons"]) or "<li>—</li>"
            st.markdown(f'<div class="card"><div class="eyebrow" style="color:#0E6B49">Strengths</div>'
                        f'<ul style="font-size:.86rem;margin:.2rem 0 .7rem;padding-left:1.1rem">{pros}</ul>'
                        f'<div class="eyebrow" style="color:#9C1F33">Watch-outs</div>'
                        f'<ul style="font-size:.86rem;margin:.2rem 0 .3rem;padding-left:1.1rem">{cons}</ul>'
                        f'<div class="kpi-sub" style="font-size:.72rem">Machine-generated by {html.escape(src)}.</div></div>',
                        unsafe_allow_html=True)

    if d.get("growth"):
        st.markdown("#### Compounded growth")
        gcols = st.columns(len(d["growth"]))
        for col, (title, vals) in zip(gcols, d["growth"].items()):
            rows = "".join(
                f'<tr><td style="padding:.2rem 0;color:{INK_SOFT}">{html.escape(k)}</td><td style="text-align:right;'
                f'font-weight:700;color:{"#C2364A" if v == v and v < 0 else "#0B1630"}">'
                f'{"—" if v != v else f"{v:.0f}%"}</td></tr>' for k, v in vals.items())
            col.markdown(f'<div class="card" style="padding:.8rem 1rem"><div class="eyebrow">{html.escape(title)}</div>'
                         f'<table style="width:100%;font-size:.88rem">{rows}</table></div>', unsafe_allow_html=True)
        st.caption("Growth rates are in rupees, as reported (no currency conversion).")

    st.markdown("#### Financial statements")
    T = d["tables"]
    tabs = st.tabs([SC.SECTIONS[k] for k in SC.SECTIONS])
    for tab, key in zip(tabs, SC.SECTIONS):
        with tab:
            raw = T.get(key, pd.DataFrame())
            if raw is None or raw.empty:
                st.caption(f"{SC.SECTIONS[key]} not available from {src} for this company.")
                continue
            df, unit = convert(raw, key)
            short = unit.split(",")[0]
            fig = None
            if key in ("quarters", "profit-loss"):
                fig = _bars_line(df, [(("Sales", "Revenue"), "Sales / revenue", NAVY),
                                      (("Operating Profit", "Financing Profit"), "Operating profit", SKY),
                                      (("Net Profit",), "Net profit", EMERALD)],
                                 (("OPM %", "Financing Margin %"), "Operating margin %"),
                                 "Sales, profit and margin", short)
            elif key == "balance-sheet":
                fig = go.Figure()
                eq = None
                for n in ("Equity Capital", "Reserves"):
                    if n in df.index:
                        eq = df.loc[n] if eq is None else eq + df.loc[n]
                for s, label, color in [(eq, "Shareholders' equity", NAVY), (_row(df, "Deposits"), "Deposits", SAPPHIRE),
                                        (_row(df, "Borrowings", "Borrowing"), "Borrowings (debt)", BURGUNDY),
                                        (_row(df, "Other Liabilities"), "Other liabilities", MUTED)]:
                    if s is not None:
                        fig.add_bar(x=list(df.columns), y=s.values, name=label, marker_color=color)
                fig.update_layout(height=330, barmode="stack", title=dict(text="What funds the company"), yaxis_title=short)
            elif key == "cash-flow":
                fig = _bars_line(df, [(("Cash from Operating Activity",), "Operating", EMERALD),
                                      (("Cash from Investing Activity",), "Investing", SAPPHIRE),
                                      (("Cash from Financing Activity",), "Financing", BURGUNDY)], None,
                                 "Where the cash came from and went", short)
                fcf = _row(df, "Free Cash Flow")
                if fig is not None and fcf is not None:
                    fig.add_scatter(x=list(df.columns), y=fcf.values, name="Free cash flow", mode="lines+markers",
                                    line=dict(color=CHAMPAGNE, width=2.6))
            elif key == "ratios":
                fig = go.Figure()
                for n, color in [("ROCE %", NAVY), ("ROE %", NAVY), ("Working Capital Days", CHAMPAGNE),
                                 ("Debtor Days", EMERALD), ("Cash Conversion Cycle", BURGUNDY)]:
                    if n in df.index:
                        fig.add_scatter(x=list(df.columns), y=df.loc[n].values, name=n, mode="lines+markers",
                                        line=dict(color=color, width=2.4),
                                        yaxis="y2" if "%" in n else "y")
                fig.update_layout(height=330, title=dict(text="Efficiency and returns"), yaxis_title="days",
                                  yaxis2=dict(overlaying="y", side="right", ticksuffix="%", tickformat=".0f", showgrid=False))
            elif key == "shareholding":
                fig = go.Figure()
                for n, color in [("Promoters", NAVY), ("FIIs", CHAMPAGNE), ("DIIs", EMERALD), ("Government", OLIVE),
                                 ("Public", SKY)]:
                    if n in df.index:
                        fig.add_bar(x=list(df.columns), y=df.loc[n].values, name=n, marker_color=color)
                fig.update_layout(height=330, barmode="stack", title=dict(text="Who owns the company (%)"),
                                  yaxis=dict(ticksuffix="%", range=[0, 100]))
            if fig is not None and fig.data:
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.dataframe(_styled(df, key), width="stretch")
            st.caption(f"Units: {unit if key not in ('ratios', 'shareholding') else '% and days as labelled'}. "
                       + ("FIIs = foreign institutions, DIIs = Indian mutual funds & insurers. Rising promoter or "
                          "institutional holding is usually read as a vote of confidence."
                          if key == "shareholding" else
                          "TTM = trailing twelve months." if key == "profit-loss" else ""))
    return d
