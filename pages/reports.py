"""Reports — downloadable PDFs: client report, portfolio report and equity research reports."""
import streamlit as st

from core import currency as C
from core import state
from ui import reports as REP
from ui.components import footer, page_header

page_header("Reports", "Polished PDF reports to keep, print or share — in the currency you're viewing "
            f"(currently <b>{C.view()}</b>).", eyebrow="Decide · Downloads")

plan = state.get("portfolio_plan")
cards = [("Client report", "For you, in plain English", "Your plan on one page, your profile, why each stock is there, "
          "the range of outcomes (Monte Carlo), past crises replayed, costs and NRI tax worked on your amount, what to "
          "look at now, and a glossary.", "client"),
         ("Portfolio report", "For analysts and reviewers", "Key takeaways, holdings and characteristics, 5-year history "
          "vs the benchmark, risk decomposition, VaR, correlations, stress tests, Monte Carlo, backtest, news on every "
          "holding, macro sensitivity and suggested actions.", "portfolio"),
         ("Research report", "One stock, in depth", "Key takeaways, price and drawdowns, full financial statements, "
          "peer comparison, valuation with a DCF sensitivity grid, every checkpoint, risk, news & sentiment, macro "
          "sensitivity and a technical snapshot.", "research")]
cols = st.columns(3)
for col, (title, who, what, key) in zip(cols, cards):
    with col:
        st.markdown(f'<div class="card kpi" style="min-height:215px"><div class="eyebrow">{who}</div>'
                    f'<div class="page-title" style="font-size:1.35rem">{title}</div>'
                    f'<div class="page-sub" style="font-size:.88rem">{what}</div></div>', unsafe_allow_html=True)
        if key == "research":
            st.caption("Open any stock's scorecard and click **Prepare research report**.")
            if st.button("Go to Stock Scorecards →", key="go_sc", width="stretch"):
                st.switch_page("pages/scorecards.py")
            continue
        if not plan:
            st.caption("Build and save a portfolio plan first.")
            if st.button("Build my portfolio →", key=f"go_{key}", width="stretch"):
                st.switch_page("pages/build.py")
            continue
        k = f"{key}_pdf_{C.view()}"
        if st.button(f"Prepare {title.lower()}", key=f"mk_{key}", width="stretch", type="secondary"):
            with st.spinner(f"Writing your {title.lower()}…"):
                try:
                    st.session_state[k] = (REP.client_report if key == "client" else REP.portfolio_report)()
                except Exception as e:
                    st.error(f"Couldn't build the report: {e}")
        if st.session_state.get(k):
            st.download_button(f"⬇ Download {title.lower()}", st.session_state[k],
                               file_name=f"{key}_report_{C.view()}.pdf", mime="application/pdf", type="primary",
                               width="stretch", key=f"dl_{key}")

st.caption("Reports use the latest results saved by each page (stress tests, backtest, risk). Run those pages first for "
           "the fullest report. Switch the AED / INR toggle at the top to get the report in the other currency.")
footer()
