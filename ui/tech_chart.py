"""TradingView-style technical chart: candles / Heikin-Ashi / bars / line, 15-minute to monthly bars,
overlays (moving averages, Bollinger, pivots, 52-week range), indicator panes (volume, RSI, MACD,
stochastic, ATR), drawing tools (trend lines, rectangles, free-hand, eraser), pan/zoom, a Buy/Sell
signal summary — plus the official TradingView widget for those who prefer it."""
from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core import currency as C
from core import state
from core import technicals as T
from ui import live
from ui.theme import BURGUNDY, CHAMPAGNE, EMERALD, INK_SOFT, MUTED, NAVY, OLIVE, SAPPHIRE, SKY

UP, DOWN = "#12855B", "#C2364A"
RANGES = {"1M": 31, "3M": 92, "6M": 183, "YTD": None, "1Y": 366, "3Y": 3 * 366, "5Y": 5 * 366, "Max": 0}
OVERLAYS = ["SMA 20", "SMA 50", "SMA 200", "EMA 9", "EMA 21", "Bollinger (20, 2)", "52-week high / low",
            "Pivot levels (monthly)"]
PANES = ["Volume", "RSI (14)", "MACD (12, 26, 9)", "Stochastic (14, 3)", "ATR (14)"]
OV_COL = {"SMA 20": SKY, "SMA 50": CHAMPAGNE, "SMA 200": BURGUNDY, "EMA 9": OLIVE, "EMA 21": SAPPHIRE}
TOOLS = {"displaylogo": False, "scrollZoom": True,
         "modeBarButtonsToAdd": ["drawline", "drawopenpath", "drawrect", "drawcircle", "eraseshape"],
         "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
         "toImageButtonOptions": {"format": "png", "scale": 2}}


@st.cache_data(ttl=300, show_spinner=False)
def _ohlc(sym: str, interval: str, demo: bool) -> pd.DataFrame:
    return T.get_ohlc(sym, interval)


def _data(sym: str, interval: str) -> tuple[pd.DataFrame, str]:
    df = _ohlc(sym, interval, state.demo_mode())
    if not df.empty:
        return df, "Yahoo Finance (adjusted OHLC)"
    h = live.history([sym], years=5)                     # demo / fallback: daily closes only
    if sym not in h.close:
        return pd.DataFrame(), ""
    d = T.from_close(h.close[sym], h.volume[sym] if sym in h.volume else None)
    if interval == "1W":
        d = T.resample(d, "W-FRI")
    elif interval == "1M":
        d = T.resample(d, "ME")
    return d, "closing prices only (offline snapshot: candles approximated from closes)"


def render(sym: str, key: str = "tc", name: str = "") -> None:
    tab_a, tab_b = st.tabs(["📈 Technical chart", "TradingView widget"])
    with tab_a:
        _native(sym, key, name)
    with tab_b:
        _tradingview(sym, key)


def _native(sym: str, key: str, name: str) -> None:
    c = st.columns([2.2, 3, 1.6])
    intervals = ["15m", "1h", "1D", "1W", "1M"] if not state.demo_mode() else ["1D", "1W", "1M"]
    interval = c[0].segmented_control("Interval", intervals, default="1D", key=f"{key}_iv") or "1D"
    rng = c[1].segmented_control("Range", list(RANGES), default="1Y", key=f"{key}_rg") or "1Y"
    ctype = c[2].selectbox("Chart type", ["Candles", "Heikin-Ashi", "OHLC bars", "Line", "Area"], key=f"{key}_ct")
    c = st.columns([3, 3, 1.4, 1.4])
    ovs = c[0].multiselect("Overlays", OVERLAYS, default=["SMA 50", "SMA 200"], key=f"{key}_ov")
    panes = c[1].multiselect("Indicator panes", PANES, default=["Volume", "RSI (14)"], key=f"{key}_pn")
    logy = c[2].toggle("Log scale", key=f"{key}_log")
    comp = c[3].toggle("vs Nifty 50", key=f"{key}_cmp", help="Overlay the Nifty 50, rebased to the stock's price "
                                                             "at the start of the range.")
    in_aed = False
    if not C.is_inr():
        in_aed = st.toggle("Show prices in AED (each day at that day's rate)", key=f"{key}_aed",
                           help="Technical levels are normally read in rupees, the currency the stock trades in. "
                                "Converting to AED mixes the rupee's own moves into the pattern.")

    with st.spinner("Loading price bars…"):
        df, src = _data(sym, interval)
    if df.empty or len(df) < 5:
        st.info("No price bars available for this stock right now.")
        return
    if in_aed:
        fxh = live.fx_history(df.index.min().date() - timedelta(days=10))
        f = fxh.reindex(df.index.normalize()).ffill().bfill().values
        for col_ in ("Open", "High", "Low", "Close"):
            df[col_] = df[col_] / f
    cur = "AED" if in_aed else "₹"

    # indicators on the full history, then cut to the visible range (so a 200-day average is valid at once)
    cl = df["Close"]
    ind = {o: None for o in ovs}
    end = df.index.max()
    days = RANGES[rng]
    if rng == "YTD":
        start = pd.Timestamp(end.year, 1, 1)
    elif days:
        start = end - pd.Timedelta(days=days)
    else:
        start = df.index.min()
    vis = df.loc[start:]
    if len(vis) < 3:
        vis = df.tail(60)
    plot_df = T.heikin_ashi(df).loc[vis.index] if ctype == "Heikin-Ashi" else vis

    rows = 1 + len(panes)
    heights = [0.62] + [0.38 / max(len(panes), 1)] * len(panes) if panes else [1.0]
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.025, row_heights=heights)
    x = plot_df.index
    if ctype in ("Candles", "Heikin-Ashi"):
        fig.add_trace(go.Candlestick(x=x, open=plot_df["Open"], high=plot_df["High"], low=plot_df["Low"],
                                     close=plot_df["Close"], name=sym, increasing=dict(line=dict(color=UP), fillcolor=UP),
                                     decreasing=dict(line=dict(color=DOWN), fillcolor=DOWN)), row=1, col=1)
    elif ctype == "OHLC bars":
        fig.add_trace(go.Ohlc(x=x, open=plot_df["Open"], high=plot_df["High"], low=plot_df["Low"], close=plot_df["Close"],
                              name=sym, increasing=dict(line=dict(color=UP)), decreasing=dict(line=dict(color=DOWN))),
                      row=1, col=1)
    else:
        fig.add_trace(go.Scatter(x=x, y=plot_df["Close"], name=sym, line=dict(color=NAVY, width=2),
                                 fill="tozeroy" if ctype == "Area" else None, fillcolor="rgba(20,48,107,.10)"),
                      row=1, col=1)
    for o in ovs:
        if o.startswith(("SMA", "EMA")):
            n = int(o.split()[1])
            s = (T.sma if o.startswith("SMA") else T.ema)(cl, n).loc[vis.index]
            fig.add_trace(go.Scatter(x=s.index, y=s, name=o, line=dict(color=OV_COL[o], width=1.6)), row=1, col=1)
        elif o.startswith("Bollinger"):
            up, mid, lo = (b.loc[vis.index] for b in T.bollinger(cl))
            fig.add_trace(go.Scatter(x=up.index, y=up, name="Bollinger upper", line=dict(color=MUTED, width=1)), row=1, col=1)
            fig.add_trace(go.Scatter(x=lo.index, y=lo, name="Bollinger lower", line=dict(color=MUTED, width=1),
                                     fill="tonexty", fillcolor="rgba(168,175,192,.12)"), row=1, col=1)
            fig.add_trace(go.Scatter(x=mid.index, y=mid, name="Bollinger mid", line=dict(color=MUTED, width=1, dash="dot")),
                          row=1, col=1)
        elif o.startswith("52-week"):
            yr = df.loc[end - pd.Timedelta(days=365):]
            for lvl, lab_ in ((yr["High"].max(), "52-wk high"), (yr["Low"].min(), "52-wk low")):
                fig.add_hline(y=lvl, line=dict(color=INK_SOFT, width=1, dash="dash"), row=1, col=1,
                              annotation_text=f"{lab_} {lvl:,.2f}", annotation_position="top left",
                              annotation_font=dict(size=10, color=INK_SOFT))
        elif o.startswith("Pivot"):
            for lab_, lvl in T.pivots(df if interval not in ("15m", "1h") else T.resample(df, "D")).items():
                fig.add_hline(y=lvl, line=dict(color=CHAMPAGNE if lab_ == "Pivot" else (EMERALD if lab_[0] == "S" else BURGUNDY),
                                               width=1, dash="dot"), row=1, col=1,
                              annotation_text=f"{lab_} {lvl:,.2f}", annotation_position="right",
                              annotation_font=dict(size=10))
    if comp:
        nf, _ = _data("^NSEI", interval if interval in ("1D", "1W", "1M") else "1D")
        if not nf.empty:
            n_ = nf["Close"].reindex(vis.index, method="ffill").dropna()
            if len(n_):
                base = vis["Close"].loc[n_.index[0]]
                fig.add_trace(go.Scatter(x=n_.index, y=n_ / n_.iloc[0] * base, name="Nifty 50 (rebased)",
                                         line=dict(color=MUTED, width=1.6, dash="dot")), row=1, col=1)

    r = 2
    for p in panes:
        if p == "Volume":
            colors = [UP if c_ >= o_ else DOWN for c_, o_ in zip(vis["Close"], vis["Open"])]
            fig.add_trace(go.Bar(x=vis.index, y=vis["Volume"], name="Volume", marker_color=colors, opacity=.55), row=r, col=1)
            fig.add_trace(go.Scatter(x=vis.index, y=df["Volume"].rolling(20).mean().loc[vis.index], name="Vol MA 20",
                                     line=dict(color=CHAMPAGNE, width=1.3)), row=r, col=1)
        elif p.startswith("RSI"):
            rs = T.rsi(cl).loc[vis.index]
            fig.add_trace(go.Scatter(x=rs.index, y=rs, name="RSI 14", line=dict(color=SAPPHIRE, width=1.6)), row=r, col=1)
            fig.add_hrect(y0=30, y1=70, fillcolor="rgba(47,93,184,.06)", line_width=0, row=r, col=1)
            for lvl in (30, 70):
                fig.add_hline(y=lvl, line=dict(color=MUTED, width=1, dash="dot"), row=r, col=1)
            fig.update_yaxes(range=[0, 100], row=r, col=1)
        elif p.startswith("MACD"):
            m, sg, hist = (z.loc[vis.index] for z in T.macd(cl))
            fig.add_trace(go.Bar(x=hist.index, y=hist, name="MACD hist",
                                 marker_color=[UP if v >= 0 else DOWN for v in hist.fillna(0)], opacity=.5), row=r, col=1)
            fig.add_trace(go.Scatter(x=m.index, y=m, name="MACD", line=dict(color=NAVY, width=1.5)), row=r, col=1)
            fig.add_trace(go.Scatter(x=sg.index, y=sg, name="Signal", line=dict(color=CHAMPAGNE, width=1.3)), row=r, col=1)
        elif p.startswith("Stochastic"):
            k, d = (z.loc[vis.index] for z in T.stochastic(df))
            fig.add_trace(go.Scatter(x=k.index, y=k, name="%K", line=dict(color=NAVY, width=1.4)), row=r, col=1)
            fig.add_trace(go.Scatter(x=d.index, y=d, name="%D", line=dict(color=CHAMPAGNE, width=1.2)), row=r, col=1)
            for lvl in (20, 80):
                fig.add_hline(y=lvl, line=dict(color=MUTED, width=1, dash="dot"), row=r, col=1)
            fig.update_yaxes(range=[0, 100], row=r, col=1)
        elif p.startswith("ATR"):
            a = T.atr(df).loc[vis.index]
            fig.add_trace(go.Scatter(x=a.index, y=a, name="ATR 14", line=dict(color=BURGUNDY, width=1.4)), row=r, col=1)
        fig.update_yaxes(title_text=p.split(" (")[0], title_font=dict(size=11), row=r, col=1)
        r += 1

    breaks = [dict(bounds=["sat", "mon"])]
    if interval in ("15m", "1h"):
        breaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))
    if interval in ("15m", "1h", "1D"):
        fig.update_xaxes(rangebreaks=breaks)
    fig.update_xaxes(showspikes=True, spikemode="across", spikesnap="cursor", spikethickness=1, spikecolor=INK_SOFT,
                     rangeslider_visible=False, showgrid=True, gridcolor="#F3EFE6")
    fig.update_yaxes(showspikes=True, spikemode="across", spikethickness=1, spikecolor=INK_SOFT, side="right",
                     gridcolor="#F3EFE6")
    fig.update_yaxes(type="log" if logy else "linear", title_text=cur, row=1, col=1)
    last, prev = float(vis["Close"].iloc[-1]), float(vis["Close"].iloc[-2])
    chg = last / prev - 1
    fig.update_layout(
        height=520 + 150 * len(panes), dragmode="pan", hovermode="x unified", showlegend=True,
        title=dict(y=.985, yanchor="top", text=f"{html.escape(name or sym)} · {T.INTERVALS[interval][2]} · last {cur}{' ' if cur == 'AED' else ''}"
                        f"{last:,.2f} <span style='color:{UP if chg >= 0 else DOWN}'>{chg:+.2%}</span>"),
        newshape=dict(line=dict(color=CHAMPAGNE, width=2), fillcolor="rgba(194,145,62,.12)"),
        legend=dict(orientation="h", y=1.0, yanchor="bottom", x=1, xanchor="right", font=dict(size=11),
                    bgcolor="rgba(0,0,0,0)"),
        margin=dict(l=10, r=10, t=95, b=10))
    st.plotly_chart(fig, width="stretch", config=TOOLS, key=f"{key}_fig")
    st.caption("✏️ **Tools (top-right of the chart):** draw trend lines, free-hand paths, rectangles and circles; the "
               "eraser removes a selected drawing. Drag to pan, scroll to zoom, double-click to reset, camera icon to "
               f"save a picture. Data: {src}. Drawings are not saved between visits.")

    _summary(df if interval not in ("15m", "1h") else df, interval)


def _gauge(title: str, sc: dict) -> go.Figure:
    v = sc["score"]
    fig = go.Figure(go.Indicator(
        mode="gauge", value=v, domain=dict(x=[0, 1], y=[0, 1]),
        gauge=dict(axis=dict(range=[-1, 1], tickvals=[-1, -.5, 0, .5, 1],
                             ticktext=["Strong sell", "Sell", "Neutral", "Buy", "Strong buy"], tickfont=dict(size=9)),
                   bar=dict(color="rgba(0,0,0,0)", thickness=0),
                   steps=[dict(range=[-1, -.5], color="#F2C4CC"), dict(range=[-.5, -.1], color="#F9DFE3"),
                          dict(range=[-.1, .1], color="#F3EFE6"), dict(range=[.1, .5], color="#DDF3EA"),
                          dict(range=[.5, 1], color="#B9E6D2")],
                   threshold=dict(line=dict(color=NAVY, width=6), thickness=1, value=v))))
    fig.update_layout(height=170, margin=dict(l=30, r=30, t=18, b=0))
    return fig


def _summary(df: pd.DataFrame, interval: str) -> None:
    sg = T.signals(df)
    st.markdown(f"#### Technical summary · {T.INTERVALS[interval][2].lower()} bars")
    g = st.columns(3)
    for col, (t, sc) in zip(g, [("Oscillators", sg["osc_score"]), ("Summary", sg["all"]),
                                ("Moving averages", sg["ma_score"])]):
        clr = UP if sc["score"] > .1 else DOWN if sc["score"] < -.1 else INK_SOFT
        col.markdown(f'<div style="text-align:center;font-size:.8rem;color:{INK_SOFT};letter-spacing:.06em;'
                     f'text-transform:uppercase">{t}</div><div style="text-align:center;font-family:Playfair Display,'
                     f'serif;font-size:1.25rem;font-weight:700;color:{clr}">{sc["label"]}</div>', unsafe_allow_html=True)
        col.plotly_chart(_gauge(t, sc), width="stretch", config={"displayModeBar": False, "staticPlot": True})
        col.markdown(f'<div style="text-align:center;font-size:.8rem;color:{INK_SOFT};margin-top:-.6rem">'
                     f'<span style="color:{UP};font-weight:700">Buy {sc["buy"]}</span> · Neutral {sc["neutral"]} · '
                     f'<span style="color:{DOWN};font-weight:700">Sell {sc["sell"]}</span></div>', unsafe_allow_html=True)
    if sg["notes"]:
        st.markdown('<div class="card" style="margin-top:.6rem">' + "".join(
            f'<div style="font-size:.88rem;margin:.2rem 0">• {html.escape(n)}</div>' for n in sg["notes"]) + "</div>",
                    unsafe_allow_html=True)
    with st.expander("Indicator details"):
        a, b = st.columns(2)
        a.dataframe(pd.DataFrame(sg["osc"], columns=["Oscillator", "Value", "Signal"]), hide_index=True, width="stretch",
                    column_config={"Value": st.column_config.NumberColumn(format="%.2f")})
        b.dataframe(pd.DataFrame(sg["ma"], columns=["Moving average", "Value", "Signal"]), hide_index=True,
                    width="stretch", column_config={"Value": st.column_config.NumberColumn(format="%.2f")})
    st.caption("How to read it: each indicator votes Buy, Neutral or Sell on the latest bar (price above a moving "
               "average = Buy; RSI below 30 = Buy, above 70 = Sell; MACD above its signal line = Buy …), the same way "
               "TradingView's technical rating works. Educational only — technical signals are not advice, and the "
               "app's portfolio is built from the fundamental and risk checkpoints, not from these votes.")


def _tradingview(sym: str, key: str) -> None:
    import streamlit.components.v1 as components

    ex = st.segmented_control("Exchange", ["BSE", "NSE"], default="BSE", key=f"{key}_tvx",
                              help="TradingView's free embedded charts carry BSE prices; NSE data is licensed and "
                                   "usually shows 'symbol isn't available here'. BSE and NSE prices differ by paise.") or "BSE"
    idx = {"^NSEI": "NSE:NIFTY", "^BSESN": "BSE:SENSEX", "^NSEBANK": "NSE:BANKNIFTY", "^CNXIT": "NSE:CNXIT"}
    tv_sym = idx.get(sym) or f"{ex}:{sym.replace('&', '_').replace('-', '_')}"
    cfg = ('{"width": "100%%", "height": 630, "symbol": "%s", "interval": "D", "timezone": "Asia/Kolkata", "theme": "light", '
           '"style": "1", "locale": "en", "withdateranges": true, "allow_symbol_change": true, '
           '"hide_side_toolbar": false, "details": true, "calendar": false, '
           '"studies": ["STD;RSI", "STD;MACD"], "support_host": "https://www.tradingview.com"}') % tv_sym
    components.html(
        f'<div class="tradingview-widget-container" style="height:630px;width:100%">'
        f'<div class="tradingview-widget-container__widget" style="height:630px;width:100%"></div>'
        f'<script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>'
        f'{cfg}</script></div>', height=660)
    st.caption(f"The full TradingView chart with its own drawing tools and 100+ indicators, served by TradingView "
               f"({tv_sym}). Needs an internet connection; TradingView's data and terms apply.")
