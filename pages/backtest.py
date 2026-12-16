"""Backtest — walk-forward, no look-ahead, costs and NRI tax, measured in AED (Phase J)."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import backtest as B
from core import optimise as O
from core import state
from core import stress as S
from core.config import app_cfg
from core.pipeline import benchmark_symbols
from core.profile import default_constraints
from core import currency as C
from ui.components import aed, footer, inr_view_note, kpi, page_header
from ui.theme import AMBER, CYAN, INDIGO, MUTED, PINK, VIOLET

page_header("Backtest", "How would this approach have done if you'd started years ago — re-screening and re-optimising "
            "with only the information available at each date, paying every cost and tax?",
            eyebrow="Test · Phase J")

prof = state.get("investor_profile") or {}
plan = state.get("portfolio_plan") or {}
risk = plan.get("risk_profile") or prof.get("risk_profile", "Moderate")
theme = plan.get("theme") or prof.get("theme", "all_market")
from core import strategy as STR  # noqa: E402

cons = STR.constraints(risk, prof.get("constraints"))
amount = float(plan.get("amount_aed") or prof.get("amount_aed") or 100000)
method = plan.get("method") or O.recommended(risk)
from core.themes import themes  # noqa: E402

bench = themes()[theme].get("benchmark", "^NSEI")
bname = app_cfg()["benchmarks"].get(bench, bench)

@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _bench_start(sym: str) -> pd.Timestamp:
    try:
        close, _ = B.bt_data(benchmark_symbols())
        col = sym if sym in close and close[sym].notna().sum() > 500 else "^NSEI"
        return close[col].dropna().index.min()
    except Exception:
        return pd.Timestamp("2007-09-17")


with st.container(border=True):
    st.markdown(f"Testing **{O.METHODS.get(method, method)}** for a **{risk}** investor, theme "
                f"**{themes()[theme]['label']}**, starting with **{aed(amount, 0)}**, against the **{bname}**.")
    c1, c2, c3, c4 = st.columns(4)
    freq = c1.segmented_control("Re-optimise every", ["Q", "M"], default="Q",
                                format_func={"Q": "Quarter", "M": "Month"}.get) or "Q"
    lookback = c2.select_slider("Look-back window", [2.0, 3.0, 5.0, 7.0, 10.0], value=5.0,
                                format_func=lambda x: f"{x:.0f} years",
                                help="How many years of past prices the strategy may use at each rebalance to screen "
                                     "and optimise. Longer = steadier estimates that include more market cycles; "
                                     "shorter = reacts faster to recent conditions.")
    shortlist = c3.segmented_control("Shortlist size", [20, 40, 60], default=40) or 40
    years_ = list(range(2008, 2024))
    start_year = c4.selectbox("Start no earlier than", years_, index=years_.index(2010),
                              help="The test starts at the later of this year and (benchmark start + look-back), because "
                                   "the look-back needs price history before the first trade.")
    _b0 = _bench_start(bench)
    eff_d = max(pd.Timestamp(f"{start_year}-01-01"), _b0 + pd.DateOffset(years=int(lookback)))
    eff = eff_d.year + (1 if eff_d.month > 6 else 0)
    st.caption(f"Stock prices from January 2005; the {bname} series starts {_b0:%b %Y}. With a {lookback:.0f}-year "
               f"look-back the test starts around **{eff_d:%b %Y}**, covering "
               f"about **{(pd.Timestamp.today() - eff_d).days / 365.25:.0f} years** — including "
               + ", ".join(x for y, x in [(2008, "the 2008 crisis"), (2011, "the 2011 euro crisis"),
                                          (2013, "the 2013 taper tantrum"), (2016, "demonetisation"),
                                          (2020, "the COVID crash"), (2022, "the 2022 rate shock")] if y >= eff)
               + ". Universe: today's Nifty 500. See the disclosures at the bottom.")

cfg = dict(profile=risk, theme=theme, horizon=prof.get("horizon", "3-5"), method=method, cons=dict(cons),
           amount_aed=amount, start=f"{start_year}-01-01", rebalance=freq, lookback_years=float(lookback), band_rel=float(O.cfg()["monitoring"]["band_rel"]),
           band_abs=float(O.cfg()["monitoring"]["band_abs"]),
           shortlist=int(shortlist), rf=app_cfg()["risk_free"]["rate"])
MODES = {"rule": "Strategy (cost-aware bands)", "weekly": "Trade every week regardless of cost",
         "equal": "Equal-weight version", "buyhold": "Buy & hold the first portfolio"}


def run_bt(cfg_items: tuple, bench: str, demo: bool, prog=None):
    """Results are cached on disk (data/cache/bt_results or data/demo/bt_results) keyed by the settings, so
    re-runs and restarts are instant. Progress callbacks are safe because Streamlit's cache isn't used."""
    import hashlib
    import pickle

    from core.config import cache_dir, demo_dir

    folder = (demo_dir() if demo else cache_dir()) / "bt_results"
    folder.mkdir(parents=True, exist_ok=True)
    h = hashlib.md5(repr((cfg_items, bench, B.__doc__[:40], B.BT_START, STR.cache_key(), "v2")).encode()).hexdigest()[:16]
    f = folder / f"{h}.pkl"
    if f.exists():
        try:
            return pickle.loads(f.read_bytes())
        except Exception:
            pass
    out = _compute_bt(cfg_items, bench, prog)
    f.write_bytes(pickle.dumps(out))
    return out


def _compute_bt(cfg_items: tuple, bench: str, _prog=None):
    from core.universe import build_universe

    cfg_d = dict(cfg_items)
    cfg_d["cons"] = dict(cfg_d["cons"])
    close, vol = B.bt_data(benchmark_symbols())
    uni = build_universe().set_index("symbol")
    syms = [s for s in close.columns if s in uni.index]
    meta = uni.loc[syms, ["name", "industry", "cap_bucket", "nri_restricted"]]
    b = close[bench].dropna() if bench in close and close[bench].notna().sum() > 500 else close["^NSEI"].dropna()
    c, v = close[syms].loc[b.index.min():], vol[syms].loc[b.index.min():]
    bcfg = B.BTConfig(**cfg_d)
    targets = B.build_targets(c, v, b.reindex(c.index).ffill(), meta, bcfg, _prog)
    fx = S.fx_long(c.index.min().date(), c.index.max().date())
    smalls = set(meta.index[meta["cap_bucket"] == "Small"])
    sims = {m: B.simulate(lbl, c, fx, targets, m, bcfg, smalls) for m, lbl in MODES.items()}
    first = sims["rule"].value_aed.index[0]
    bi = b.loc[first:]
    fxb = fx.reindex(fx.index.union(bi.index)).ffill().reindex(bi.index)
    bench_aed = (bi / fxb) / (bi.iloc[0] / fxb.iloc[0]) * cfg_d["amount_aed"]
    n_names = pd.Series({t: (w[0] > 0).sum() for t, w in targets.items()})
    return sims, bench_aed, b, n_names


def items(d: dict) -> tuple:
    return tuple(sorted((k, tuple(sorted(v.items())) if isinstance(v, dict) else v) for k, v in d.items()))


key = items(cfg)
go_ = st.button("Run the backtest", type="primary")
if go_ or state.get("bt_key") == key:
    bar = st.progress(0.0, text="Loading long price history…")
    try:
        sims, bench_aed, bench_inr, n_names = run_bt(key, bench, state.demo_mode(),
                                                     lambda f, m: bar.progress(min(f, 1.0), text=m))
        state.set("bt_key", key)
    except Exception as e:
        bar.empty()
        st.error(f"The backtest couldn't run: {e}. If this is the first run, try "
                 "`python scripts/build_stress_backtest_data.py`, or switch on Demo data.")
        footer()
        st.stop()
    bar.empty()
else:
    st.info("Click **Run the backtest**. The first run re-screens the Nifty 500 and re-optimises at every rebalance "
            "date (one to three minutes for a long history); results are then saved.")
    footer()
    st.stop()

rf = cfg["rf"]
# ── record the AED results for the Decision page (calculation basis — never changes with the view) ──
_m, _wk = sims["rule"], sims["weekly"]
_v = _m.value_aed
_yrs = (_v.index[-1] - _v.index[0]).days / 365.25
_pm, _pb = B.perf(_v, rf), B.perf(bench_aed, rf)
JREC = {"cagr": _pm["CAGR"], "bench_cagr": _pb["CAGR"], "sharpe": _pm["Sharpe"], "bench_sharpe": _pb["Sharpe"],
        "max_dd": _pm["Max drawdown"], "costs": _m.costs_aed, "taxes": _m.taxes_aed, "years": _yrs,
        "weekly_gap": float(_v.iloc[-1] - _wk.value_aed.iloc[-1]), "turnover": _m.traded_aed / _v.mean() / _yrs}

# ── display currency: INR view = each day's AED value × that day's AED/INR rate (the rupee value, which
# leaves out the currency effect); costs and tax are the rupee amounts paid on each trade date. ──
INR = C.is_inr()
cc = C.code()
if INR:
    from types import SimpleNamespace

    _fx = S.fx_long(_v.index.min().date(), _v.index.max().date())

    def _to_inr(series):
        return series * _fx.reindex(_fx.index.union(series.index)).ffill().bfill().reindex(series.index)

    sims = {k_: SimpleNamespace(value_aed=_to_inr(s_.value_aed), n_trades=s_.n_trades, trades=s_.trades,
                                costs_aed=float(s_.trades["cost_inr"].sum()) if len(s_.trades) else 0.0,
                                taxes_aed=float(s_.trades["tax_inr"].sum()) if len(s_.trades) else 0.0,
                                traded_aed=float((s_.trades["shares"] * s_.trades["price_inr"]).sum())
                                if len(s_.trades) else 0.0)
            for k_, s_ in sims.items()}
    bench_aed = _to_inr(bench_aed)


def V(x: float) -> str:
    """Format an amount already in the view currency."""
    return C.fmt_inr(x, 0) if INR else C.fmt_aed(x, 0)


main = sims["rule"]
v = main.value_aed
years = (v.index[-1] - v.index[0]).days / 365.25
perf = {MODES[m]: B.perf(s.value_aed, rf) for m, s in sims.items()}
perf[f"{bname} (benchmark)"] = B.perf(bench_aed, rf)
pm, pb = perf[MODES["rule"]], perf[f"{bname} (benchmark)"]

# ── headline ─────────────────────────────────────────────────────────────────
k = st.columns(4) + st.columns(4)
with k[0]:
    kpi("Final value", V(pm["Final value (AED)"]), f"from {V(v.iloc[0])} on {v.index[0]:%b %Y}")
with k[1]:
    kpi(f"Return a year ({cc})", f"{pm['CAGR']:.1%}", f"benchmark {pb['CAGR']:.1%}", delta=pm["CAGR"] - pb["CAGR"],
        help_text=f"Compound annual growth after all costs and NRI tax, in {cc}. Delta = vs benchmark.")
with k[2]:
    kpi("Sharpe ratio", f"{pm['Sharpe']:.2f}", f"benchmark {pb['Sharpe']:.2f}")
with k[3]:
    kpi("Worst fall", f"{pm['Max drawdown']:.1%}", f"benchmark {pb['Max drawdown']:.1%}")
with k[4]:
    kpi("Trading costs paid", V(main.costs_aed), f"{main.n_trades} trades")
with k[5]:
    kpi("NRI tax (TDS) paid", V(main.taxes_aed), "STCG/LTCG on gains realised")
with k[6]:
    kpi("Turnover", f"{main.traded_aed / v.mean() / years:.0%}", "of the portfolio traded per year")
with k[7]:
    kpi("Holdings per rebalance", f"{n_names.median():.0f}", f"{len(n_names)} rebalances, {years:.1f} years")

# ── cumulative chart ─────────────────────────────────────────────────────────
st.markdown(f"### Growth of your money in {cc}, after costs and tax")
colors = {"rule": INDIGO, "weekly": PINK, "equal": CYAN, "buyhold": AMBER}
fig = go.Figure()
for m, s in sims.items():
    fig.add_scatter(x=s.value_aed.index, y=s.value_aed, name=MODES[m],
                    line=dict(color=colors[m], width=3 if m == "rule" else 1.6))
fig.add_scatter(x=bench_aed.index, y=bench_aed, name=f"{bname} ({cc})", line=dict(color=MUTED, width=1.8, dash="dot"))
fig.update_layout(height=440, title=dict(text=f"Portfolio value in {cc}"),
                  legend=dict(orientation="h", yanchor="top", y=-0.12, x=0, xanchor="left"))
fig.update_yaxes(tickprefix=C.prefix(), tickformat=",.0f")
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
inr_view_note()

tbl = pd.DataFrame(perf).T
for m, s in sims.items():
    tbl.loc[MODES[m], f"Costs ({cc})"] = s.costs_aed
    tbl.loc[MODES[m], f"Tax ({cc})"] = s.taxes_aed
    tbl.loc[MODES[m], "Trades"] = s.n_trades
    tbl.loc[MODES[m], "Turnover / yr"] = s.traded_aed / s.value_aed.mean() / years
st.dataframe(tbl, width="stretch", column_config={
    "Final value (AED)": st.column_config.NumberColumn(f"Final value ({cc})", format=C.col_fmt(0)),
    "CAGR": st.column_config.NumberColumn(format="percent"), "Volatility": st.column_config.NumberColumn(format="percent"),
    "Sharpe": st.column_config.NumberColumn(format="%.2f"), "Max drawdown": st.column_config.NumberColumn(format="percent"),
    "Calmar": st.column_config.NumberColumn(format="%.2f"), f"Costs ({cc})": st.column_config.NumberColumn(format=C.col_fmt(0)),
    f"Tax ({cc})": st.column_config.NumberColumn(format=C.col_fmt(0)), "Trades": st.column_config.NumberColumn(format="%d"),
    "Turnover / yr": st.column_config.NumberColumn(format="percent")})

wk = sims["weekly"]
saved = (wk.costs_aed + wk.taxes_aed) - (main.costs_aed + main.taxes_aed)
diff = main.value_aed.iloc[-1] - wk.value_aed.iloc[-1]
st.markdown(f'<div class="card kpi"><div class="eyebrow">The value of trading only when it\'s worth it</div>'
            f'Trading every week regardless of cost made <b>{wk.n_trades:,}</b> trades and paid '
            f'<b>{V(wk.costs_aed + wk.taxes_aed)}</b> in costs and tax — <b>{V(saved)}</b> more than the '
            f'cost-aware strategy ({main.n_trades:,} trades). It ended <b>{V(abs(diff))} '
            f'{"behind" if diff > 0 else "ahead"}</b>.</div>', unsafe_allow_html=True)

# ── drawdown & rolling Sharpe ────────────────────────────────────────────────
c1, c2 = st.columns(2)
from core import metrics as M  # noqa: E402

dd = M.drawdown_series(v)
bdd = M.drawdown_series(bench_aed)
f2 = go.Figure()
f2.add_scatter(x=dd.index, y=dd, name="Strategy", fill="tozeroy", line=dict(color=PINK, width=1.2),
               fillcolor="rgba(176,54,94,0.15)")
f2.add_scatter(x=bdd.index, y=bdd, name=bname, line=dict(color=MUTED, width=1.2))
f2.update_layout(height=300, title=dict(text=f"Drawdowns (in {cc})"))
f2.update_yaxes(tickformat=".0%")
c1.plotly_chart(f2, width="stretch", config={"displayModeBar": False})
rs, rb = B.rolling_sharpe(v, rf), B.rolling_sharpe(bench_aed, rf)
f3 = go.Figure()
f3.add_scatter(x=rs.index, y=rs, name="Strategy", line=dict(color=VIOLET, width=2))
f3.add_scatter(x=rb.index, y=rb, name=bname, line=dict(color=MUTED, width=1.4))
f3.add_hline(y=0, line_color="#E9D3A3")
f3.update_layout(height=300, title=dict(text="Rolling 1-year Sharpe ratio"))
c2.plotly_chart(f3, width="stretch", config={"displayModeBar": False})

st.markdown("### Bull vs bear markets")
reg = B.regimes(bench_inr)
rr = pd.DataFrame({name: B.regime_returns(s.value_aed, reg) for name, s in
                   [("Strategy", main), ("Equal weight", sims["equal"]), (bname, type("X", (), {"value_aed": bench_aed}))]}).T
st.dataframe(rr, width="stretch", column_config={"Bull": st.column_config.NumberColumn("Bull markets (annualised)", format="percent"),
                                                 "Bear": st.column_config.NumberColumn("Bear markets (annualised)", format="percent")})
st.caption(f"Bull = {bname} above its 200-day average; bear = below. Shows whether the strategy protects on the way down.")

# ── sensitivity ──────────────────────────────────────────────────────────────
st.markdown("### Parameter sensitivity")
st.caption("Does the result depend on one lucky setting? Re-runs the whole walk-forward with different choices.")
if st.button("Run sensitivity (6 variants, a few minutes the first time)"):
    rows = []
    bar2 = st.progress(0.0)
    variants = [(n, lb) for n in (20, 40, 60) for lb in (3.0, 5.0)]
    for i, (n, lb) in enumerate(variants):
        c2_ = dict(cfg, shortlist=n, lookback_years=lb)
        s_, b_, _, _ = run_bt(items(c2_), bench, state.demo_mode(),
                              lambda f, m: bar2.progress((i + f) / len(variants), text=f"Shortlist {n}, look-back {lb:.0f}y · {m}"))
        p_ = B.perf(s_["rule"].value_aed, rf)
        rows.append({"Shortlist": n, "Look-back": f"{lb:.0f} years", "CAGR": p_["CAGR"], "Sharpe": p_["Sharpe"],
                     "Max drawdown": p_["Max drawdown"], "Final": p_["Final value (AED)"] if not INR else float(p_["Final value (AED)"] * C.live_fx())})
    bar2.empty()
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "CAGR": st.column_config.NumberColumn(format="percent"), "Sharpe": st.column_config.NumberColumn(format="%.2f"),
        "Max drawdown": st.column_config.NumberColumn(format="percent"),
        "Final": st.column_config.NumberColumn(f"Final ({cc})", format=C.col_fmt(0))})

with st.expander("Trade log (strategy)"):
    st.dataframe(main.trades, hide_index=True, width="stretch")

state.set("bt_summary", {k_: JREC[k_] for k_ in ("cagr", "bench_cagr", "sharpe", "max_dd", "costs", "taxes", "years")})
from core import journey  # noqa: E402

journey.record("backtest", JREC)
st.markdown(
    '<div class="card" style="margin-top:1rem"><div class="eyebrow">Read before relying on this</div><ul style="margin:.3rem 0 0;'
    'color:#5B6478;font-size:.9rem">'
    "<li><b>Survivorship bias:</b> the universe is <i>today's</i> Nifty 500, so companies that were delisted or fell out "
    "of the index are missing. This flatters results, and more so the further back the test starts.</li>"
    "<li><b>No look-ahead:</b> each rebalance uses only prices before that date; trades execute at that day's close.</li>"
    "<li>Stage 8 (fundamentals) is skipped because point-in-time fundamentals aren't available; today's NRI tax rules "
    "are applied to the whole period; losses offset gains only within the same sale.</li>"
    "<li>Costs follow config/tax_and_costs.yaml (brokerage, STT, stamp, GST, PIS, slippage, FX spread).</li>"
    "<li>Results are illustrative — past performance does not predict future returns.</li></ul></div>",
    unsafe_allow_html=True)
footer()
