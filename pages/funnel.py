"""Universe Funnel — every NSE stock → a shortlist, stage by stage, with drill-down."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import state
from core.config import app_cfg
from core.screening import STAGES, ScreenSettings
from core.themes import theme_labels, themes
from ui import screening_ui as sui
from ui.components import EMOJI, footer, kpi, page_header
from ui.theme import ramp

page_header("Universe Funnel", "We scan the entire NSE and keep only what fits your theme and passes the "
            "course checkpoints. Every drop-out has a reason.", eyebrow="Plan · Stages 0–10")

cur = sui.current_settings()
labels = theme_labels()
with st.container(border=True):
    c1, c2, c3, c4 = st.columns([2.2, 2, 1.4, 1.6])
    theme = c1.selectbox("Theme", list(labels), index=list(labels).index(cur.theme),
                         format_func=labels.get)
    profile = c2.segmented_control("Risk profile", sui.PROFILES, default=cur.profile) or cur.profile
    horizon = c3.selectbox("Horizon", list(sui.HORIZONS), index=list(sui.HORIZONS).index(cur.horizon),
                           format_func=sui.HORIZONS.get)
    scope = c4.radio("Universe", ["all", "total_market"], horizontal=False,
                     format_func={"all": "Entire NSE", "total_market": "Nifty Total Market"}.get)
    t = themes()[theme]
    st.caption(f"**{t['label']}** — {t['blurb']}" + (f"  ⚠️ {t['disclaimer']}" if t.get("disclaimer") else ""))
    if state.get("investor_profile"):
        st.caption("Pre-filled from your investor profile. Changes here apply to this screen only.")

settings = ScreenSettings(profile=profile, theme=theme, horizon=horizon,
                          exclude_symbols=cur.exclude_symbols, exclude_industries=cur.exclude_industries)
res = sui.cached(settings, scope)
go_btn = st.button("Run the screen" if res is None else "Re-run with latest data", type="primary")
if go_btn or (res is None and state.demo_mode()):
    try:
        res = sui.run(settings, scope)
    except Exception as e:
        st.error(f"The screen couldn't finish: {e}." +
                 ("" if state.demo_mode() else " Try *Demo data* in the sidebar."))
        res = None
if res is None:
    st.info("Pick your settings and click **Run the screen**. The first live run downloads prices for "
            "every NSE stock and fundamentals for the survivors (a few minutes, with progress shown); "
            "later runs take seconds.")
    footer()
    st.stop()

state.set("funnel_result", res)
state.set("screen_settings", settings)
stg = pd.DataFrame(res.stages)
from core import journey  # noqa: E402

journey.record("funnel", {"theme": settings.theme, "profile": settings.profile, "scanned": int(stg.iloc[0]["entered"]),
                          "shortlisted": int(len(res.shortlist)), "clean": int((res.shortlist["decision"] == "proceed").sum()),
                          "fundamentals": int(res.fundamentals["roe"].notna().sum()) if "roe" in res.fundamentals else 0,
                          "stages": [(int(r["stage"]), int(r["passed"])) for r in res.stages]})

# ── headline KPIs ────────────────────────────────────────────────────────────
k = st.columns(4)
with k[0]:
    kpi("Stocks scanned", f"{stg.iloc[0]['entered']:,}", "NSE main board, EQ & BE series")
with k[1]:
    kpi("Shortlisted", f"{len(res.shortlist)}", f"top by composite score · max "
        f"{res.settings.max_per_industry} per industry")
with k[2]:
    big = stg.iloc[1:].sort_values("rejected", ascending=False).iloc[0]
    kpi("Biggest filter", big["name"], f"removed {big['rejected']:,} stocks")
with k[3]:
    bname = app_cfg()["benchmarks"].get(res.benchmark, res.benchmark)
    kpi("Benchmark", bname, f"prices up to {res.as_of}",
        "Used for beta, alpha, capture ratios and the information ratio.")

# ── funnel chart ─────────────────────────────────────────────────────────────
st.markdown("### The funnel")
n = len(stg)
colors = ramp(n)
fig = go.Figure(go.Funnel(
    y=[f"{r.stage} · {r.name}" for r in stg.itertuples()], x=stg["passed"],
    textinfo="value", textfont=dict(size=13, color="#FFFFFF", family="Plus Jakarta Sans, Inter"),
    marker=dict(color=colors, line=dict(width=0)), connector=dict(fillcolor="#F1EDE4"),
    hovertemplate="%{y}<br>%{x:,} stocks remain<extra></extra>"))
fig.update_layout(height=470, margin=dict(l=10, r=10, t=10, b=10), hovermode="closest")
fig.update_yaxes(tickfont=dict(size=13))
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

tbl = stg.rename(columns={"stage": "Stage", "name": "Screen", "checkpoints": "Brief checkpoints",
                          "entered": "In", "rejected": "🔴 Dropped", "flagged": "🟡🟠 Flagged",
                          "passed": "Remaining"})
st.dataframe(tbl[["Stage", "Screen", "Brief checkpoints", "In", "🔴 Dropped", "🟡🟠 Flagged", "Remaining"]],
             hide_index=True, width="stretch")

# ── drill-down ───────────────────────────────────────────────────────────────
st.markdown("### Who dropped out, and why")
names = {r["stage"]: f"{r['stage']} · {r['name']}" for r in res.stages if r["stage"] > 0}
pick = st.selectbox("Stage", list(names), index=0, format_func=names.get, label_visibility="collapsed")
uni = res.universe.set_index("symbol")
lg = res.log[res.log["stage"] == pick].copy()
lg["name"] = lg["symbol"].map(uni["name"])
lg["industry"] = lg["symbol"].map(uni["industry"])
lg["Decision"] = lg["decision"].map(EMOJI)
from core import currency as C  # noqa: E402

_fx = C.live_fx()
lg["reason"] = lg["reason"].map(lambda r: C.localise(r, _fx))     # amounts in the display currency
dropped = lg[lg["decision"] == "reject"]
flagged = lg[lg["decision"].isin(["investigate", "reduce"])]
t1, t2 = st.tabs([f"🔴 Dropped here ({dropped['symbol'].nunique():,})",
                  f"🟡🟠 Passed with a flag ({flagged['symbol'].nunique():,})"])
cols = ["symbol", "name", "industry", "Decision", "reason"]
cfg = {"symbol": "Symbol", "name": "Company", "industry": "Industry", "reason": st.column_config.TextColumn("Reason", width="large")}
with t1:
    if len(dropped):
        top = dropped["reason"].str.replace(r"[\d.,₹%×]+(bn|m)?", "…", regex=True).value_counts().head(3)
        st.caption("Most common reasons: " + " · ".join(f"{r} ({c})" for r, c in top.items()))
    st.dataframe(dropped[cols], hide_index=True, width="stretch", column_config=cfg, height=320)
with t2:
    st.dataframe(flagged[cols], hide_index=True, width="stretch", column_config=cfg, height=320)

# ── shortlist ────────────────────────────────────────────────────────────────
st.markdown("### Your shortlist")
st.caption("Ranked by composite score: 70% risk-adjusted performance (Sharpe, Sortino, Treynor, Calmar, "
           "information ratio, alpha, Omega) + 30% the theme's preferred factors, minus points for 🟡/🟠 flags, "
           "then tilted 10% by the news score (50 = neutral; see News & Sentiment).")
sl = res.shortlist.copy()
sl.insert(0, "#", range(1, len(sl) + 1))
sl["Decision"] = sl["decision"].map(EMOJI)
sl["market_cap_cr"] = sl["market_cap"] / 1e7 if C.is_inr() else sl["market_cap"] / _fx / 1e6
sl["flags"] = sl["flags"].map(lambda r: C.localise(r, _fx))
show = ["#", "symbol", "name", "industry", "cap_bucket", "composite", "Decision", "cagr", "volatility",
        "max_drawdown", "beta", "sharpe", "roe", "pe", "market_cap_cr"] + \
       (["news_score", "news_label"] if "news_score" in sl.columns and sl["news_score"].notna().any() else []) + ["flags"]
event = st.dataframe(
    sl[show], hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
    column_config={
        "symbol": "Symbol", "name": "Company", "industry": "Industry", "cap_bucket": "Cap",
        "composite": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f"),
        "news_score": st.column_config.NumberColumn("News", format="%.0f",
                                                    help="News score 0–100 (50 = neutral or no news)"),
        "news_label": "News mood",
        "cagr": st.column_config.NumberColumn("CAGR", format="percent"),
        "volatility": st.column_config.NumberColumn("Volatility", format="percent"),
        "max_drawdown": st.column_config.NumberColumn("Max DD", format="percent"),
        "beta": st.column_config.NumberColumn("Beta", format="%.2f"),
        "sharpe": st.column_config.NumberColumn("Sharpe", format="%.2f"),
        "roe": st.column_config.NumberColumn("ROE", format="percent"),
        "pe": st.column_config.NumberColumn("P/E", format="%.1f"),
        "market_cap_cr": st.column_config.NumberColumn("Mkt cap (₹ cr)" if C.is_inr() else "Mkt cap (AED m)",
                                                       format="%,.0f"),
        "flags": st.column_config.TextColumn("Flags to review", width="large"),
    })
rows = event.selection.rows if event and event.selection else []
c1, c2 = st.columns([1, 3])
if rows:
    sym = sl.iloc[rows[0]]["symbol"]
    if c1.button(f"Open {sym} scorecard →", type="primary"):
        state.set("scorecard_symbol", sym)
        st.switch_page("pages/scorecards.py")
else:
    c1.caption("Tip: click a row to open its scorecard.")
c2.download_button("Download the full screening log (CSV)", res.log.to_csv(index=False).encode(),
                   file_name=f"funnel_log_{res.settings.theme}_{res.settings.profile}.csv", mime="text/csv")

ind_counts = sl["industry"].value_counts()
caps = sl["cap_bucket"].value_counts()
st.markdown(f"**Insight:** {stg.iloc[0]['entered']:,} stocks scanned → **{len(sl)}** shortlisted across "
            f"**{len(ind_counts)}** industries ({', '.join(f'{v} {k}' for k, v in caps.items())}-cap). "
            f"Largest industry weight: {ind_counts.index[0]} ({ind_counts.iloc[0]} names). "
            f"{(sl['decision'] == 'proceed').sum()} names are a clean 🟢; the rest carry flags to review "
            f"before building the portfolio.")
footer()
