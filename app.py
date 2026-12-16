"""NRI Portfolio Studio — Streamlit entry point.

Run:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="NRI Portfolio Studio", page_icon=":material/donut_large:",
                   layout="wide", initial_sidebar_state="expanded")

from ui import sidebar, theme  # noqa: E402  (after set_page_config)

theme.inject()
st.logo("assets/logo.svg", size="large", icon_image="assets/mark.svg")

P = "pages/"
pages = {
    "": [st.Page(P + "home.py", title="Home", icon=":material/home:", default=True)],
    "Plan": [
        st.Page(P + "profile.py", title="Investor Profile & IPS", icon=":material/person:"),
        st.Page(P + "macro.py", title="Market & Macro", icon=":material/public:"),
        st.Page(P + "funnel.py", title="Universe Funnel", icon=":material/filter_alt:"),
        st.Page(P + "scorecards.py", title="Stock Scorecards", icon=":material/fact_check:"),
        st.Page(P + "charts.py", title="Technical Charts", icon=":material/candlestick_chart:"),
        st.Page(P + "news.py", title="News & Sentiment", icon=":material/newspaper:"),
    ],
    "Build": [
        st.Page(P + "build.py", title="Build Portfolio", icon=":material/construction:"),
        st.Page(P + "customise.py", title="Customise", icon=":material/tune:"),
    ],
    "Test": [
        st.Page(P + "risk.py", title="Risk & Validation", icon=":material/shield:"),
        st.Page(P + "stress.py", title="Stress Tests", icon=":material/thunderstorm:"),
        st.Page(P + "backtest.py", title="Backtest", icon=":material/history:"),
    ],
    "Own": [
        st.Page(P + "portfolio.py", title="My Portfolio", icon=":material/account_balance_wallet:"),
        st.Page(P + "monitoring.py", title="Monitoring & Rebalancing", icon=":material/monitor_heart:"),
    ],
    "Decide": [
        st.Page(P + "decision.py", title="Decision & Checklist", icon=":material/gavel:"),
        st.Page(P + "reports.py", title="Reports (PDF)", icon=":material/picture_as_pdf:"),
        st.Page(P + "methodology.py", title="Methodology", icon=":material/menu_book:"),
    ],
    "Settings": [
        st.Page(P + "data_centre.py", title="Data & connections", icon=":material/cable:"),
    ],
}

if "investor_profile" not in st.session_state:      # restore a saved profile on first load
    from core.profile import load as _load_profile

    _p = _load_profile()
    st.session_state.investor_profile = _p.to_state() if _p else None
if "portfolio_plan" not in st.session_state:        # restore the saved plan too
    from core.plan_store import load_plan as _load_plan

    st.session_state.portfolio_plan = _load_plan()
    if "strategy_overrides" not in st.session_state:   # the saved plan's strategy tweaks come back with it
        st.session_state.strategy_overrides = dict((st.session_state.portfolio_plan or {}).get("strategy") or {})

nav = st.navigation(pages)
sidebar.render()
from ui.paper_ctx import auto_check_if_due  # noqa: E402

auto_check_if_due()          # Section 13: run the scheduled check on open if one is due
nav.run()
