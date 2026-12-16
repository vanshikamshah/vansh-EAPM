"""Market & Macro — Stage 02: economic cycle, rates, inflation, market regime and sector outlook."""
import html
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import journey
from core import macro as MA
from core import state
from core.config import app_cfg, load_yaml
from core.themes import themes
from ui import live
from ui.components import chip, footer, kpi, page_header
from ui.theme import CYAN, INDIGO, MUTED, PINK

page_header("Market & macro", "Is the environment supportive? The market's trend and volatility, the rupee, sector "
            "momentum, the RBI's rates and the official inflation and growth numbers — and how each of your "
            "stocks reacts to them.", eyebrow="Plan · Stage 02")

mc = load_yaml("macro")
syms = ["^NSEI", mc["volatility_index"], *mc["sector_indices"]]
try:
    h = live.history(syms, years=3)
    fxh = live.fx_history(date.today() - timedelta(days=800))
except Exception as e:
    st.error(f"Market data unavailable: {e}")
    footer()
    st.stop()

reg = MA.regime(h.close["^NSEI"])
vix = MA.vix_state(h.close[mc["volatility_index"]]) if mc["volatility_index"] in h.close else {}
fx = fxh.dropna()
fx_1y = float(fx.iloc[-1] / fx[fx.index >= fx.index[-1] - pd.Timedelta(days=365)].iloc[0] - 1)
dec, label, why = MA.verdict(reg, vix, fx_1y)
journey.record("macro", {"verdict": label, "decision": dec, "above_ma": reg["above_ma"],
                         "vix": vix.get("level"), "fx_1y": fx_1y})

st.markdown(f'<div class="card kpi" style="margin-bottom:1rem"><div class="eyebrow">Is the environment supportive?</div>'
            f'<div style="display:flex;gap:.7rem;align-items:center">{chip(dec, label)}'
            f'<span style="font-weight:700">{html.escape(why[0])}</span></div>'
            + "".join(f'<div class="kpi-sub" style="margin-top:.3rem">• {html.escape(w)}</div>' for w in why[1:])
            + "</div>", unsafe_allow_html=True)

k = st.columns(4)
with k[0]:
    kpi("Nifty 50", f"{reg['level']:,.0f}", f"200-day avg {reg['ma200']:,.0f}", delta=reg["ret_6m"],
        help_text="Delta = 6-month change. Above the 200-day average is the classic sign of an uptrend.")
with k[1]:
    kpi("12-month return (₹)", f"{reg['ret_12m']:.1%}", f"{reg['off_high']:.1%} from 1-year high")
with k[2]:
    kpi("India VIX", f"{vix['level']:.1f}" if vix else "—", f"1-year median {vix['median']:.1f}" if vix else "not available",
        "Expected 30-day volatility of the Nifty. Higher = more fear.")
with k[3]:
    kpi("Rupee vs AED (1 year)", f"{'weaker' if fx_1y > 0 else 'stronger'} {abs(fx_1y):.1%}",
        f"₹{fx.iloc[-1]:.3f} per AED", "A weaker rupee shrinks AED returns from Indian shares.")

p = h.close["^NSEI"].dropna()
fig = go.Figure()
fig.add_scatter(x=p.index, y=p, name="Nifty 50", line=dict(color=INDIGO, width=2.2))
fig.add_scatter(x=p.index, y=p.rolling(200).mean(), name="200-day average", line=dict(color=PINK, width=1.6, dash="dot"))
fig.update_layout(height=320, title=dict(text="Market regime"))
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

st.markdown("### Sector outlook")
tbl = MA.sector_table(h.close, mc["sector_indices"])
if len(tbl):
    th = themes()[(state.get("investor_profile") or {}).get("theme", "all_market")]
    c1, c2 = st.columns([3, 2])
    fs = go.Figure(go.Bar(x=tbl["6 months"], y=tbl["Sector"], orientation="h",
                          marker_color=[CYAN if v >= 0 else PINK for v in tbl["6 months"]],
                          text=[f"{v:+.1%}" for v in tbl["6 months"]], textposition="outside"))
    fs.update_layout(height=340, title=dict(text="6-month sector momentum"), hovermode="y")
    fs.update_xaxes(tickformat=".0%")
    c1.plotly_chart(fs, width="stretch", config={"displayModeBar": False})
    c2.dataframe(tbl, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="percent") for c in ("3 months", "6 months", "12 months")})
    bench = th.get("benchmark")
    if bench in mc["sector_indices"]:
        row = tbl[tbl["Sector"] == mc["sector_indices"][bench]]
        if len(row):
            st.caption(f"Your theme (**{th['label']}**) tracks {mc['sector_indices'][bench]}: 6-month "
                       f"{row['6 months'].iloc[0]:+.1%}, {row['Trend'].iloc[0]}.")

from ui import macro_ui as MU  # noqa: E402

MU.official_section()

# ── how macro factors affect each stock ──────────────────────────────────────
st.markdown("### How macro factors affect your stocks")
st.markdown('<div class="page-sub" style="margin:-.2rem 0 .8rem">The same rupee, oil or interest-rate move helps some '
            'companies and hurts others. Below: what the numbers show (statistics) and why (business logic).</div>',
            unsafe_allow_html=True)
from core.universe import build_universe  # noqa: E402
from ui import screening_ui as sui  # noqa: E402

plan = state.get("portfolio_plan") or {}
_res = sui.latest()
if plan.get("weights"):
    default_syms, src_label = list(plan["weights"]), "your portfolio"
elif _res is not None and len(_res.shortlist):
    default_syms, src_label = _res.shortlist["symbol"].head(20).tolist(), "your funnel shortlist"
else:
    default_syms = ["RELIANCE", "HDFCBANK", "TCS", "INFY", "ICICIBANK", "SUNPHARMA", "HINDUNILVR", "MARUTI",
                    "LT", "TATASTEEL", "ONGC", "ASIANPAINT", "DLF", "BHARTIARTL", "NTPC"]
    src_label = "a sample of large companies"


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _uni(demo: bool) -> pd.DataFrame:
    return build_universe()


_u = _uni(state.demo_mode())
_opts = sorted(set(_u["symbol"]) | set(default_syms))
picked = st.multiselect(f"Stocks to analyse (starting with {src_label})", _opts, default=default_syms[:30],
                        max_selections=30)
if picked:
    with st.spinner("Estimating macro sensitivities…"):
        res_ = MU.sensitivity(picked)
    if res_ is None or res_[0].empty:
        st.info("Not enough price history for these stocks and macro factors yet.")
    else:
        b_, t_, r2_ = res_
        MU.heatmap(b_, t_, "Estimated move beyond the market for each macro shock")
        w_ = pd.Series(plan["weights"], dtype=float) if plan.get("weights") else None
        MU.what_if(b_, w_)
    st.markdown("#### Business exposure by industry")
    MU.exposure_table(picked, _u.set_index("symbol")["industry"])

st.caption("How this feeds the app: the macro sensitivities above also appear on each Stock Scorecard; the stress tests apply rate, inflation, oil and recession shocks by sector; the "
           "monitoring engine flags market-regime changes; and the rupee trend drives the AED currency effect.")
footer()
