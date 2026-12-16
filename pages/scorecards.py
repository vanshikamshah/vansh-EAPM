"""Stock Scorecards — every checkpoint metric for any NSE stock, with traffic lights and charts."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from scipy.stats import norm

from core import metrics as M
from core import notes, state
from core.config import app_cfg, load_yaml
from core.fundamentals import get_fundamentals
from core.screening import (SEVERITY, check_distribution, check_fundamentals, check_return_risk,
                            check_systematic, rate, worst)
from core.themes import business_check, themes
from core.universe import build_universe
from ui import live
from ui import screening_ui as sui
from ui.components import EMOJI, aed, chip, flag_list, footer, kpi, metric_table, page_header
from ui.theme import ACCENT, CYAN, PINK

page_header("Stock Scorecards", "Every checkpoint for any NSE stock — with a traffic light, a plain-English "
            "reason and the charts behind it.", eyebrow="Plan · Checkpoints 1–52")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _universe(demo: bool) -> pd.DataFrame:
    return build_universe()


uni = _universe(state.demo_mode())
res = sui.latest()
s = (res.settings if res else sui.current_settings()).resolved()
theme = themes()[s.theme]
bsym = res.benchmark if res else theme.get("benchmark", app_cfg()["benchmark_default"])

opts = uni.sort_values("symbol")
display = dict(zip(opts["symbol"], opts["symbol"] + " — " + opts["name"]))
default = state.get("scorecard_symbol") or (res.shortlist["symbol"].iloc[0] if res is not None and len(res.shortlist)
                                            else "RELIANCE")
syms = list(display)
c1, c2 = st.columns([3, 2])
sym = c1.selectbox("Search any NSE stock", syms, index=syms.index(default) if default in syms else 0,
                   format_func=display.get)
if res is not None and len(res.shortlist):
    pick = c2.selectbox("…or jump to the shortlist", ["—"] + res.shortlist["symbol"].tolist())
    if pick != "—" and pick != sym:
        state.set("scorecard_symbol", pick)
        st.rerun()
state.set("scorecard_symbol", sym)
row = uni.set_index("symbol").loc[sym]
st.caption(f"Judged for a **{s.profile}** investor, {sui.HORIZONS[s.horizon].lower()} horizon, theme "
           f"**{theme['label']}**, against **{app_cfg()['benchmarks'].get(bsym, bsym)}**. "
           "Change these on the Universe Funnel page.")

# ── data ─────────────────────────────────────────────────────────────────────
try:
    h = live.history([sym, bsym, "^NSEBANK"], years=app_cfg()["data"]["history_years"])
except Exception as e:
    st.error(f"Couldn't load prices for {sym}: {e}")
    footer()
    st.stop()
if sym not in h.close or h.close[sym].dropna().shape[0] < 60:
    st.warning(f"Not enough price history for {sym} to compute metrics "
               f"({'not in the demo snapshot' if state.demo_mode() else 'recently listed or illiquid'}).")
    footer()
    st.stop()
p, b = h.close[sym].dropna(), h.close[bsym].dropna()
m = M.stock_metrics(p, b, s.rf)
# checkpoint 23 — macro sensitivity: rupee (FX) and bank-index (rates proxy) betas, net of the market
try:
    fxh0 = live.fx_history(p.index.min().date() - timedelta(days=10))
    r_, rm_ = M.returns(p), M.returns(b)
    m["fx_beta"] = float(M.multi_beta(r_, pd.DataFrame({"mkt": rm_, "fx": fxh0.pct_change()}))["fx"])
    m["rate_beta"] = float(M.multi_beta(r_, pd.DataFrame({"mkt": rm_, "bank": M.returns(h.close["^NSEBANK"])}))["bank"]) \
        if "^NSEBANK" in h.close else float("nan")
except Exception:
    m["fx_beta"] = m["rate_beta"] = float("nan")
tv = float((h.close[sym] * h.volume[sym]).tail(126).median()) if sym in h.volume else float("nan")
m["median_traded_value"] = tv
with st.spinner("Fetching fundamentals…"):
    f = get_fundamentals([sym]).iloc[0].to_dict()
from core.screener import checkpoint_fill  # noqa: E402
from ui import fundamentals_ui as FU  # noqa: E402

try:                                  # fill gaps in Yahoo's figures (e.g. blocked on the cloud) from Screener
    _sf = checkpoint_fill(FU.data(sym))
except Exception:
    _sf = {}
_filled = [k_ for k_, v_ in _sf.items() if pd.isna(f.get(k_))]
for k_ in _filled:
    f[k_] = _sf[k_]
if _filled and f.get("error"):
    f["error"] = None
rules = load_yaml("thresholds")["profiles"][s.profile]
hadj = load_yaml("thresholds")["horizon_adjust"].get(s.horizon, 1.0)

def _r(key, val, scale=1.0):
    x = rate(key, val, rules[key], scale)
    return x[0] if x else None


flags5, flags6, flags7 = check_return_risk(m, s), check_distribution(m, s), check_systematic(m, s)
med_pe = med_pb = None
if res is not None and len(res.fundamentals):     # same industry medians the funnel used
    fu = res.fundamentals.join(res.universe.set_index("symbol")["industry"])
    peer = fu[fu["industry"] == row["industry"]] if row["industry"] != "Unclassified" else fu
    med_pe = peer["pe"].where(peer["pe"] > 0).median()
    med_pb = peer["pb"].median()
    med_pe = None if pd.isna(med_pe) else float(med_pe)
    med_pb = None if pd.isna(med_pb) else float(med_pb)
flags8 = check_fundamentals(f, row["industry"], s, med_pe, med_pb)
min_tv = load_yaml("thresholds")["liquidity"]["min_median_traded_value_inr"]
flags_liq = [("reject" if tv < min_tv else "investigate" if tv < 2 * min_tv else "proceed",
              f"Median traded value ₹{tv / 1e7:,.1f} cr/day (minimum ₹{min_tv / 1e7:,.0f} cr)")] if tv == tv else []
flags_theme = [business_check(row["name"], row["industry"], row["cap_bucket"], theme)]
if row.get("nri_restricted"):
    flags_theme.append(("reject", "On the RBI NRI/FPI caution-ban list"))
all_flags = flags_liq + flags_theme + flags5 + flags6 + flags7 + flags8
overall = worst(all_flags)
if overall == "proceed":
    top_reason = "Passes every checkpoint for your risk profile and theme."
else:
    worst_flags = [r for d, r in all_flags if d == overall]
    top_reason = worst_flags[0] + (f" (+{len(worst_flags) - 1} more)" if len(worst_flags) > 1 else "")

# ── header card ──────────────────────────────────────────────────────────────
try:
    q = live.quotes([sym]).get(sym)
    fxr = live.fx_rate()
except Exception:
    q, fxr = None, None
st.markdown(
    f'<div class="card" style="margin:.4rem 0 1rem"><div style="display:flex;justify-content:space-between;'
    f'flex-wrap:wrap;gap:1rem;align-items:center"><div><div class="eyebrow">{row["industry"]} · '
    f'{row["cap_bucket"]}-cap · {row["series"]} series</div><div class="page-title" style="font-size:1.7rem">'
    f'{row["name"]}</div><div class="page-sub">{sym} · ISIN {row["isin"]}</div></div>'
    f'<div style="text-align:right">{chip(overall, "Overall: " + EMOJI[overall].split(" ", 1)[1])}'
    f'<div style="font-size:.85rem;color:#5B6478;margin-top:.4rem;max-width:380px">{top_reason}</div></div>'
    f'</div></div>', unsafe_allow_html=True)

k = st.columns(4)
with k[0]:
    from core import currency as C

    _px = q.ltp if q else float(p.iloc[-1])
    p1, p2 = C.share_price_plain(_px, fxr.inr_per_aed if fxr else None)
    kpi("Last price", p1, f'<span style="color:#8C93A6">{p2}</span> · '
        + (f"{q.as_of:%d %b %H:%M}" if q else "close"), delta=q.change_pct if q else None)
with k[1]:
    kpi("CAGR", f"{m['cagr'] * 100:.1f}%", f"over {m['years']:.1f} years (in ₹)", "Compound annual growth.")
with k[2]:
    kpi("Max drawdown", f"{m['max_drawdown'] * 100:.1f}%", "worst peak-to-trough fall",
        "The deepest fall from a high you'd have had to sit through.")
with k[3]:
    if res is not None and sym in res.metrics.index and "composite" in res.metrics and \
            not pd.isna(res.metrics.at[sym, "composite"]):
        sc = res.metrics.at[sym, "composite"]
        inlist = sym in set(res.shortlist["symbol"])
        kpi("Composite score", f"{sc:.0f}/100", "✅ on your shortlist" if inlist else "not in the top shortlist")
    else:
        reached = res.log[res.log["symbol"] == sym]["stage"].max() if res is not None and \
            sym in set(res.log["symbol"]) else None
        kpi("Funnel", f"Stage {int(reached)}" if reached is not None and reached == reached else "—",
            "where it left the funnel" if reached is not None else "run the funnel to rank it")

# ── research report (PDF) ────────────────────────────────────────────────────
_rk = f"research_pdf_{sym}_{C.view()}"
rc1, rc2 = st.columns([1, 3])
if rc1.button("📄 Prepare research report (PDF)", key=f"mk_{_rk}"):
    with st.spinner("Writing the research report — charts, financials, checkpoints…"):
        from core.valuation import intrinsic_value
        from ui import reports as REP

        try:
            _iv = intrinsic_value(f, float(p.iloc[-1]), m["beta"], s.rf,
                                  load_yaml("portfolio")["expected_returns"]["equity_risk_premium"], row["industry"])
        except Exception:
            _iv = None
        _comp = float(res.metrics.at[sym, "composite"]) if res is not None and sym in res.metrics.index and \
            "composite" in res.metrics and not pd.isna(res.metrics.at[sym, "composite"]) else None
        st.session_state[_rk] = REP.research(
            sym, row.to_dict(), m, f,
            [("Liquidity", flags_liq), ("Theme and NRI eligibility", flags_theme), ("Return and risk", flags5),
             ("Shape of returns", flags6), ("Market risk", flags7), ("Fundamentals and valuation", flags8)],
            overall, top_reason, p, b, app_cfg()["benchmarks"].get(bsym, bsym), s.profile, theme["label"],
            _comp, _iv, med_pe, fxr.inr_per_aed if fxr else None)
if st.session_state.get(_rk):
    rc2.download_button("⬇ Download research report", st.session_state[_rk], file_name=f"{sym}_research_report.pdf",
                        mime="application/pdf", type="primary")

# ── tabs ─────────────────────────────────────────────────────────────────────
tabs = st.tabs(["Return & risk", "Distribution", "Market risk", "Fundamentals", "Risk-adjusted",
                "Charts", "Technical chart", "Macro sensitivity", "News & sentiment", "Notes (32–33)"])
with tabs[0]:
    flag_list(flags_liq + flags_theme + flags5)
    metric_table([("mean_return", m["mean_return"], None), ("cagr", m["cagr"], None),
                  ("median_monthly_return", m["median_monthly_return"], None),
                  ("volatility", m["volatility"], _r("volatility", m["volatility"], hadj)),
                  ("variance", m["variance"], None), ("downside_deviation", m["downside_deviation"], None),
                  ("max_drawdown", m["max_drawdown"], _r("max_drawdown", m["max_drawdown"], hadj)),
                  ("recovery_days", m["recovery_days"], None),
                  ("longest_underwater_days", m["longest_underwater_days"], None),
                  ("var_95_daily", m["var_95_daily"], _r("var_95_daily", m["var_95_daily"])),
                  ("es_95_daily", m["es_95_daily"], None),
                  ("pct_positive_months", m["pct_positive_months"],
                   _r("pct_positive_months", m["pct_positive_months"])),
                  ("median_traded_value", tv, flags_liq[0][0] if flags_liq else None)])
with tabs[1]:
    flag_list(flags6)
    metric_table([("skewness", m["skewness"], _r("skewness", m["skewness"])),
                  ("excess_kurtosis", m["excess_kurtosis"], _r("excess_kurtosis", m["excess_kurtosis"]))])
with tabs[2]:
    flag_list(flags7)
    metric_table([("beta", m["beta"], _r("beta", m["beta"])), ("alpha", m["alpha"], None),
                  ("r_squared", m["r_squared"], None), ("systematic_share", m["systematic_share"], None),
                  ("upside_capture", m["upside_capture"], None),
                  ("downside_capture", m["downside_capture"], None),
                  ("tracking_error", m["tracking_error"], None), ("momentum_12_1", m["momentum_12_1"], None),
                  ("fx_beta", m["fx_beta"], None), ("rate_beta", m["rate_beta"], None)])
    st.caption("Macro sensitivity (checkpoint 23) is estimated by regressing daily returns on the market and, separately, "
               "on the change in INR per AED or on Nifty Bank — each net of the market effect.")
    if res is not None and sym in res.metrics.index and "f_quality" in res.metrics:
        fac = res.metrics.loc[sym, [c for c in res.metrics.columns if c.startswith("f_")]].astype(float)
        st.markdown("**Factor tilts** (percentile vs the other stocks that reached Stage 9; 50 = average)")
        st.bar_chart((fac * 100).rename(lambda c: c[2:].replace("_", " ").title()), horizontal=True,
                     color=ACCENT, height=240)
with tabs[3]:
    FU.render(sym)
    st.markdown("#### Checkpoint scoring (24–31)")
    st.caption("How the funnel judges this company's quality and valuation for your profile"
               + (f" — {', '.join(_filled)} taken from Screener because Yahoo had no value." if _filled else "."))
    flag_list(flags8)
    if f.get("error") and pd.isna(f.get("roe")):
        st.info(f"{f.get('error')}. Fundamentals come from Yahoo Finance and may be missing for smaller companies.")
    fin = row["industry"] == "Financial Services"
    metric_table([(k_, f.get(k_), (_r(k_, f.get(k_)) if (k_ in rules and not fin) else None))
                  for k_ in ["market_cap", "roe", "roa", "roic", "profit_margin", "operating_margin",
                             "revenue_growth", "earnings_growth", "debt_to_equity", "interest_coverage",
                             "current_ratio", "quick_ratio", "operating_cf", "free_cf", "cash_conversion", "pe", "pb",
                             "ev_ebitda", "fcf_yield", "dividend_yield", "payout_ratio"]])
    if fin:
        st.caption("Debt ratios and interest cover aren't meaningful for banks and lenders, so they're not scored.")
    # checkpoint 30 — intrinsic value (simple two-stage FCF DCF)
    from core.valuation import intrinsic_value

    erp = load_yaml("portfolio")["expected_returns"]["equity_risk_premium"]
    iv = intrinsic_value(f, float(p.iloc[-1]), m["beta"], s.rf, erp, row["industry"])
    if iv:
        mos = iv["margin_of_safety"]
        st.markdown(
            f'<div class="card kpi" style="margin-top:.8rem"><div class="eyebrow">Intrinsic value (DCF) · checkpoint 30</div>'
            f'<div style="font-size:1.2rem;font-weight:800">{C.share_price(iv["value_per_share"])} per share '
            f'<span style="font-weight:600;color:{"#0E6B49" if mos > 0 else "#9C1F33"}">({mos:+.0%} vs price '
            f'{C.share_price_plain(float(p.iloc[-1]))[0]})</span></div><div class="kpi-sub">Free cash flow to equity (FCF yield '
            f'{iv["fcf_yield"]:.1%}) grown at {iv["growth"]:.0%} for 5 years, then {iv["terminal_growth"]:.0%} forever, '
            f'discounted at {iv["discount"]:.1%} (CAPM cost of equity). Very sensitive to these assumptions — a sanity '
            f'check, not a target price.</div>'
            + ('<div class="kpi-sub" style="color:#8A5A0B;margin-top:.3rem">⚠️ Free cash flow looks unusual this year '
               '(heavy investment or a one-off), so this DCF is unreliable for this company — rely on P/E, EV/EBITDA '
               'and FCF yield instead.</div>' if iv["unreliable"] else "") + '</div>',
            unsafe_allow_html=True)
    else:
        st.caption("Intrinsic value (DCF) isn't shown: it needs positive free cash flow and isn't meaningful for banks/lenders.")
    if f.get("fetched_at"):
        st.caption(f"Source: Yahoo Finance, fetched {str(f['fetched_at'])[:16].replace('T', ' ')} (refreshed daily).")
with tabs[4]:
    metric_table([(k_, m[k_], None) for k_ in ["sharpe", "sortino", "treynor", "calmar",
                                                "information_ratio", "omega", "alpha"]])
    st.caption(f"Risk-free rate {s.rf:.2%} (91-day T-bill, set in config/app.yaml). Ratios use the annualised "
               "arithmetic mean of daily returns; Calmar uses CAGR.")
with tabs[5]:
    show_aed = not C.is_inr()                 # follows the top-bar display currency
    pr, br = p.copy(), b.reindex(p.index).ffill()
    if show_aed:
        fxh = live.fx_history(p.index.min().date() - timedelta(days=10))
        fx_ = fxh.reindex(p.index).ffill().bfill()
        pr, br = pr / fx_, br / fx_
    df = pd.DataFrame({sym: pr / pr.iloc[0] * 100, "bench": br / br.dropna().iloc[0] * 100})
    fig = go.Figure()
    fig.add_scatter(x=df.index, y=df[sym], name=sym, line=dict(color=ACCENT, width=2.2))
    fig.add_scatter(x=df.index, y=df["bench"], name=app_cfg()["benchmarks"].get(bsym, bsym),
                    line=dict(color=CYAN, width=1.8))
    fig.update_layout(height=330, title=dict(text=f"Growth of 100 {'in AED' if show_aed else 'in ₹'}",
                                             font=dict(size=15)))
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    if C.is_inr():
        st.caption("In rupees — excludes the rupee's movement against the dirham. Switch to AED to include it.")

    dd = M.drawdown_series(p)
    fig2 = go.Figure(go.Scatter(x=dd.index, y=dd * 100, fill="tozeroy", line=dict(color=PINK, width=1.2),
                                fillcolor="rgba(176,54,94,0.18)", name="Drawdown"))
    fig2.update_layout(height=240, title=dict(text="Drawdown from previous peak (%)", font=dict(size=15)),
                       showlegend=False)
    st.plotly_chart(fig2, width="stretch", config={"displayModeBar": False})

    r = M.returns(p) * 100
    xs = np.linspace(r.quantile(0.001), r.quantile(0.999), 200)
    fig3 = go.Figure()
    fig3.add_histogram(x=r, nbinsx=80, histnorm="probability density", marker_color=ACCENT, opacity=0.65,
                       name="Daily returns")
    fig3.add_scatter(x=xs, y=norm.pdf(xs, r.mean(), r.std()), line=dict(color=PINK, width=2.6),
                     name="Normal curve (same mean & volatility)")
    fig3.update_layout(height=300, hovermode="closest", bargap=0.02,
                       title=dict(text=f"Daily returns (%) — skew {m['skewness']:.2f}, excess kurtosis "
                                       f"{m['excess_kurtosis']:.1f}", font=dict(size=15)))
    st.plotly_chart(fig3, width="stretch", config={"displayModeBar": False})
    st.caption("Bars taller than the pink curve at the edges = more extreme days than a normal distribution "
               "predicts (fat tails).")
with tabs[6]:
    from ui import tech_chart as TC

    TC.render(sym, key=f"sc_{sym}", name=row["name"])
with tabs[7]:
    from ui import macro_ui as MU

    st.markdown("How this company has reacted to the rupee, crude oil, US interest rates and gold — and how its "
                "industry's profits are exposed to Indian rates, inflation and growth.")
    _ind = row["industry"] if row["industry"] != "Unclassified" else ""
    if not _ind:                                   # fall back to Screener's sector name
        try:
            _ind = FU.data(sym).get("sector", "") or ""
        except Exception:
            _ind = ""
    MU.stock_panel(sym, _ind)
    st.page_link("pages/macro.py", label="See today's macro data and compare stocks →")
with tabs[8]:
    from ui import news_ui as NU

    NU.stock_panel(sym, row["name"], key="sc")
    st.page_link("pages/news.py", label="Market mood and news for your whole shortlist →")
with tabs[9]:
    n = notes.get(sym)
    st.markdown("Qualitative checkpoints the numbers can't capture. Your group's notes are saved on this computer.")
    with st.form(f"notes_{sym}"):
        cp = st.text_area("Checkpoint 32 — Competitive position (moat, market share, pricing power)",
                          n.get("competitive_position", ""), height=120)
        ca = st.text_area("Checkpoint 33 — Future catalysts (new products, capacity, policy, risks)",
                          n.get("catalysts", ""), height=120)
        if st.form_submit_button("Save notes", type="primary"):
            notes.save(sym, cp, ca)
            st.success("Saved.")
    if n.get("updated"):
        st.caption(f"Last updated {n['updated'].replace('T', ' ')}")

footer()
