"""Methodology — every stage and checkpoint (1–106) of the brief mapped to where and how the app implements it."""
import pandas as pd
import streamlit as st

from core import methodology as MD
from ui.components import footer, kpi, page_header

page_header("Methodology", "Every stage of the Decision Flowchart and every numbered checkpoint (1–106), mapped to where "
            "the app implements it and the formula used.", eyebrow="Decide · for the examiner")

cps = pd.DataFrame(MD.CHECKPOINTS, columns=["#", "Checkpoint", "Where in the app", "Formula / method", "Status"])
k = st.columns(4)
with k[0]:
    kpi("Stages covered", f"{len(MD.STAGES)}/17", "each has its own page or section")
with k[1]:
    kpi("Checkpoints implemented", f"{(cps['Status'] == '✅').sum()}/106", "full implementation")
with k[2]:
    kpi("Partial / proxy", f"{(cps['Status'] == '◐').sum()}", "see notes in the table")
with k[3]:
    kpi("Not applicable", f"{(cps['Status'] == '➖').sum()}", "single-country, direct equities")

tab1, tab2, tab3, tab4 = st.tabs(["17 stages", "Checkpoints 1–106", "Phase A & monitoring", "Conventions & sources"])
with tab1:
    st.dataframe(pd.DataFrame(MD.STAGES, columns=["Stage", "Name", "Where", "How"]), hide_index=True, width="stretch",
                 column_config={"How": st.column_config.TextColumn(width="large")}, height=640)
with tab2:
    c1, c2 = st.columns([2, 3])
    phase = c1.selectbox("Phase", ["All"] + [t for t, _, _ in MD.PHASES])
    q = c2.text_input("Search", placeholder="e.g. drawdown, beta, TDS…")
    v = cps
    if phase != "All":
        lo, hi = next((a, b) for t, a, b in MD.PHASES if t == phase)
        v = v[(v["#"] >= lo) & (v["#"] <= hi)]
    if q:
        v = v[v.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
    st.dataframe(v, hide_index=True, width="stretch", height=640,
                 column_config={"Formula / method": st.column_config.TextColumn(width="large"),
                                "#": st.column_config.NumberColumn(width="small")})
with tab3:
    st.markdown("#### Phase A — the investment foundation (output: the IPS)")
    st.dataframe(pd.DataFrame(MD.PHASE_A, columns=["Checkpoint", "Implementation", "Status"]), hide_index=True,
                 width="stretch")
    st.markdown("#### Post-investment monitoring (brief section 10)")
    st.dataframe(pd.DataFrame(MD.MONITORING, columns=["Area", "Rule", "Status"]), hide_index=True, width="stretch")
with tab4:
    st.markdown("""
- **Prices:** daily dividend/split-adjusted (total-return) closes from Yahoo Finance (`.NS`); live quotes from Angel One
  SmartAPI when connected (read-only), else Yahoo (delayed), else the offline demo snapshot.
- **Returns:** simple daily returns; annualised ×252 (mean) and ×√252 (volatility); monthly returns for the median,
  consistency and capture ratios.
- **Risk-free rate:** Indian 91-day T-bill, `config/app.yaml`.
- **Covariance:** Ledoit–Wolf shrinkage. **Expected returns:** shrunk history blended with CAPM (never raw means).
- **Currency:** all money in AED; FX = INR per AED (Yahoo AEDINR=X, or USDINR ÷ 3.6725). P&L split into
  price effect q·(P₁−P₀)/FX₀ and currency effect q·P₁·(1/FX₁ − 1/FX₀).
- **Costs & NRI tax:** `config/tax_and_costs.yaml` (verify current rates).
- **Data quality guard:** a >150% one-day move is treated as corrupt data (impossible under exchange circuit limits).
- **Every checkpoint decides:** 🟢 Proceed · 🟡 Investigate · 🟠 Reduce · 🔴 Reject, with thresholds in
  `config/thresholds.yaml` by risk profile and horizon.
- **Tests:** `tests/` — every metric checked against hand-calculable examples (e.g. the brief's Sharpe 0.53).
""")
st.download_button("Download METHODOLOGY.md", MD.to_markdown().encode("utf-8"), file_name="METHODOLOGY.md",
                   mime="text/markdown")
footer()
