"""Stress Tests — historical replays, hypothetical & NRI currency shocks, Monte Carlo (Phase I)."""
import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import risk as R
from core import state
from core import stress as S
from core.config import app_cfg
from ui import portfolio_ctx as pc
from core import currency as C
from ui.components import aed, chip, footer, inr_view_note, kpi, page_header
from ui.theme import AMBER, CYAN, INDIGO, MUTED, PINK, RED, VIOLET

page_header("Stress tests", "What happens to your money in a crash, a rupee slide or a rate shock — and could you live "
            "with it?", eyebrow="Test · Phase I")

ctx = pc.load(extra=(state.get("custom") or {}).get("added", []))
if ctx is None:
    pc.need_plan()
    footer()
    st.stop()

inp, meta, amt = ctx["inp"], ctx["meta"], ctx["amount"]
w = pc.current_weights(ctx)
w = w[w.index.isin(inp.symbols)]
w = w / w.sum()
summ = R.summary(w, inp.mu, inp.cov, inp.returns, inp.beta, inp.bench_returns, ctx["rf"], ctx["fx"])
er = summ["exp_return"]
bench = ctx["bench"]
bname = app_cfg()["benchmarks"].get(bench, bench)
de = pd.to_numeric(ctx["res"].fundamentals.get("debt_to_equity", pd.Series(dtype=float)), errors="coerce")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def replays(weights: tuple, sectors: tuple, bench: str, demo: bool):
    ws = pd.Series(dict(weights))
    sec = pd.Series(dict(sectors))
    out = []
    for key in S.cfg()["historical"]:
        try:
            out.append(S.historical_replay(key, ws, sec, bench))
        except Exception as e:  # missing data never breaks the page
            out.append(e)
    return out


wt = tuple(sorted(w.round(6).items()))
st_ = tuple(sorted(meta["industry"].reindex(w.index).fillna("Unclassified").items()))
with st.spinner("Replaying 2008, 2013, 2016, 2020 and 2022 with your holdings…"):
    reps = replays(wt, st_, bench, state.demo_mode())
shocks = S.all_shocks(w, inp.beta, meta["industry"].reindex(w.index), meta["cap_bucket"].reindex(w.index), inp.cov, de)

rows = []
for r in reps:
    if isinstance(r, Exception):
        continue
    rows.append({"Scenario": r.label, "Type": "Historical", "Window": f"{r.start} → {r.end}", "In ₹": r.port_inr,
                 "Rupee vs AED": r.fx_change, "In AED": r.port_aed, "AED impact": r.port_aed * amt,
                 f"{bname} (AED)": r.bench_aed, "Months to recover": S.months_to_recover(r.port_aed, er)})
for s in shocks:
    rows.append({"Scenario": s.label, "Type": s.kind, "Window": s.note, "In ₹": s.port_inr, "Rupee vs AED": s.fx_change,
                 "In AED": s.port_aed, "AED impact": s.port_aed * amt, f"{bname} (AED)": np.nan,
                 "Months to recover": S.months_to_recover(s.port_aed, er)})
tbl = pd.DataFrame(rows)
worst = tbl.loc[tbl["In AED"].idxmin()]            # AED basis — recorded for the Decision page

# ── display currency (view only; calculations above are unchanged) ──────────
INR = C.is_inr()
cc = C.code()
vcol = "In ₹" if INR else "In AED"                  # INR view: rupee outcome, i.e. without the currency effect
FXV = C.live_fx() if INR else 1.0                   # AED → view currency for current-value amounts


def V(x_view: float) -> str:
    """Format an amount that is already in the view currency."""
    return C.fmt_inr(x_view, 0) if INR else C.fmt_aed(x_view, 0)


base = amt * FXV                                    # the amount, in the view currency
tbl["Impact"] = tbl[vcol] * base
tbl["Recover (view)"] = [S.months_to_recover(v, er) for v in tbl[vcol]]
dw = tbl.loc[tbl[vcol].idxmin()]                    # worst scenario as seen in this view

# ── worst case & survival prompt ─────────────────────────────────────────────
k = st.columns(4)
with k[0]:
    kpi("Worst scenario", V(dw["Impact"]), f"{dw[vcol]:.1%} · {dw['Scenario']}",
        f"The largest loss in {cc} across every scenario below.")
with k[1]:
    rec = dw["Recover (view)"]
    kpi("Time to recover", "never at this rate" if math.isinf(rec) else f"{rec:.0f} months",
        f"at {er:.1%} a year expected", "How long it would take to climb back, growing at the expected return.")
with k[2]:
    fx20 = tbl.loc[tbl["Scenario"] == "Rupee −20% vs AED", "AED impact"]
    if INR:
        kpi("Rupee −20% alone", V(0), "invisible in rupees — switch to AED to see it",
            "A currency fall doesn't change rupee values; it shrinks what they're worth in dirhams.")
    else:
        kpi("Rupee −20% alone", V(fx20.iloc[0]) if len(fx20) else "—", "even if share prices don't move",
            "The currency risk every NRI carries.")
with k[3]:
    hist = tbl[tbl["Type"] == "Historical"]
    kpi("Worst real crisis", V(hist["Impact"].min()) if len(hist) else "—",
        hist.loc[hist[vcol].idxmin(), "Scenario"] if len(hist) else "",
        "Replayed with actual prices" + ("." if INR else " and FX."))

prof = state.get("investor_profile") or {}
tol = {"Under 10%": 0.10, "10–20%": 0.20, "20–35%": 0.35, "More than 35%": 0.50}.get((prof.get("answers") or {}).get("loss", ""))
liq = float(prof.get("liquidity_aed") or 0)
msgs = []
if tol:
    beyond = dw[vcol] < -tol
    msgs.append(("investigate" if beyond else "proceed",
                 f"You said you could live with a fall of about {tol:.0%}. The worst case here is {dw[vcol]:.0%} "
                 f"({V(dw['Impact'])})." + (" That's beyond your stated comfort." if beyond else "")))
if liq:
    after = base * (1 + dw[vcol])
    need = liq * FXV
    msgs.append(("investigate" if after < need * 1.5 else "proceed",
                 f"You may need {V(need)} ({prof.get('liquidity_when', '')}). After the worst case you'd have "
                 f"about {V(after)} — {'tight' if after < need * 1.5 else 'enough cover'}."))
st.markdown(
    f'<div class="card kpi" style="margin:1rem 0"><div class="eyebrow">The question that matters</div>'
    f'<div class="page-title" style="font-size:1.4rem">Can you financially and psychologically survive these outcomes?</div>'
    f'<div class="page-sub">In the worst scenario your {V(base)} would fall to about '
    f'<b>{V(base * (1 + dw[vcol]))}</b> — a loss of <b>{V(abs(dw["Impact"]))}</b>.</div>'
    + "".join(f'<div style="margin-top:.4rem">{chip(d)} {m}</div>' for d, m in msgs) + "</div>", unsafe_allow_html=True)
inr_view_note()
ANSWERS = {"yes": "Yes — I could hold on through this", "review": "Not sure — I'd want to review",
           "no": "No — I need a safer portfolio"}
prev = state.get("stress_answer")
ans = st.radio("Your answer", list(ANSWERS), format_func=ANSWERS.get, horizontal=True,
               index=list(ANSWERS).index(prev) if prev in ANSWERS else None)
if ans:
    state.set("stress_answer", ans)
    ans = ANSWERS[ans]
    if ans.startswith("No"):
        st.info("Consider the Conservative profile (minimum-variance portfolio), a lower small-cap limit, or a smaller "
                "amount. You can change these in your profile and rebuild.", icon="🛟")
        if st.button("Revisit my profile →"):
            st.switch_page("pages/profile.py")

# ── all scenarios ────────────────────────────────────────────────────────────
st.markdown(f"### Every scenario, in {cc}")
t2 = tbl.sort_values(vcol)
fig = go.Figure(go.Bar(
    x=t2[vcol], y=t2["Scenario"], orientation="h",
    marker_color=[{"Historical": INDIGO, "Hypothetical": VIOLET, "NRI currency": PINK, "Correlation": CYAN}[t]
                  for t in t2["Type"]],
    text=[f"{v:.1%} · {V(a)}" for v, a in zip(t2[vcol], t2["Impact"])], textposition="outside",
    hovertemplate="%{y}: %{x:.1%}<extra></extra>"))
fig.update_layout(height=40 * len(t2) + 80, hovermode="closest", title=dict(text=f"Portfolio value change in {cc} "
                  "(indigo = real history · violet = hypothetical · pink = rupee · cyan = correlation)"))
fig.update_xaxes(tickformat=".0%", range=[min(-0.6, t2[vcol].min() * 1.35), max(0.1, t2[vcol].max() * 1.4)])
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
show = pd.DataFrame({"Scenario": tbl["Scenario"], "Type": tbl["Type"], "Window": tbl["Window"],
                     f"Change ({cc})": tbl[vcol], f"Impact ({cc})": tbl["Impact"]})
if not INR:
    show.insert(3, "Change in ₹ terms", tbl["In ₹"])
    show.insert(4, "Rupee vs dirham", tbl["Rupee vs AED"])
    show[f"{bname} (AED)"] = tbl[f"{bname} (AED)"]
show["Months to recover"] = tbl["Recover (view)"]
st.dataframe(show, hide_index=True, width="stretch", column_config={
    "Change in ₹ terms": st.column_config.NumberColumn(format="percent", help="Share-price effect only"),
    "Rupee vs dirham": st.column_config.NumberColumn(format="percent", help="Change in the rupee's value against the dirham"),
    f"Change ({cc})": st.column_config.NumberColumn(format="percent"),
    f"Impact ({cc})": st.column_config.NumberColumn(format=C.col_fmt(0)),
    f"{bname} (AED)": st.column_config.NumberColumn(format="percent"),
    "Months to recover": st.column_config.NumberColumn(format="%.0f"),
    "Window": st.column_config.TextColumn("Window / note", width="medium")})

# ── historical detail ────────────────────────────────────────────────────────
ok = [r for r in reps if not isinstance(r, Exception)]
if ok:
    st.markdown("### Replay a real crisis")
    pick = st.segmented_control("Crisis", [r.key for r in ok], default=ok[0].key,
                                format_func={r.key: r.label for r in ok}.get) or ok[0].key
    r = next(x for x in ok if x.key == pick)
    st.caption(f"**{r.label}** ({r.start} → {r.end}) — {r.story}")
    c1, c2 = st.columns([3, 2])
    path = (r.path_inr if INR and getattr(r, "path_inr", None) is not None else r.path)
    fp = go.Figure()
    fp.add_scatter(x=path.index, y=path * base, name=f"Your portfolio ({cc})", line=dict(color=INDIGO, width=2.8),
                   fill="tozeroy", fillcolor="rgba(79,70,229,0.08)")
    if len(r.bench_path) and not INR:
        fp.add_scatter(x=r.bench_path.index, y=r.bench_path * base, name=f"{bname} (AED)", line=dict(color=MUTED, width=1.8))
    fp.update_layout(height=340, title=dict(text=f"{V(base)} through the crisis"))
    fp.update_yaxes(tickprefix=C.prefix(), tickformat=",.0f", range=[base * min(0.4, path.min() * 0.95), base * 1.08])
    c1.plotly_chart(fp, width="stretch", config={"displayModeBar": False})
    with c2:
        if INR:
            kpi("Your portfolio", f"{r.port_inr:.1%}", "in rupees, excluding the currency move")
        else:
            kpi("Your portfolio", f"{r.port_aed:.1%}", f"share prices {r.port_inr:.1%} · rupee {r.fx_change:+.1%}")
            kpi(f"{bname}", f"{r.bench_aed:.1%}", "same window, in AED")
        proxied = (r.detail["source"] != "own price").sum()
        st.caption(f"{len(r.detail) - proxied} holdings used their own prices; {proxied} weren't listed then and used a "
                   "sector-index proxy.")
    d = r.detail.copy()
    d["sector"] = meta["industry"].reindex(d.index)
    st.dataframe(d.sort_values("contribution_inr"), width="stretch", column_config={
        "weight": st.column_config.NumberColumn("Weight", format="percent"),
        "ret_inr": st.column_config.NumberColumn("Share-price return", format="percent"),
        "contribution_inr": st.column_config.NumberColumn("Contribution", format="percent"),
        "source": "Price source", "sector": "Sector"})
else:
    st.warning("Historical crisis data isn't available yet — run `python scripts/build_stress_backtest_data.py`.")

with st.expander("See how a hypothetical shock hits each holding"):
    sel = st.selectbox("Scenario", [s.label for s in shocks if s.detail is not None])
    sh = next(s for s in shocks if s.label == sel)
    dd = sh.detail.copy()
    dd["beta"] = inp.beta.reindex(dd.index)
    dd["sector"] = meta["industry"].reindex(dd.index)
    st.dataframe(dd.sort_values("contribution_inr"), width="stretch", column_config={
        "weight": st.column_config.NumberColumn("Weight", format="percent"),
        "shock_inr": st.column_config.NumberColumn("Stock shock (share price)", format="percent"),
        "contribution_inr": st.column_config.NumberColumn("Contribution", format="percent"),
        "beta": st.column_config.NumberColumn("Beta", format="%.2f")})
    st.caption("Stock shock = beta × market move + sector add-on + size add-on (config/scenarios.yaml).")

# ── Monte Carlo ──────────────────────────────────────────────────────────────
st.markdown("### Thousands of possible futures (Monte Carlo)")
hz = S.cfg()["monte_carlo"]["horizon_years"].get(prof.get("horizon", "3-5"), 5)
c1, c2, c3, c4 = st.columns(4)
years = c1.slider("Years ahead", 1, 20, int(hz))
topup_v = c2.number_input(f"Monthly top-up ({cc})", 0.0, value=float(prof.get("monthly_topup_aed") or 0.0) * FXV,
                          step=500.0 * FXV)
invested_v = base + topup_v * years * 12
target_v = c3.number_input(f"Target value ({cc})", 0.0, value=float(round(invested_v * 1.5, -3)), step=5000.0 * FXV)
method = c4.radio("Model", ["bootstrap", "normal"], format_func={"bootstrap": "Historical months (fat tails)",
                                                                   "normal": "Normal (bell curve)"}.get)
topup, target = topup_v / FXV, target_v / FXV       # AED equivalents for the recorded (AED) run
monthly = (1 + summ["returns_aed"]).resample("ME").prod() - 1
vol_aed = float(summ["returns_aed"].std() * math.sqrt(252))
mc = S.monte_carlo(amt, years, er, vol_aed, monthly, topup, target, method)      # AED — recorded
if INR:                                             # display run on rupee returns (no currency effect)
    r_inr = summ["returns_inr"]
    mcv = S.monte_carlo(base, years, er, float(r_inr.std() * math.sqrt(252)),
                        (1 + r_inr).resample("ME").prod() - 1, topup_v, target_v, method)
else:
    mcv = mc
x = list(range(mcv.months + 1))
fan = go.Figure()
fan.add_scatter(x=x, y=mcv.bands["p95"], line=dict(width=0), showlegend=False, hoverinfo="skip")
fan.add_scatter(x=x, y=mcv.bands["p5"], fill="tonexty", fillcolor="rgba(124,58,237,0.12)", line=dict(width=0),
                name="5–95% of outcomes")
fan.add_scatter(x=x, y=mcv.bands["p75"], line=dict(width=0), showlegend=False, hoverinfo="skip")
fan.add_scatter(x=x, y=mcv.bands["p25"], fill="tonexty", fillcolor="rgba(79,70,229,0.25)", line=dict(width=0),
                name="25–75%")
fan.add_scatter(x=x, y=mcv.bands["p50"], line=dict(color=INDIGO, width=3), name="Median")
fan.add_scatter(x=x, y=[base + topup_v * i for i in x], line=dict(color=MUTED, dash="dot"), name="Money put in")
fan.add_hline(y=target_v, line_dash="dash", line_color=PINK, annotation_text=f"target {V(target_v)}")
fan.update_layout(height=420, hovermode="x unified", title=dict(text=f"{S.cfg()['monte_carlo']['paths']:,} simulated "
                  f"paths of your portfolio in {cc}"), xaxis_title="Months from now")
fan.update_yaxes(tickprefix=C.prefix(), tickformat=",.0f")
st.plotly_chart(fan, width="stretch", config={"displayModeBar": False})
m = st.columns(4)
with m[0]:
    kpi("Median outcome", V(float(np.median(mcv.final))), f"after {years} years")
with m[1]:
    kpi("Bad case (1 in 20)", V(float(np.percentile(mcv.final, 5))), "5th percentile")
with m[2]:
    kpi("Chance of a loss", f"{mcv.prob_loss:.0%}", f"ending below the {V(invested_v)} you put in")
with m[3]:
    kpi("Chance of reaching target", f"{mcv.prob_target:.0%}", f"≥ {V(target_v)}")
vol_v = float((summ["returns_inr"] if INR else summ["returns_aed"]).std() * math.sqrt(252))
st.caption(f"Monthly steps. Expected return {er:.1%} a year (model); {cc} volatility {vol_v:.1%}. "
           + ("Historical months are re-centred on the model's expected return, keeping real fat tails without "
              "assuming the past's unusually strong average repeats." if method == "bootstrap" else
              f"Log-normal returns with the model's mean and the portfolio's {cc} volatility.")
           + " Illustrative only — not a forecast.")
state.set("stress_summary", {"worst_aed": float(worst["AED impact"]), "worst_pct": float(worst["In AED"]),
                             "worst_name": worst["Scenario"], "prob_loss": mc.prob_loss, "prob_target": mc.prob_target})
from core import journey  # noqa: E402

journey.record("stress", {"worst_aed": float(worst["AED impact"]), "worst_pct": float(worst["In AED"]),
                          "worst_name": worst["Scenario"], "recover_months": float(worst["Months to recover"]),
                          "inr20_aed": float(fx20.iloc[0]) if len(fx20) else None, "prob_loss": mc.prob_loss,
                          "prob_target": mc.prob_target, "median_final": float(np.median(mc.final)), "years": years,
                          "answer": state.get("stress_answer"), "tolerance": tol})
footer()
