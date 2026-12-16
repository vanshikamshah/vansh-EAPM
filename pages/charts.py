"""Technical Charts — TradingView-style charting for any NSE stock or index, for investors who like to do
their own technical analysis."""
import pandas as pd
import streamlit as st

from core import state
from core.universe import build_universe
from ui import tech_chart as TC
from ui.components import footer, page_header

page_header("Technical Charts", "Candles, indicators and drawing tools for any NSE stock or index — do your own "
            "technical analysis alongside the app's fundamental and risk checks.", eyebrow="Plan · Analysis tools")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _uni(demo: bool) -> pd.DataFrame:
    return build_universe()


u = _uni(state.demo_mode()).sort_values("symbol")
INDICES = {"^NSEI": "Nifty 50 (index)", "^BSESN": "Sensex (index)", "^NSEBANK": "Nifty Bank (index)",
           "^CNXIT": "Nifty IT (index)"}
names = {**INDICES, **dict(zip(u["symbol"], u["symbol"] + " — " + u["name"]))}
plan = state.get("portfolio_plan") or {}
mine = list((plan.get("weights") or {}).keys())
opts = list(INDICES) + mine + [s for s in u["symbol"] if s not in mine]
default = state.get("chart_symbol") or (mine[0] if mine else "RELIANCE")
c1, c2 = st.columns([3, 2])
sym = c1.selectbox("Stock or index", opts, index=opts.index(default) if default in opts else 0,
                   format_func=lambda s: names.get(s, s))
if mine:
    pick = c2.selectbox("…or one of your holdings", ["—"] + mine)
    if pick != "—" and pick != sym:
        state.set("chart_symbol", pick)
        st.rerun()
state.set("chart_symbol", sym)
TC.render(sym, key=f"ch_{sym}", name=names.get(sym, sym).split(" — ")[-1])
if not sym.startswith("^"):
    if st.button("Open the full scorecard for this stock →"):
        state.set("scorecard_symbol", sym)
        st.switch_page("pages/scorecards.py")
footer()
