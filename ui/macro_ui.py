"""Shared UI for official macro data and per-stock macro sensitivity (Market & Macro page, Scorecards)."""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import currency as C
from core import macro_data as MD
from core import macro_factors as MF
from core import state
from core.config import load_yaml
from ui import live
from ui.components import chip, kpi, tip
from ui.theme import BURGUNDY, CHAMPAGNE, EMERALD, NAVY, SKY

IMPACT_SCALE = [[0, "#8E1B3E"], [0.25, "#D9798F"], [0.5, "#FAF7EF"], [0.75, "#6CC3B4"], [1, "#0A6B5F"]]
EXPOSURE_COLS = [("rates", "Interest rates ↑"), ("inflation", "Inflation ↑"), ("oil", "Crude oil ↑"),
                 ("rupee", "Rupee weaker"), ("growth", "GDP growth ↑")]


# ── official data ────────────────────────────────────────────────────────────

@st.cache_data(ttl=3600, show_spinner=False)
def _rbi(demo: bool) -> dict:
    return MD.rbi_current()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _wb(key: str, demo: bool) -> pd.Series:
    return MD.worldbank(key)


def official_section() -> None:
    mc = load_yaml("macro")
    off = mc["official"]
    rbi = _rbi(state.demo_mode())
    rates = rbi.get("rates", {})
    repo = rates.get("repo", off.get("repo_rate_fallback"))
    cpi, gdp, gs = off.get("cpi_inflation") or {}, off.get("gdp_growth") or {}, off.get("gsec_10y") or {}

    st.markdown("### Rates, inflation and growth")
    when = str(rbi.get("fetched_at", ""))[:16].replace("T", " ")
    st.caption(f"Policy rates live from the Reserve Bank of India ({'fetched ' + when if when else 'saved copy'}); "
               "CPI and GDP from the latest MoSPI/NSO releases; long-run history from the World Bank.")
    k = st.columns(4)
    with k[0]:
        kpi("RBI repo rate", f"{repo:.2%}" if repo else "—", "policy rate · rbi.org.in",
            "The rate at which the RBI lends to banks overnight. It sets the cost of money for the whole economy: "
            "home loans, business loans and bond yields follow it.")
    with k[1]:
        d = (cpi["value"] - cpi["previous"]) if cpi.get("previous") is not None else None
        kpi("CPI inflation", f"{cpi['value']:.2%}" if cpi else "—",
            f"{cpi.get('period', '')} · prev {cpi['previous']:.2%}" if cpi.get("previous") is not None else cpi.get("period", ""),
            f"Year-on-year rise in consumer prices. The RBI targets {off.get('rbi_target', .04):.0%} and tolerates "
            f"{off['rbi_band'][0]:.0%}–{off['rbi_band'][1]:.0%}.")
    with k[2]:
        kpi("Real GDP growth", f"{gdp['value']:.1%}" if gdp else "—",
            f"{gdp.get('period', '')} · prev qtr {gdp['previous']:.1%}" if gdp.get("previous") is not None else gdp.get("period", ""),
            "Inflation-adjusted growth of the economy versus the same quarter last year.")
    with k[3]:
        kpi("10-year G-sec yield", f"{gs['value']:.2%}" if gs else "—", gs.get("period", ""),
            "Yield on India's benchmark 10-year government bond: the long-term risk-free rate that equity "
            "valuations are discounted against.")
    k = st.columns(4)
    with k[0]:
        real = repo - cpi["value"] if repo and cpi else None
        kpi("Real policy rate", f"{real:+.2%}" if real is not None else "—", "repo minus CPI inflation",
            "Positive = policy is tight versus inflation; negative = still loose.")
    with k[1]:
        corr = " / ".join(f"{rates[x]:.2%}" for x in ("sdf", "repo", "msf") if x in rates)
        kpi("Policy corridor", corr or "—", "SDF / repo / MSF",
            "The RBI's floor (Standing Deposit Facility), policy repo and ceiling (Marginal Standing Facility) "
            "for overnight money.")
    with k[2]:
        kpi("CRR / SLR", f"{rates['crr']:.1%} / {rates['slr']:.0%}" if "crr" in rates and "slr" in rates else "—",
            "share of deposits banks must hold", "Cash Reserve Ratio (kept with the RBI) and Statutory Liquidity "
            "Ratio (held in government bonds). Lower ratios free up money for lending.")
    with k[3]:
        aed = rbi.get("ref", {}).get("AED")
        kpi("RBI reference rate", f"₹{aed:.4f} per AED" if aed else "—",
            f"as at {rbi.get('ref_as_of', '')}" if aed else "",
            "The RBI's official daily reference rate for the dirham.")

    notes = MD.commentary(repo, cpi.get("value"), cpi.get("previous"), gdp.get("value"), gs.get("value"),
                          tuple(off.get("rbi_band", (0.02, 0.06))), off.get("rbi_target", 0.04))
    if notes:
        st.markdown('<div class="card" style="margin:.6rem 0 1rem"><div class="eyebrow">What the official numbers say</div>'
                    + "".join(f'<div style="margin:.35rem 0">{chip(dd)} <span style="font-size:.9rem">{html.escape(t)}</span></div>'
                              for dd, t in notes) + "</div>", unsafe_allow_html=True)

    cpi_h, gdp_h = _wb("cpi", state.demo_mode()), _wb("gdp", state.demo_mode())
    attrs = dict(cpi_h.attrs)
    cpi_h, gdp_h = cpi_h[cpi_h.index >= 2000], gdp_h[gdp_h.index >= 2000]
    cpi_h.attrs.update(attrs)
    if len(cpi_h) or len(gdp_h):
        fig = go.Figure()
        band = off.get("rbi_band", [0.02, 0.06])
        if len(gdp_h):
            fig.add_bar(x=gdp_h.index, y=gdp_h.values, name="Real GDP growth %",
                        marker_color=[EMERALD if v >= 0 else BURGUNDY for v in gdp_h.values], opacity=.85)
        if len(cpi_h):
            fig.add_scatter(x=cpi_h.index, y=cpi_h.values, name="CPI inflation %", mode="lines+markers",
                            line=dict(color=CHAMPAGNE, width=2.8))
        fig.add_hrect(y0=band[0] * 100, y1=band[1] * 100, fillcolor="rgba(20,48,107,.07)", line_width=0,
                      annotation_text="RBI inflation band", annotation_position="top left",
                      annotation_font=dict(size=11, color=NAVY))
        fig.update_layout(height=340, title=dict(text="India since 2000: growth and inflation (annual, %)"),
                          xaxis=dict(dtick=2),
                          yaxis=dict(ticksuffix="%"))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        src = []
        for off_k in ("cpi_inflation", "gdp_growth", "gsec_10y"):
            o = off.get(off_k) or {}
            if o.get("url"):
                src.append(f"[{o['source']}]({o['url']}) ({o.get('released', '')})")
        src.append(f"[Reserve Bank of India]({MD.RBI_URL})")
        if cpi_h.attrs.get("url"):
            src.append(f"[World Bank]({cpi_h.attrs['url']})")
        st.caption("Sources: " + " · ".join(src) + ". The latest CPI and GDP releases are provisional.")


# ── macro sensitivity ────────────────────────────────────────────────────────

@st.cache_data(ttl=3600, show_spinner=False)
def _sens(stocks: tuple[str, ...], demo: bool):
    factors = list(MF.FACTORS)
    h = live.history(list(stocks) + factors + [MF.MARKET], years=5)
    have = [s for s in stocks if s in h.close]
    fac = [f for f in factors if f in h.close and h.close[f].notna().sum() > 200]
    if not have or MF.MARKET not in h.close or not fac:
        return None
    return MF.sensitivities(h.close[have], h.close[MF.MARKET], h.close[fac])


def sensitivity(stocks: list[str]):
    return _sens(tuple(sorted(set(stocks))), state.demo_mode())


def heatmap(betas: pd.DataFrame, tstats: pd.DataFrame, title: str) -> None:
    imp = MF.standard_impacts(betas) * 100
    if imp.empty:
        return
    cols = list(imp.columns)
    labels = [MF.FACTORS[c][3] for c in cols]
    z = imp.values
    t = tstats.reindex(index=imp.index, columns=cols).values
    text = [[("" if np.isnan(v) else f"{v:+.1f}%" + ("" if abs(tt) >= 1.2 else "·")) for v, tt in zip(rz, rt)]
            for rz, rt in zip(z, t)]
    lim = float(np.nanmax(np.abs(z))) if np.isfinite(z).any() else 5
    lim = min(max(lim, 3), 15)
    fig = go.Figure(go.Heatmap(
        z=z, x=labels, y=list(imp.index), zmin=-lim, zmax=lim, colorscale=IMPACT_SCALE, xgap=3, ygap=3,
        text=text, texttemplate="%{text}", textfont=dict(size=11), customdata=t,
        hovertemplate="%{y} · %{x}<br>estimated move beyond the market: %{z:+.1f}%<br>t-stat %{customdata:.1f}<extra></extra>",
        colorbar=dict(thickness=12, ticksuffix="%", title=dict(text="move", side="right"))))
    fig.update_layout(height=max(230 if len(imp) <= 2 else 320, 30 * len(imp) + 150), title=dict(text=title), hovermode="closest",
                      yaxis=dict(autorange="reversed"), xaxis=dict(side="top"), margin=dict(t=110))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    st.caption("Each cell: how the stock has typically moved, **beyond what the Nifty explains**, when that factor moved "
               "by the shock shown (5 years of monthly data, all factors estimated together). Green = gains, "
               "burgundy = falls. A dot (·) marks a weak, statistically unreliable link (|t| < 1.2).")


def what_if(betas: pd.DataFrame, weights: pd.Series | None) -> None:
    st.markdown("#### What if…? Build your own macro scenario")
    c = st.columns(5)
    inr = c[0].slider("Rupee vs USD/AED", -10, 15, 5, format="%d%%", help="Positive = rupee weaker.") / 100
    oil = c[1].slider("Crude oil", -40, 60, 20, format="%d%%") / 100
    us = c[2].slider("US 10-yr yield (pp)", -1.5, 1.5, 0.5, 0.25)
    gold = c[3].slider("Gold", -20, 30, 0, format="%d%%") / 100
    mkt = c[4].slider("Nifty 50", -30, 30, 0, format="%d%%", help="Optional: add a general market move.") / 100
    r = MF.shock_impact(betas, {"INR=X": inr, "BZ=F": oil, "^TNX": us, "GC=F": gold}, mkt)
    in_aed = not C.is_inr()                               # AED investors also gain/lose the currency move itself
    df = pd.DataFrame({"In ₹ (share price)": r, "In AED (incl. currency)": (1 + r) / (1 + inr) - 1})
    show = df["In AED (incl. currency)"] if in_aed else df["In ₹ (share price)"]
    port = None
    if weights is not None and len(weights):
        w = weights.reindex(show.index).fillna(0)
        if w.sum() > 0:
            port = float((show * w).sum() / w.sum())
    s = show.sort_values()
    fig = go.Figure(go.Bar(x=s.values * 100, y=s.index, orientation="h",
                           marker_color=[EMERALD if v >= 0 else BURGUNDY for v in s.values],
                           text=[f"{v:+.1%}" for v in s.values], textposition="outside"))
    if port is not None:
        fig.add_vline(x=port * 100, line=dict(color=NAVY, width=2, dash="dash"),
                      annotation_text=f"Your portfolio {port:+.1%}", annotation_position="top")
    fig.update_layout(height=max(300, 24 * len(s) + 100), hovermode="y",
                      title=dict(text=f"Estimated effect on each stock ({'in AED, including the currency move' if in_aed else 'in ₹'})"),
                      xaxis=dict(ticksuffix="%"))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    if in_aed and inr:
        st.caption(f"In AED a {inr:+.0%} rupee move also changes the dirham value of every holding by about "
                   f"{1 / (1 + inr) - 1:+.1%} on top of the share-price effect — that's why exporters (who gain from a "
                   "weak rupee) are a natural hedge for Gulf NRIs.")
    st.caption("Estimates from past relationships — a guide to direction and size, not a forecast.")


def exposure_table(stocks: list[str], industries: pd.Series) -> None:
    cfg = load_yaml("macro").get("exposure", {})
    sym = {2: "▲▲", 1: "▲", 0: "·", -1: "▼", -2: "▼▼"}
    col = {2: "#0E6B49", 1: "#12855B", 0: "#A8AFC0", -1: "#C2364A", -2: "#8E1B3E"}
    rows = []
    from core import screener as SC

    for s in stocks:
        ind = industries.get(s, "")
        if not ind or ind == "Unclassified":            # use Screener's sector if we already have it saved
            ind = (SC._read_cache(s, None) or {}).get("sector", "") or ""
        ex = MF.exposure_for(ind, cfg)
        if not ex:
            continue
        cells = "".join(f'<td style="text-align:center;font-weight:800;color:{col[ex.get(k, 0)]}">{sym[ex.get(k, 0)]}</td>'
                        for k, _ in EXPOSURE_COLS)
        rows.append(f'<tr><td style="font-weight:700;padding:.4rem .5rem">{html.escape(s)}</td>'
                    f'<td style="color:#5B6478;font-size:.82rem">{html.escape(ind)}</td>{cells}'
                    f'<td style="font-size:.8rem;color:#5B6478;padding:.4rem .5rem">{html.escape(ex.get("why", ""))}</td></tr>')
    if not rows:
        st.caption("No sector information for these stocks.")
        return
    head = "".join(f'<th style="text-align:center">{lab}</th>' for _, lab in EXPOSURE_COLS)
    st.markdown('<div class="card" style="overflow-x:auto;padding:.4rem .6rem"><table style="width:100%;border-collapse:collapse;'
                f'font-size:.86rem"><tr style="font-size:.72rem;color:#C2913E;letter-spacing:.06em;text-align:left">'
                f'<th>STOCK</th><th>INDUSTRY</th>{head}<th>WHY</th></tr>'
                + "".join(rows).replace("<tr>", '<tr style="border-top:1px solid #ECE6DA">') + "</table></div>",
                unsafe_allow_html=True)
    st.caption("▲▲ strong benefit · ▲ benefit · · neutral · ▼ hurt · ▼▼ strongly hurt, when the factor in the column "
               "rises. Business logic by industry; stocks without an NSE industry label are left out.")


def stock_panel(sym: str, industry: str) -> None:
    """Single-stock macro view (Scorecards)."""
    res = sensitivity([sym])
    if res is None or sym not in res[0].index:
        st.info("Not enough overlapping history to estimate this stock's macro sensitivity.")
    else:
        b, t, r2 = res
        lines = MF.explain(sym, b.loc[sym], t.loc[sym])
        st.markdown('<div class="card"><div class="eyebrow">Measured sensitivity · 5 years of monthly returns '
                    f'{tip("Multiple regression of the stock on the Nifty and four macro factors at once. Each effect is beyond what the market explains.")}</div>'
                    + "".join(f'<div style="margin:.3rem 0;font-size:.9rem">• {html.escape(x)}</div>' for x in lines)
                    + f'<div class="kpi-sub" style="margin-top:.4rem">Market + macro factors explain {r2.loc[sym]:.0%} of '
                      f'this stock\'s monthly moves (R²).</div></div>', unsafe_allow_html=True)
        heatmap(b.loc[[sym]], t.loc[[sym]], "Estimated effect of each macro shock")
    cfg = load_yaml("macro").get("exposure", {})
    ex = MF.exposure_for(industry, cfg)
    if ex:
        st.markdown("**Business exposure** (how the industry's profits usually respond)")
        exposure_table([sym], pd.Series({sym: industry}))
