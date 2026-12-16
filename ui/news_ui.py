"""News & sentiment widgets: market mood, one stock's news, and a watch-list table."""
from __future__ import annotations

import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import news as N
from core import sentiment as S
from core import state
from ui.components import kpi, tip
from ui.theme import CHAMPAGNE, GREEN, INK_SOFT, NAVY, RED

TONE_COL = {"Positive": GREEN, "Negative": RED, "Neutral": "#8C93A6"}
TONE_BG = {"Positive": "#DDF3EA", "Negative": "#F9DFE3", "Neutral": "#EEF1F6"}

SCORE_TIP = ("0–100. 50 = neutral or no news. Each headline is scored −1…+1; recent ones count more (a 5-day-old "
             "headline counts half); the average is pulled towards neutral when there are only a few articles.")


def _ago(ts) -> str:
    if ts is None or pd.isna(ts):
        return ""
    d = (N.as_of() - pd.Timestamp(ts)).total_seconds()
    if d < 3600:
        return f"{max(int(d // 60), 1)} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    return f"{int(d // 86400)} d ago"


def tone_chip(lbl: str, s: float | None = None) -> str:
    txt = lbl if s is None else f"{lbl} {s:+.2f}"
    return (f'<span style="display:inline-block;min-width:6.4rem;text-align:center;font-size:.7rem;font-weight:700;'
            f'border-radius:6px;padding:.12rem .4rem;background:{TONE_BG.get(lbl, "#EEF1F6")};'
            f'color:{TONE_COL.get(lbl, NAVY)}">{html.escape(txt)}</span>')


def headlines(df: pd.DataFrame, n: int = 15, empty: str = "No headlines in this window.") -> None:
    if df is None or df.empty:
        st.caption(empty)
        return
    rows = []
    for r in df.head(n).itertuples():
        flag = (f' <span class="chip investigate" style="font-size:.66rem">⚑ {html.escape(r.red_flag)}</span>'
                if isinstance(r.red_flag, str) and r.red_flag else "")
        rows.append(
            f'<div style="display:flex;gap:.7rem;align-items:flex-start;padding:.5rem .2rem;border-top:1px solid #ECE6DA">'
            f'<div style="flex:0 0 auto;padding-top:.1rem">{tone_chip(r.label, r.sentiment)}</div>'
            f'<div style="flex:1;min-width:0"><a href="{html.escape(r.url)}" target="_blank" rel="noopener" '
            f'style="color:#0B1630;font-weight:600;text-decoration:none;font-size:.9rem">{html.escape(r.title)}</a>{flag}'
            f'<div style="font-size:.74rem;color:{INK_SOFT};margin-top:.1rem">{html.escape(str(r.source))} · '
            f'{_ago(r.published)} · via {html.escape(r.provider)}</div></div></div>')
    st.markdown(f'<div class="card" style="padding:.2rem .8rem .4rem">{"".join(rows)}</div>', unsafe_allow_html=True)


def _gauge(score: float, title: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score, number={"suffix": "", "font": {"size": 34}},
        gauge={"axis": {"range": [0, 100], "tickvals": [0, 25, 50, 75, 100]},
               "bar": {"color": "rgba(0,0,0,0)"},
               "steps": [{"range": [0, 35], "color": "#F4C7CF"}, {"range": [35, 45], "color": "#F9E3E7"},
                         {"range": [45, 55], "color": "#EEF1F6"}, {"range": [55, 65], "color": "#DDF3EA"},
                         {"range": [65, 100], "color": "#B5E6D0"}],
               "threshold": {"line": {"color": NAVY, "width": 5}, "thickness": 0.9, "value": score}}))
    fig.update_layout(height=170, margin=dict(l=34, r=34, t=18, b=0))
    return fig


def _trend_fig(df: pd.DataFrame, title: str) -> go.Figure:
    d = N.daily(df)
    fig = go.Figure()
    if d.empty:
        return fig
    fig.add_bar(x=d.index, y=d["sentiment"], name="Average tone that day",
                marker_color=[GREEN if v >= 0 else RED for v in d["sentiment"]], opacity=.85)
    fig.add_scatter(x=d.index, y=d["articles"], name="Articles", yaxis="y2", mode="lines+markers",
                    line=dict(color=CHAMPAGNE, width=2))
    fig.update_layout(height=320, title=dict(text=title, font=dict(size=14), y=.97), bargap=.25,
                      margin=dict(t=70),
                      yaxis=dict(title="Tone (−1…+1)", range=[-1, 1], zeroline=True),
                      yaxis2=dict(title="Articles", overlaying="y", side="right", showgrid=False, rangemode="tozero",
                                  tickformat="d"),
                      legend=dict(orientation="h", x=1, xanchor="right", y=1.12, yanchor="bottom"))
    return fig


def _source_note() -> None:
    keyed = bool(N.get_secret("MARKETAUX_API_TOKEN"))
    st.caption(f"Sources: Google News, Yahoo Finance, Economic Times and Mint{', Marketaux' if keyed else ''}. "
               f"Sentiment engine: {S.engine()}. Headlines only; click through to read the article at the publisher."
               + ("" if keyed else " Optional: add a free Marketaux key for a second opinion (see Data & connections)."))


# ── market ───────────────────────────────────────────────────────────────────

def market_panel() -> None:
    with st.spinner("Reading today's market headlines…"):
        df = N.market_news()
    if df.empty:
        st.info("Market news is unavailable right now" + (" (demo snapshot has no news)." if state.demo_mode()
                                                         else ". Try again in a minute."))
        return
    m = N.market_mood(df)
    c = st.columns([1.2, 1, 1, 1])
    with c[0]:
        st.markdown(f'<div style="text-align:center;font-weight:700;font-size:.9rem;margin-bottom:-.4rem">'
                    f'Market mood · {m["verdict"]} {tip(SCORE_TIP)}</div>', unsafe_allow_html=True)
        st.plotly_chart(_gauge(m["news_score"], ""), width="stretch",
                        config={"staticPlot": True})
    with c[1]:
        kpi("Headlines (3 days)", f"{len(df)}", f"latest {_ago(m['latest'])}",
            "Unique India-market headlines from the last 3 days after removing duplicates.")
    with c[2]:
        kpi("Positive vs negative", f"{m['pos']} / {m['neg']}", f"{m['neu']} neutral · breadth {m['breadth']:+.0%}",
            "Breadth = share of positive headlines minus share of negative ones.")
    with c[3]:
        age = (N.as_of() - pd.to_datetime(df["published"], utc=True)).dt.total_seconds()
        recent = df.loc[age <= 86400, "sentiment"]
        tr = float(recent.mean() - df["sentiment"].mean()) if len(recent) >= 3 else np.nan
        kpi("Tone, last day vs 3-day", "—" if pd.isna(tr) else f"{tr:+.2f}", "change in average tone",
            "Positive means the newest headlines are more upbeat than the 3-day average.")
    sec = N.sector_mood(df)
    if len(sec):
        sec = sec.sort_values("sentiment")
        fig = go.Figure(go.Bar(x=sec["sentiment"], y=sec["sector"], orientation="h",
                               marker_color=[GREEN if v >= 0 else RED for v in sec["sentiment"]],
                               text=[f"{v:+.2f} · {n} articles" for v, n in zip(sec["sentiment"], sec["articles"])],
                               textposition="outside", cliponaxis=False))
        fig.update_layout(height=60 + 34 * len(sec), title=dict(text="What the headlines say, by sector",
                                                                font=dict(size=14)),
                          xaxis=dict(range=[-1, 1], title="Average tone (−1 … +1)"), margin=dict(l=10, r=80))
        st.plotly_chart(fig, width="stretch")
    f1, f2 = st.columns([1, 3])
    tone = f1.selectbox("Show", ["All", "Positive", "Negative", "Neutral"], key="mkt_tone")
    q = f2.text_input("Search headlines", key="mkt_q", placeholder="e.g. RBI, rupee, IT, Reliance")
    d = df if tone == "All" else df[df["label"] == tone]
    if q:
        d = d[d["title"].str.contains(q, case=False, regex=False)]
    headlines(d, 25)
    _source_note()


# ── one stock ────────────────────────────────────────────────────────────────

def stock_panel(sym: str, name: str, key: str = "news") -> dict:
    c0, c1 = st.columns([4, 1])
    force = c1.button("↻ Refresh", key=f"{key}_refresh_{sym}", help="Fetch the latest headlines now")
    with st.spinner(f"Reading the news on {name}…"):
        df = N.stock_news(sym, name, deep=True, force=force and not state.demo_mode())
    s = N.summarise(df)
    c0.markdown(f"#### News & sentiment · {html.escape(name)}")
    k = st.columns(5)
    with k[0]:
        kpi("News score", f"{s['news_score']:.0f}/100", s["label"], SCORE_TIP)
    with k[1]:
        kpi("Articles (30 days)", f"{s['n']}", f"{s['n7']} in the last 7 days · {s['confidence']} confidence",
            "More articles = more reliable score. Below 3 articles the score stays close to 50.")
    with k[2]:
        kpi("Tone mix", f"{s['pos']} · {s['neu']} · {s['neg']}", "positive · neutral · negative")
    with k[3]:
        tr = s["trend"]
        kpi("Tone trend", "—" if pd.isna(tr) else f"{tr:+.2f}", "last 7 days vs 30-day average",
            "Positive = news has turned more upbeat recently.")
    with k[4]:
        b = s["buzz"]
        kpi("Buzz", "—" if pd.isna(b) else f"{b:.1f}×", "articles/day vs earlier in the month",
            "Above 2× means unusual attention: often results, a deal, or a controversy. For very widely covered "
            "stocks the feeds return only the newest ~100 headlines, so buzz can look higher than it is.")
    w = N.cfg()["weight"]
    pts = w * (s["news_score"] - 50)
    st.markdown(
        f'<div class="card" style="padding:.7rem 1rem;font-size:.88rem">'
        f'<b>Effect on the composite score {tip("Composite = 90% price/factor score + 10% news score. A news score of 50 changes nothing.")}</b>'
        f' &nbsp;{pts:+.1f} points (10% × ({s["news_score"]:.0f} − 50))'
        + (f' &nbsp;·&nbsp; <span class="chip investigate">🟡 red flag → −3 points and a review prompt</span>'
           if s["red_flags"] else "") + "</div>", unsafe_allow_html=True)
    if s["red_flags"]:
        st.markdown("**Red flags in the last 30 days**: serious events to read about before investing")
        for cat, title, ts, url, src in s["red_flags"][:5]:
            st.markdown(f'<div style="font-size:.86rem;margin:.2rem 0"><span class="chip investigate">⚑ '
                        f'{html.escape(cat)}</span> <a href="{html.escape(url)}" target="_blank" rel="noopener">'
                        f'{html.escape(title)}</a> <span style="color:{INK_SOFT}">· {html.escape(str(src))} · '
                        f'{_ago(ts)}</span></div>', unsafe_allow_html=True)
        st.caption("Red flags are matched by keywords, so occasionally a headline is about a different company "
                   "or a customer issue. Read it before acting.")
    if df.empty:
        st.info("No headlines found for this stock in the last 30 days" +
                (" (demo snapshot covers the larger stocks only)." if state.demo_mode() else "."))
        _source_note()
        return s
    st.plotly_chart(_trend_fig(df, "Daily news tone and volume"), width="stretch")
    tone = st.radio("Show", ["All", "Positive", "Negative", "Neutral"], horizontal=True, key=f"{key}_tone_{sym}")
    headlines(df if tone == "All" else df[df["label"] == tone], 20)
    _source_note()
    return s


# ── watch-list ───────────────────────────────────────────────────────────────

def watchlist(symbols: list[str], names: dict[str, str], title: str) -> None:
    if not symbols:
        return
    with st.spinner(f"Reading news for {len(symbols)} stocks…"):
        t = N.funnel_scores(symbols, names)
    t = t.join(pd.Series(names, name="Company"))
    t = t.sort_values("news_score", ascending=False)
    out = pd.DataFrame({
        "Stock": t.index, "Company": t["Company"].values, "News score": t["news_score"].round(0).values,
        "Mood": t["news_label"].values, "Articles (30d)": t["news_n"].values,
        "Red flags": t["news_red"].replace("", "—").values})
    st.markdown(f"#### {title}")
    st.dataframe(out, hide_index=True, width="stretch",
                 column_config={"News score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                              format="%d")})
    st.caption("News score 50 = neutral. Each stock's score adds 10% × (score − 50) points to its composite "
               "score in the funnel; a red flag adds a 🟡 investigate flag.")
