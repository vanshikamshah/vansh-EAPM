"""Risk & Validation — portfolio-level checks (Phase H) and cross-asset analysis (Phase E)."""
import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import risk as R
from core import state
from core.config import app_cfg
from core.screening import SEVERITY
from ui import portfolio_ctx as pc
from core import currency as C
from ui.components import aed, chip, footer, inr_view_note, kpi, page_header
from ui.theme import AMBER, CORR_RANGE, CORR_SCALE, CYAN, HEAT_SCALE, INDIGO, PINK, RED, VIOLET

page_header("Risk & validation", "Before you commit: how much could you lose, where the risk really comes from, "
            "and whether your holdings truly diversify.", eyebrow="Test · Phases E & H")

ctx = pc.load(extra=(state.get("custom") or {}).get("added", []))
if ctx is None:
    pc.need_plan()
    footer()
    st.stop()

inp, meta, cons, amt = ctx["inp"], ctx["meta"], ctx["cons"], ctx["amount"]
w = pc.current_weights(ctx)
w = w[w.index.isin(inp.symbols)]
w = w / w.sum()
s = R.summary(w, inp.mu, inp.cov, inp.returns, inp.beta, inp.bench_returns, ctx["rf"], ctx["fx"])
rc = s["risk_contrib"]
corr = R.corr_from_cov(inp.cov.loc[w.index, w.index])
bname = app_cfg()["benchmarks"].get(ctx["bench"], ctx["bench"])
if state.get("custom") and len(state.get("custom")["history"]) > 1:
    st.caption("Showing your customised (unsaved) weights from the Customise page.")

# ── gate verdict ─────────────────────────────────────────────────────────────
ins = R.insights(s, corr, meta["industry"], cons.max_sector_weight)
prof = state.get("investor_profile") or {}
tol = {"Under 10%": 0.10, "10–20%": 0.20, "20–35%": 0.35, "More than 35%": 0.50}.get(
    (prof.get("answers") or {}).get("loss", ""))
if tol and s["max_drawdown"] < -tol:
    ins.insert(0, ("investigate", f"Historical worst fall in AED was {s['max_drawdown']:.0%}, more than the "
                                  f"{tol:.0%} you said you could live with."))
gate = max((d for d, _ in ins), key=SEVERITY.get, default="proceed")
state.set("gate_risk", {"decision": gate, "findings": ins})
from core import journey  # noqa: E402

_top = rc["pct_risk"].idxmax()
journey.record("risk", {"decision": gate, "findings": ins, "volatility": s["volatility"], "beta": s["beta_weighted"],
                        "exp_return": s["exp_return"], "max_drawdown": s["max_drawdown"], "var95_aed": s["var95"] * amt,
                        "es95_aed": s["es95"] * amt, "dr": s["diversification_ratio"], "enb": s["enb"],
                        "avg_corr": R.avg_pairwise(corr), "effective_n": s["effective_n"], "top_risk": _top,
                        "top_risk_pct": float(rc.at[_top, "pct_risk"]), "top_risk_w": float(rc.at[_top, "weight"]),
                        "systematic_share": None, "n": s["n"]})
verdict = {"proceed": "The portfolio passes the risk checks.",
           "investigate": "Passes, with points worth reviewing below.",
           "reduce": "Some exposures break your limits — consider reducing them.",
           "reject": "Fails a hard limit."}[gate]
st.markdown(f'<div class="card kpi" style="margin-bottom:1rem"><div class="eyebrow">Portfolio validation gate</div>'
            f'<div style="display:flex;gap:.8rem;align-items:center;flex-wrap:wrap">{chip(gate)}'
            f'<span style="font-weight:700;font-size:1.05rem">{verdict}</span></div></div>', unsafe_allow_html=True)

# ── headline metrics ─────────────────────────────────────────────────────────
# Display only: in the INR view, history-based figures are measured in rupees (no currency effect).
sv = R.summary(w, inp.mu, inp.cov, inp.returns, inp.beta, inp.bench_returns, ctx["rf"], None) if C.is_inr() else s
cc = C.code()
k = st.columns(4) + st.columns(4) + st.columns(4)
items = [
    ("Expected return", f"{sv['exp_return']:.1%}", "a year (model)", "Weighted expected return Σ wᵢμᵢ."),
    ("Volatility", f"{sv['volatility']:.1%}", f"variance {sv['variance']:.4f}", "√(wᵀΣw), Ledoit–Wolf Σ."),
    ("Sharpe ratio", f"{sv['sharpe']:.2f}", f"rf {ctx['rf']:.1%}", "(E[R] − rf) / σ."),
    ("Sortino ratio", f"{sv['sortino']:.2f}", f"history, in {cc}", "Excess return per unit of downside deviation."),
    ("Beta (Σ wβ)", f"{sv['beta_weighted']:.2f}", f"regression β {sv['beta_regression']:.2f} vs {bname}",
     "Weighted average of stock betas; the regression beta uses the portfolio's own history."),
    ("Jensen's alpha", f"{sv['alpha']:.1%}", "a year, historical (in-sample)",
     "Return beyond what beta explains, measured on the same past data used to pick the stocks — so it flatters."),
    ("Max drawdown", f"{sv['max_drawdown']:.1%}", f"worst fall, in {cc}", f"Peak-to-trough fall of these weights' {cc} value."),
    ("Skew / kurtosis", f"{sv['skewness']:.2f} / {sv['excess_kurtosis']:.1f}", f"daily {cc} returns",
     "Negative skew = big falls more common; kurtosis > 0 = fat tails."),
    ("Diversification ratio", f"{sv['diversification_ratio']:.2f}", "Σwσ ÷ σp",
     "How much risk is cancelled by holding these together. 1 = none."),
    ("Concentration (HHI)", f"{sv['hhi']:.3f}", f"≈ {sv['effective_n']:.1f} equal-weight holdings",
     "Σw². Effective number of investments = 1/HHI."),
    ("Effective number of bets", f"{sv['enb']:.1f}", f"from {sv['n']} holdings",
     "Independent risk sources, from principal components (Meucci)."),
    ("Historical CAGR", f"{sv['hist_cagr_aed']:.1%}", f"vol {sv['hist_vol_aed']:.1%}, in {cc}",
     f"What these weights would have earned, in {cc}, over the lookback (in-sample)."),
]
for col, (a, b, c, d) in zip(k, items):
    with col:
        kpi(a, b, c, d)
st.caption("Historical figures (alpha, CAGR, drawdown, Sortino) apply today's weights to the past — the same past used "
           "to choose these stocks — so they look better than the future is likely to be. The walk-forward backtest "
           "(Phase 5) removes this look-ahead bias.")
inr_view_note()

# ── VaR / ES ─────────────────────────────────────────────────────────────────
st.markdown(f"### How much could you lose in a day? (on {aed(amt, 0)})")
vt = R.var_table(sv["returns_aed"], amt)
fxv = C.live_fx() if C.is_inr() else 1.0                 # display conversion of AED amounts
vt["VaR AED"] *= fxv
vt["ES AED"] *= fxv
vt = vt.rename(columns={"VaR AED": f"VaR {cc}", "ES AED": f"ES {cc}"})
st.dataframe(vt, hide_index=True, width="stretch", column_config={
    "VaR %": st.column_config.NumberColumn(format="percent"), "ES %": st.column_config.NumberColumn(format="percent"),
    f"VaR {cc}": st.column_config.NumberColumn(format=C.col_fmt(0)),
    f"ES {cc}": st.column_config.NumberColumn(format=C.col_fmt(0))})
h95 = vt.iloc[0]
st.caption(f"Read it as: on 1 trading day in 20 you'd expect to lose at least **{aed(abs(h95[f'VaR {cc}']) / fxv, 0)}**, "
           f"and on those days the average loss is **{aed(abs(h95[f'ES {cc}']) / fxv, 0)}**. "
           + ("Computed on daily returns in AED (INR moves included). " if cc == "AED" else
              "Computed on daily returns in rupees (currency moves excluded). ")
           + "Historical uses actual past days; parametric assumes a normal bell curve — the gap shows the fat tails.")

# ── capital vs risk ──────────────────────────────────────────────────────────
st.markdown("### Capital allocation vs risk allocation")
r2 = rc.sort_values("pct_risk", ascending=True)
flag = (r2["pct_risk"] > 1.5 * r2["weight"]) & (r2["pct_risk"] > 0.05)
fig = go.Figure()
fig.add_bar(y=r2.index, x=r2["weight"], name="Share of money", orientation="h", marker_color=CYAN)
fig.add_bar(y=r2.index, x=r2["pct_risk"], name="Share of risk", orientation="h",
            marker_color=[PINK if f else INDIGO for f in flag])
fig.update_layout(barmode="group", height=max(360, 26 * len(r2)), hovermode="y unified", bargap=0.25,
                  title=dict(text="Money vs risk, per holding (pink = risk ≫ money)"))
fig.update_xaxes(tickformat=".0%")
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
for sym, r in rc[(rc["pct_risk"] > 1.5 * rc["weight"]) & (rc["pct_risk"] > 0.05)].iterrows():
    st.markdown(f"{chip('investigate')} This **{r['weight']:.0%}** position in **{sym}** drives "
                f"**{r['pct_risk']:.0%}** of portfolio risk.", unsafe_allow_html=True)
with st.expander("Marginal and component contributions to risk (table)"):
    t = rc.copy()
    t["risk ÷ money"] = t["pct_risk"] / t["weight"]
    t["sector"] = meta["industry"].reindex(t.index)
    st.dataframe(t.sort_values("pct_risk", ascending=False), width="stretch", column_config={
        "weight": st.column_config.NumberColumn("Weight", format="percent"),
        "mcr": st.column_config.NumberColumn("Marginal (MCR)", format="%.3f", help="∂σp/∂wᵢ = (Σw)ᵢ/σp"),
        "ccr": st.column_config.NumberColumn("Component (CCR)", format="%.4f", help="wᵢ × MCRᵢ; sums to σp"),
        "pct_risk": st.column_config.NumberColumn("% of risk", format="percent"),
        "risk ÷ money": st.column_config.NumberColumn(format="%.2f×")})
    st.caption(f"Component contributions add up to the portfolio volatility: {rc['ccr'].sum():.2%}.")

# ── correlations ─────────────────────────────────────────────────────────────
st.markdown("### Do your holdings really diversify?")
view = st.segmented_control("Correlation view", ["All days", "Down days only", "Worst-5% days together"],
                            default="All days") or "All days"
rets = inp.returns[w.index]
if view == "All days":
    m, title = corr, "Correlation (Ledoit–Wolf), all days"
elif view == "Down days only":
    m, title = R.downside_correlation(rets, inp.bench_returns), f"Correlation on days the {bname} fell"
else:
    m, title = R.tail_dependence(rets, 0.05), "Tail co-occurrence: P(row's worst-5% day is also column's)"
order = w.sort_values(ascending=False).index
m = m.loc[order, order]
tail_view = view == "Worst-5% days together"
z = m.values.astype(float).copy()
np.fill_diagonal(z, np.nan)                       # a stock vs itself is always 1 — hide it so patterns stand out
show_vals = len(order) <= 30
hm = go.Figure(go.Heatmap(z=z, x=list(order), y=list(order), zmin=0 if tail_view else CORR_RANGE[0], zmax=1,
                          colorscale=HEAT_SCALE if tail_view else CORR_SCALE, xgap=2, ygap=2,
                          text=[["" if np.isnan(v) else f"{v:.2f}" for v in row_] for row_ in z],
                          texttemplate="%{text}" if show_vals else None,
                          textfont=dict(size=9 if len(order) > 20 else 11), hoverongaps=False,
                          hovertemplate="%{y} × %{x}: %{z:.2f}<extra></extra>",
                          colorbar=dict(thickness=12, tickvals=[0, .25, .5, .75, 1] if tail_view else [-.5, 0, .2, .4, .6, 1],
                                        ticktext=None if tail_view else ["≤ −0.5 opposite", "0 unrelated", "0.2", "0.4",
                                                                         "0.6", "+1 lock-step"])))
hm.update_layout(height=max(440, 26 * len(order)), title=dict(text=title), hovermode="closest",
                 yaxis=dict(autorange="reversed"), plot_bgcolor="#FFFFFF")
st.plotly_chart(hm, width="stretch", config={"displayModeBar": False})
st.markdown(
    '<div style="display:flex;gap:1.2rem;flex-wrap:wrap;font-size:.82rem;color:#5B6478;margin:-.4rem 0 .8rem">'
    '<span><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#14306B;vertical-align:-1px"></span>'
    ' <b>Blue</b> — move in opposite directions (best for diversifying)</span>'
    '<span><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#FAF7EF;border:1px solid #ECE6DA;vertical-align:-1px"></span>'
    ' <b>Cream</b> — little relationship (good)</span>'
    '<span><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#EBB45A;vertical-align:-1px"></span>'
    ' <b>Gold → orange</b> — tend to move together</span>'
    '<span><span style="display:inline-block;width:12px;height:12px;border-radius:3px;background:#B8283F;vertical-align:-1px"></span>'
    ' <b>Red → wine</b> — move almost in lock-step (little diversification)</span></div>', unsafe_allow_html=True)
c1, c2, c3 = st.columns(3)
with c1:
    kpi("Average correlation", f"{R.avg_pairwise(corr):.2f}", "all days")
with c2:
    kpi("…on down days", f"{R.avg_pairwise(R.downside_correlation(rets, inp.bench_returns)):.2f}",
        "correlations usually rise when markets fall", "Diversification tends to weaken exactly when you need it.")
with c3:
    td = R.tail_dependence(rets, 0.05)
    kpi("Tail co-occurrence", f"{R.avg_pairwise(td):.0%}", "avg chance two stocks share a worst-5% day",
        "With no link it would be about 5%.")

roll = R.rolling_avg_correlation(rets, 126, 5)
fr = go.Figure()
fr.add_scatter(x=roll.index, y=roll.values, name="Average pairwise correlation (6-month window)",
               line=dict(color=VIOLET, width=2.4), fill="tozeroy", fillcolor="rgba(47,93,184,0.10)")
pairs = [(a, b) for i, a in enumerate(order) for b in order[i + 1:]]
pick = st.selectbox("Add a pair's rolling correlation", ["—"] + [f"{a} × {b}" for a, b in pairs[:300]])
if pick != "—":
    a, b = pick.split(" × ")
    pr = rets[a].rolling(126).corr(rets[b]).dropna()
    fr.add_scatter(x=pr.index, y=pr.values, name=pick, line=dict(color=CYAN, width=1.8))
fr.update_layout(height=300, title=dict(text="How correlation changes over time"))
st.plotly_chart(fr, width="stretch", config={"displayModeBar": False})

# ── exposures ────────────────────────────────────────────────────────────────
st.markdown("### Exposures")
e1, e2 = st.columns(2)
sec = w.groupby(meta["industry"].reindex(w.index)).sum().sort_values()
fs = go.Figure(go.Bar(x=sec.values, y=sec.index, orientation="h",
                      marker_color=[RED if v > cons.max_sector_weight + 1e-3 else INDIGO for v in sec.values],
                      text=[f"{v:.0%}" for v in sec.values], textposition="outside"))
fs.add_vline(x=cons.max_sector_weight, line_dash="dot", line_color=RED,
             annotation_text=f"limit {cons.max_sector_weight:.0%}", annotation_position="top")
fs.update_layout(height=max(280, 30 * len(sec)), title=dict(text="Sector overlap"), hovermode="y")
fs.update_xaxes(tickformat=".0%")
e1.plotly_chart(fs, width="stretch", config={"displayModeBar": False})
fac_cols = [c for c in ctx["res"].metrics.columns if c.startswith("f_")]
if fac_cols:
    fm = ctx["res"].metrics.reindex(w.index)[fac_cols].astype(float).fillna(0.5)
    tilt = (fm.mul(w, axis=0).sum() / w.sum()) * 100
    tilt.index = [c[2:].replace("_", " ").title() for c in tilt.index]
    ff = go.Figure(go.Bar(x=tilt.values - 50, y=tilt.index, orientation="h", base=50,
                          marker_color=[PINK if v > 50 else CYAN for v in tilt.values],
                          text=[f"{v:.0f}" for v in tilt.values], textposition="outside"))
    ff.add_vline(x=50, line_color="#A8AFC0")
    ff.update_layout(height=280, title=dict(text="Factor overlap (50 = average stock)"), hovermode="y")
    ff.update_xaxes(range=[0, 100])
    e2.plotly_chart(ff, width="stretch", config={"displayModeBar": False})
fxr = ctx["fx"].dropna()
fx_1y = fxr[fxr.index >= fxr.index[-1] - pd.Timedelta(days=365)].iloc[0]
inr_move = fx_1y / fxr.iloc[-1] - 1          # value of ₹1 in AED: now vs a year ago
inr_txt = f"{'weakened' if inr_move < 0 else 'strengthened'} {abs(inr_move):.1%}"
st.markdown(f'<div class="card"><b>Currency exposure:</b> 100% of the portfolio is in Indian rupees, so its dirham value '
            f'moves with AED/INR (AED is pegged to the US dollar). A 10% fall in the rupee cuts your AED value by about '
            f'<b>{1 - 1 / 1.1:.1%}</b> — {aed(amt * (1 - 1 / 1.1), 0)} on {aed(amt, 0)} — even if share prices don\'t move. '
            f'Over the last year the rupee {inr_txt} against the dirham ({fx_1y:.2f} → {fxr.iloc[-1]:.2f} rupees per dirham).'
            f'<br><b>Geographic overlap:</b> 100% India by design — the country risk is the point of the product. '
            f'<b>Holdings overlap:</b> none possible — the portfolio holds shares directly, no funds or ETFs.'
            f'</div>', unsafe_allow_html=True)

# ── liquidity ────────────────────────────────────────────────────────────────
st.markdown("### Liquidity — how fast could you sell?")
hold = {h["symbol"]: h["shares"] for h in ctx["plan"].get("holdings", [])}
px = inp.prices.ffill().iloc[-1]
fx_now = float(fxr.iloc[-1])
shares = pd.Series({sym: hold.get(sym, np.floor(w[sym] * amt * fx_now / px[sym])) for sym in w.index})
dtl = R.days_to_liquidate(shares, ctx["medvol"].reindex(w.index), 0.20)
lq = pd.DataFrame({"Shares": shares, "Median daily volume": ctx["medvol"].reindex(w.index),
                   "Days to sell (20% of volume)": dtl}).sort_values("Days to sell (20% of volume)", ascending=False)
st.dataframe(lq, width="stretch", column_config={
    "Shares": st.column_config.NumberColumn(format="%d"),
    "Median daily volume": st.column_config.NumberColumn(format="%,.0f"),
    "Days to sell (20% of volume)": st.column_config.NumberColumn(format="%.3f")})
slow = dtl[dtl > 1]
st.caption("Everything can be sold within a day without moving the price." if slow.empty else
           f"{len(slow)} holding(s) would take more than a day to sell at 20% of normal volume: {', '.join(slow.index)}.")

# ── insights ─────────────────────────────────────────────────────────────────
st.markdown("### What this means")
for d, msg in ins:
    st.markdown(f'<div style="margin:.35rem 0">{chip(d)} {html.escape(msg)}</div>', unsafe_allow_html=True)
footer()
