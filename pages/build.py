"""Build Portfolio — nine methods compared, efficient frontier, and the AED whole-share allocation."""
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import optimise as O
from core import state
from core.allocation import allocate
from core.config import app_cfg, load_yaml
from core.profile import default_constraints
from ui import live
from ui import screening_ui as sui
from core import currency as C
from ui.components import aed, footer, kpi, page_header
from ui.theme import ACCENT, CYAN, GOLD, GRADIENT, INDIGO, INK, PINK, RED, SERIES

page_header("Build your portfolio", "The best expected return for <em>your</em> level of risk — never "
            "“minimum risk and maximum return”, because that portfolio doesn't exist.", eyebrow="Build · Phase G")

prof = state.get("investor_profile")
if not prof:
    st.info("You haven't completed your investor profile yet, so we're using sensible **Moderate** defaults. "
            "Complete your profile for a portfolio built around you.", icon="👤")
    if st.button("Complete my profile →"):
        st.switch_page("pages/profile.py")
risk = (prof or {}).get("risk_profile", "Moderate")
from core import strategy as STR  # noqa: E402

cons_d = STR.constraints(risk, (prof or {}).get("constraints"))
amount = float((prof or {}).get("amount_aed", 100000.0))

from ui import strategy_ui  # noqa: E402

strategy_ui.panel(risk, (prof or {}).get("constraints"))

# ── shortlist (run the funnel automatically if needed) ───────────────────────
settings = sui.current_settings()
res = sui.latest()
if res is None or (res.settings.theme, res.settings.profile) != (settings.theme, settings.profile):
    res = sui.cached(settings, "all")
    if res is None:
        st.caption("Screening the NSE for your theme and profile first…")
        try:
            res = sui.run(settings, "all")
        except Exception as e:
            st.error(f"Couldn't screen the market: {e}")
            footer()
            st.stop()
    state.set("funnel_result", res)
sl = res.shortlist.set_index("symbol")
if len(sl) < 5:
    st.warning("Fewer than 5 stocks passed the screen — loosen your theme or risk settings to build a portfolio.")
    footer()
    st.stop()


@st.cache_data(ttl=3600, show_spinner=False)
def compute(shortlist: pd.DataFrame, bench: str, cons_items: tuple, locked: tuple, profile: str,
            rf: float, demo: bool, as_of: str, strategy: tuple = ()):
    from core.data import get_history

    h = get_history(shortlist.index.tolist() + [bench])
    inp = O.build_inputs(h.close[[s for s in shortlist.index if s in h.close]], h.close[bench],
                         shortlist["industry"], shortlist["cap_bucket"], shortlist["market_cap"],
                         shortlist["composite"], rf)
    cons = O.Constraints.from_dict(dict(cons_items), dict(locked))
    results = O.all_methods(inp, cons, profile)
    fr = O.frontier(inp, cons)
    return inp, results, fr


rf = app_cfg()["risk_free"]["rate"]
locked = tuple(sorted((state.get("locked_weights") or {}).items()))
with st.spinner("Optimising nine ways…"):
    inp, results, fr = compute(sl, res.benchmark, tuple(sorted(cons_d.items())), locked, risk, rf,
                               state.demo_mode(), res.as_of, STR.cache_key())

rec = O.recommended(risk)
valid = {m: r for m, r in results.items() if r is not None and not m.endswith("__error")}
chosen = st.session_state.get("chosen_method", rec)
if chosen not in valid:
    chosen = rec if rec in valid else next(iter(valid))

# ── recommendation card ──────────────────────────────────────────────────────
why0 = {"Conservative": "You told us protecting capital matters most, so we pick the calmest mix on the frontier.",
       "Moderate": "You want balance, so we pick the mix with the most return per unit of risk.",
       "Aggressive": f"You can take bigger swings, so we chase the highest expected return while keeping "
                     f"volatility under {O.cfg()['vol_cap']['Aggressive']:.0%}."}[risk]
why = why0 if not STR.is_tweaked() else ("You've customised the strategy (see “Your strategy” above), so this is "
                                         f"your chosen method rather than the {risk.lower()} default.")
r0 = valid[rec]
st.markdown(f'<div class="card kpi" style="margin-bottom:1rem;background:linear-gradient(135deg,#FFFFFF 0%,#FBF6EA 100%)">'
            f'<div class="eyebrow">⭐ {"Your strategy" if STR.is_tweaked() else "Recommended for a " + risk.lower() + " investor"}</div>'
            f'<div class="page-title" style="font-size:1.55rem">{O.METHODS[rec]}</div>'
            f'<div class="page-sub">{why} {O.METHOD_BLURB[rec]}</div></div>', unsafe_allow_html=True)

labels = {m: ("⭐ " if m == rec else "") + O.METHODS[m] for m in valid}
pick = st.segmented_control("Show portfolio", list(valid), default=chosen, format_func=labels.get,
                            key=f"method_pick_{abs(hash(STR.cache_key())) % 10**8}") or chosen
st.session_state.chosen_method = pick
r = valid[pick]
if pick != rec:
    st.caption(f"You're viewing **{O.METHODS[pick]}** instead of the recommended **{O.METHODS[rec]}**. "
               "Your choice is used for the allocation below.")
if r.note:
    st.info(r.note, icon="ℹ️")

k = st.columns(3) + st.columns(3)
with k[0]:
    kpi("Expected return", f"{r.exp_return:.1%}", "a year, model estimate",
        "Blend of shrunk history and CAPM — see 'How we estimate returns' below.")
with k[1]:
    kpi("Volatility", f"{r.volatility:.1%}", "a year", "Typical yearly swing of the portfolio's value in rupees.")
with k[2]:
    kpi("Sharpe ratio", f"{r.sharpe:.2f}", f"at {rf:.1%} risk-free", "Expected excess return per unit of risk.")
with k[3]:
    kpi("Max drawdown", f"{r.max_drawdown:.1%}", "if held over the last 5 yrs",
        "Worst fall these weights would have suffered historically (in-sample).")
with k[4]:
    kpi("Beta", f"{r.beta:.2f}", f"vs {app_cfg()['benchmarks'].get(res.benchmark, res.benchmark)}",
        "Weighted average beta (Σ wᵢβᵢ).")
with k[5]:
    kpi("Holdings", f"{r.n}", f"limit {cons_d['min_stocks']}–{cons_d['max_stocks']}")

# ── comparison table ─────────────────────────────────────────────────────────
st.markdown("### Nine ways to build it")
rows = []
for m, x in valid.items():
    rows.append({"Method": labels[m], "Expected return": x.exp_return, "Volatility": x.volatility,
                 "Sharpe": x.sharpe, "Max drawdown (hist.)": x.max_drawdown, "Return (hist. CAGR)": x.hist_return,
                 "Beta": x.beta, "Holdings": x.n, "What it does": O.METHOD_BLURB[m]})
errs = [O.METHODS[m.split("__")[0]] for m in results if m.endswith("__error")]
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
    "Expected return": st.column_config.NumberColumn(format="percent"),
    "Volatility": st.column_config.NumberColumn(format="percent"),
    "Sharpe": st.column_config.NumberColumn(format="%.2f"),
    "Max drawdown (hist.)": st.column_config.NumberColumn(format="percent"),
    "Return (hist. CAGR)": st.column_config.NumberColumn(format="percent"),
    "Beta": st.column_config.NumberColumn(format="%.2f"),
    "What it does": st.column_config.TextColumn(width="large")})
st.caption("Historical columns apply today's weights to the past 5 years — in-sample, so they flatter every "
           "method; the walk-forward backtest (Phase 5) is the honest test." + (f" Failed: {', '.join(errs)}." if errs else ""))

# ── efficient frontier ───────────────────────────────────────────────────────
st.markdown("### The efficient frontier")
erp = O.cfg()["expected_returns"]["equity_risk_premium"]
sd = pd.Series(np.sqrt(np.diag(inp.cov)), index=inp.symbols)
fig = go.Figure()
fig.add_scatter(x=sd, y=inp.mu, mode="markers", name="Individual stocks", text=inp.symbols,
                marker=dict(size=8, color="#E9D3A3", line=dict(width=1, color="#C2913E")),
                hovertemplate="%{text}<br>vol %{x:.1%} · exp. return %{y:.1%}<extra></extra>")
if len(fr):
    fig.add_scatter(x=fr["volatility"], y=fr["return"], mode="lines", name="Efficient frontier (with your limits)",
                    line=dict(color=INDIGO, width=3.5, shape="spline"),
                    hovertemplate="vol %{x:.1%} · return %{y:.1%}<extra></extra>")
for i, (m, x) in enumerate(valid.items()):
    if m in (pick, rec):
        continue
    fig.add_scatter(x=[x.volatility], y=[x.exp_return], mode="markers", name=O.METHODS[m],
                    marker=dict(size=10, symbol="diamond", color=SERIES[(i + 2) % len(SERIES)]),
                    hovertemplate=f"{O.METHODS[m]}<br>vol %{{x:.1%}} · return %{{y:.1%}}<extra></extra>")
bvol = float(inp.bench_returns.std() * np.sqrt(252))
fig.add_scatter(x=[bvol], y=[rf + erp], mode="markers", name="Benchmark",
                marker=dict(size=13, symbol="square", color=GOLD),
                hovertemplate="Benchmark<br>vol %{x:.1%} · CAPM return %{y:.1%}<extra></extra>")
for m in dict.fromkeys([rec, pick]):
    x = valid[m]
    tag = "Recommended & chosen" if m == rec == pick else ("Recommended" if m == rec else "Your choice")
    fig.add_scatter(x=[x.volatility], y=[x.exp_return], mode="markers+text",
                    name=f"{tag}: {O.METHODS[m]}", text=[f"  {tag}"], textposition="middle right",
                    textfont=dict(color=INK, size=12),
                    marker=dict(size=24, symbol="star", color=PINK if m == pick else CYAN,
                                line=dict(width=1.5, color="white")))
fig.update_layout(height=600, hovermode="closest", xaxis_title="Volatility (annual)", yaxis_title="Expected return (annual)",
                  title=dict(text="Risk vs expected return", font=dict(size=15)),
                  legend=dict(orientation="h", yanchor="top", y=-0.14, x=0, xanchor="left", font=dict(size=11)),
                  margin=dict(l=10, r=10, t=50, b=10))
xs = [x.volatility for x in valid.values()] + ([fr["volatility"].min(), fr["volatility"].max()] if len(fr) else [])
x_hi = max(max(xs), float(sd.quantile(0.8)), bvol) * 1.08
x_lo = min(min(xs), bvol) * 0.85
off = int((sd > x_hi).sum())
fig.update_xaxes(tickformat=".0%", range=[x_lo, x_hi])
fig.update_yaxes(tickformat=".0%")
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
st.caption("Every point on the line is the best expected return available for that level of volatility under your "
           "weight, sector and small-cap limits. Moving right buys more return with more risk — there's always a trade-off."
           + (f" {off} very volatile stocks sit off the right edge (zoom out by double-clicking the chart)." if off else ""))

with st.expander("How we estimate returns and risk"):
    c = O.cfg()["expected_returns"]
    st.markdown(
        f"- **Risk (covariance)**: Ledoit–Wolf shrunk covariance of daily returns over {c['lookback_years']} years, ×252.\n"
        f"- **Expected return** = {1 - c['capm_weight']:.0%} × shrunk history + {c['capm_weight']:.0%} × CAPM.\n"
        f"  - Shrunk history = {1 - c['shrink_to_market']:.0%} × the stock's own past average + "
        f"{c['shrink_to_market']:.0%} × the benchmark's past average. We shrink hard because the shortlist was "
        f"*chosen* for good past returns (selection bias).\n"
        f"  - CAPM = risk-free {rf:.1%} + β × equity risk premium {erp:.1%}.\n"
        f"- **Holdings count**: solve once freely, keep the largest positions, re-solve with your minimum weight.")
    t = pd.DataFrame({"Historical (raw)": inp.mu_hist, "CAPM": inp.mu_capm, "Used (blend)": inp.mu,
                      "Beta": inp.beta}).sort_values("Used (blend)", ascending=False)
    st.dataframe(t, width="stretch", column_config={c_: st.column_config.NumberColumn(format="percent")
                                                     for c_ in ["Historical (raw)", "CAPM", "Used (blend)"]} |
                 {"Beta": st.column_config.NumberColumn(format="%.2f")})

# ── allocation in AED ────────────────────────────────────────────────────────
st.markdown(f"### Your {aed(amount, 0)} in whole shares")
try:
    q = live.quotes(list(r.weights.index))
    fxr = live.fx_rate()
    px = pd.Series({s: q[s].ltp for s in r.weights.index if s in q})
    smalls = set(sl.index[sl["cap_bucket"] == "Small"])
    alloc = allocate(r.weights, px, amount, fxr.inr_per_aed, smalls)
except Exception as e:
    st.error(f"Couldn't price the portfolio right now: {e}")
    footer()
    st.stop()

t = alloc.table.set_index("symbol")
t["sector"] = sl["industry"].reindex(t.index)
t["cap"] = sl["cap_bucket"].reindex(t.index)
t["name"] = sl["name"].reindex(t.index)
fxn = fxr.inr_per_aed
k = st.columns(4)
with k[0]:
    kpi("Invested", aed(alloc.invested_aed, inr=alloc.table["value_inr"].sum() if C.is_inr() else None),
        f"{int((alloc.table['shares'] > 0).sum())} holdings, whole shares")
with k[1]:
    kpi("Estimated buy costs", aed(alloc.total_cost_aed, inr=alloc.table["cost_inr"].sum() if C.is_inr() else None),
        "brokerage, STT, stamp, GST, PIS, slippage",
        "All Indian charges on the purchase, from config/tax_and_costs.yaml (approximate).")
with k[2]:
    kpi("FX conversion cost", aed(alloc.fx_cost_aed, fx=fxn), f"dirhams → rupees at {fxn:.3f} less bank spread")
with k[3]:
    kpi("Cash left over", aed(alloc.cash_aed, inr=alloc.cash_inr if C.is_inr() else None),
        "whole shares only — no fractions under PIS")

show = t.reset_index()[["symbol", "name", "sector", "cap", "target_weight", "weight", "shares", "price_inr",
                         "value_inr", "cost_inr"]].copy()
if not C.is_inr():                                 # display only: convert the rupee columns at today's rate
    for c_ in ("price_inr", "value_inr", "cost_inr"):
        show[c_] = show[c_] / fxn
st.dataframe(show, hide_index=True, width="stretch", column_config={
    "symbol": "Stock", "name": "Company", "sector": "Sector", "cap": "Cap",
    "target_weight": st.column_config.NumberColumn("Target", format="percent"),
    "weight": st.column_config.NumberColumn("Actual", format="percent"),
    "shares": st.column_config.NumberColumn("Shares", format="%d"),
    "price_inr": st.column_config.NumberColumn(f"Price ({C.code()})", format=C.col_fmt(2)),
    "value_inr": st.column_config.NumberColumn(f"Amount ({C.code()})", format=C.col_fmt(0)),
    "cost_inr": st.column_config.NumberColumn(f"Buy costs ({C.code()})", format=C.col_fmt(2))})

st.caption("“Actual” differs slightly from “Target” because NRIs can only buy whole shares; rounding can move a "
           "stock or sector by a fraction of a percent around its limit.")
c1, c2 = st.columns(2)
sec = t.groupby("sector")["value_aed"].sum().sort_values(ascending=False)
f1 = go.Figure(go.Pie(labels=sec.index, values=sec.values, hole=0.6, sort=False,
                      marker=dict(colors=SERIES * 4), textinfo="percent", hovertemplate="%{label}: %{percent}<extra></extra>"))
f1.update_layout(height=320, title=dict(text="By sector", font=dict(size=15)), showlegend=True,
                 legend=dict(orientation="v", x=1, xanchor="left", y=0.5))
c1.plotly_chart(f1, width="stretch", config={"displayModeBar": False})
capw = t.groupby("cap")["weight"].sum().reindex(["Large", "Mid", "Small"]).fillna(0)
f2 = go.Figure(go.Bar(x=capw.values, y=capw.index, orientation="h", marker_color=[INDIGO, CYAN, PINK],
                      text=[f"{v:.0%}" for v in capw.values], textposition="outside"))
f2.add_vline(x=cons_d["max_smallcap"], line_dash="dot", line_color=RED,
             annotation_text=f"small-cap limit {cons_d['max_smallcap']:.0%}", annotation_position="top")
f2.update_layout(height=320, title=dict(text="By company size", font=dict(size=15)), hovermode="y")
f2.update_xaxes(tickformat=".0%", range=[0, max(1.0, capw.max() * 1.2)])
c2.plotly_chart(f2, width="stretch", config={"displayModeBar": False})

if st.button("Use this portfolio as my plan", type="primary"):
    from core.plan_store import save_plan

    plan = {
        "method": pick, "method_label": O.METHODS[pick], "exp_return": r.exp_return, "volatility": r.volatility,
        "sharpe": r.sharpe, "beta": r.beta, "n": r.n, "weights": r.weights.to_dict(),
        "invested_aed": alloc.invested_aed, "cash_aed": alloc.cash_aed, "inr_per_aed": fxr.inr_per_aed,
        "created": datetime.now().isoformat(timespec="minutes"), "benchmark": res.benchmark,
        "holdings": [{"symbol": s, "sector": t.at[s, "sector"], "weight": float(t.at[s, "weight"]),
                      "shares": int(t.at[s, "shares"]), "price_inr": float(t.at[s, "price_inr"]),
                      "value_aed": float(t.at[s, "value_aed"]), "cost_aed": float(t.at[s, "cost_aed"])}
                     for s in t.index if t.at[s, "shares"] > 0],
        "risk_profile": risk, "theme": res.settings.theme, "amount_aed": amount, "locked": [], "excluded": [],
        "strategy": STR.overrides(), "constraints": cons_d}
    state.set("portfolio_plan", plan)
    state.set("custom", None)          # customisation restarts from the new plan
    save_plan(plan)
    from core import journey

    journey.record("plan", {"method": O.METHODS[pick], "n": r.n, "exp_return": r.exp_return, "volatility": r.volatility,
                            "sharpe": r.sharpe, "max_weight": float(r.weights.max()), "cash_aed": alloc.cash_aed,
                            "costs_aed": alloc.total_cost_aed + alloc.fx_cost_aed, "invested_aed": alloc.invested_aed})
    st.success("Saved as your plan. Next: customise it (Phase 4), or download your IPS with this portfolio included "
               "from the Investor Profile page.")
footer()
