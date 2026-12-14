"""Home — what the app does, market pulse in AED, journey, disclaimer."""
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import currency as C
from ui import live
from ui.components import aed, footer, inr_view_note, kpi, page_header
from ui.theme import INDIGO, MUTED

page_header("", eyebrow="Welcome")

st.markdown("""
<div class="hero">
  <div class="eyebrow">For NRIs in the UAE &amp; GCC · PIS route · NRE / NRO</div>
  <h1>Invest in India's growth,<br>measured in dirhams.</h1>
  <p>The best return for <em>your</em> level of risk. We scan every stock on the NSE, keep only what
  fits your theme and passes 100+ checkpoints, then build a portfolio in whole shares from your AED
  budget — and we only suggest a trade when it's worth more than it costs, NRI tax included.</p>
</div>""", unsafe_allow_html=True)

c1, c2 = st.columns([1, 3])
if c1.button("Start my plan  →", type="primary"):
    st.switch_page("pages/profile.py")
c2.caption("Takes about 3 minutes. Simulation only — no real money moves.")

# ── market pulse ─────────────────────────────────────────────────────────────
st.markdown("### Market pulse")
WATCH = {"^NSEI": "Nifty 50", "RELIANCE": "Reliance Industries", "TCS": "Tata Consultancy",
         "HDFCBANK": "HDFC Bank"}
try:
    fxr = live.fx_rate()
    q = live.quotes(list(WATCH))
    cols = st.columns(2) + st.columns(3)   # two rows: FX + index, then the three stocks
    with cols[0]:
        kpi("AED / INR", f"₹{fxr.inr_per_aed:.3f}", f"per 1 AED · {fxr.method}",
            "How many rupees one dirham buys. A higher number means a weaker rupee: your "
            "Indian holdings are worth fewer dirhams.")
    for col, (sym, name) in zip(cols[1:], WATCH.items()):
        with col:
            qq = q.get(sym)
            if not qq:
                kpi(name, "—", "no data")
                continue
            if sym.startswith("^"):
                kpi(name, f"{qq.ltp:,.0f}", f"index · {qq.as_of:%d %b %H:%M}", delta=qq.change_pct,
                    help_text="India's 50 largest companies — the default benchmark.")
            else:
                p1, p2 = C.share_price_plain(qq.ltp, fxr.inr_per_aed)
                kpi(name, p1, f'<span style="color:#8A90AD">{p2}</span> · {qq.as_of:%d %b %H:%M}',
                    delta=qq.change_pct, help_text="Last traded price, in your display currency at today's rate.")
except Exception as e:  # never crash on data problems
    st.info(f"Market data is temporarily unavailable ({e}). Switch on *Demo data* in the sidebar.")

# ── Nifty in INR vs AED: the currency effect, visually ───────────────────────
try:
    h = live.history(["^NSEI"], years=3)
    fxh = live.fx_history(date.today() - timedelta(days=3 * 366))
    n = h.close["^NSEI"].dropna()
    f = fxh.reindex(n.index).ffill().bfill()
    df = pd.DataFrame({"inr": n / n.iloc[0] * 100, "aed": (n / f) / (n.iloc[0] / f.iloc[0]) * 100})
    fig = go.Figure()
    fig.add_scatter(x=df.index, y=df["inr"], name="Nifty 50 in ₹", line=dict(color=MUTED, width=1.6))
    fig.add_scatter(x=df.index, y=df["aed"], name="Nifty 50 in AED (what you actually earn)",
                    line=dict(color=INDIGO, width=2.6), fill="tonexty", fillcolor="rgba(236,72,153,0.10)")
    gap = df["aed"].iloc[-1] - df["inr"].iloc[-1]
    fig.update_layout(height=340, title=dict(text="3 years of Nifty 50 · growth of 100", font=dict(size=15)),
                      yaxis_title=None)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    st.caption(f"The gap between the lines is the **currency effect**: over 3 years the rupee's move against "
               f"the dirham changed your return by **{gap:+.1f} points**. The app splits every holding's P&L "
               f"into this price effect and currency effect.")
except Exception as e:
    st.caption(f"Chart unavailable: {e}")

# ── journey ──────────────────────────────────────────────────────────────────
st.markdown("### How it works")
steps = [
    ("Tell us about you", "Goal, horizon, risk appetite, AED amount and theme → your Investment Policy Statement."),
    ("We scan the whole NSE", "~2,600 NSE stocks pass through a 10-stage funnel of the course checkpoints."),
    ("Build & tailor", "An optimised portfolio for your risk profile. Swap, lock or exclude any stock."),
    ("Stress-test it", "2008, COVID, rupee falls, Monte Carlo — see the worst case in AED."),
    ("Own & monitor", "Live P&L in AED, split into price and currency. Trades only when worth the cost."),
]
cols = st.columns(len(steps))
for i, (col, (t, d)) in enumerate(zip(cols, steps), 1):
    col.markdown(f'<div class="card"><div class="step"><div class="step-n">{i}</div><div>'
                 f'<div class="step-t">{t}</div><div class="step-d">{d}</div></div></div></div>',
                 unsafe_allow_html=True)

st.markdown("### Your portfolio")
from core import paper  # noqa: E402
from core.portfolio_store import Store  # noqa: E402

_st = Store()
if _st.exists():
    try:
        held = list(_st.positions().index)
        q = live.quotes(held)
        v = paper.valuation(_st, pd.Series({s: q[s].ltp for s in held if s in q}), live.fx_rate().inr_per_aed)
        k = st.columns(4)
        I = v["inr"]
        with k[0]:
            kpi("Paper portfolio", aed(v["total_aed"], 0, inr=I["total"]), f"{len(held)} holdings + cash")
        with k[1]:
            if C.is_inr():
                kpi("Total return", aed(None, 0, inr=I["pnl"]), f"since {_st.meta().get('created')}", delta=I["return"])
            else:
                kpi("Total return", aed(v["total_pnl"], 0), f"since {_st.meta().get('created')}", delta=v["total_return"])
        if C.is_inr():
            with k[2]:
                kpi("Unrealised P&L", aed(None, 0, inr=I["unrealised"]), "share prices, in rupees")
            with k[3]:
                kpi("Costs & TDS paid", aed(None, 0, inr=I["costs"] + I["taxes"]), "at transaction-date values")
        else:
            with k[2]:
                kpi("Stock-price effect", aed(v["price_effect"], 0), "share prices")
            with k[3]:
                kpi("Currency effect", aed(v["fx_effect"], 0), "rupee vs dirham")
        inr_view_note()
        if st.button("Open My Portfolio →"):
            st.switch_page("pages/portfolio.py")
    except Exception as e:
        st.caption(f"Portfolio snapshot unavailable right now ({e}).")
else:
    st.markdown('<div class="soon">No paper portfolio yet. Once you build one, its value in AED, today\'s '
                'change and the price-vs-currency split will appear here.</div>', unsafe_allow_html=True)

footer()
