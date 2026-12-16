"""'How it works' — the investor's journey as a flow chart, a screening funnel and the 17-stage detail."""
from __future__ import annotations

import html

import streamlit as st

from ui.theme import ramp

# (phase, title, you do, we do, you get, [(page path, link text)])
STEPS = [
    ("Plan", "Tell us about you",
     "Answer 8 quick questions: goal, horizon, budget (AED or ₹), how you'd react to a fall, and a theme.",
     "Score your risk appetite and turn it into hard limits on volatility, drawdown and position sizes.",
     "Risk profile + Investment Policy Statement (PDF)", [("profile", "Investor Profile")]),
    ("Plan", "Read the market",
     "Glance at the verdict: is now a supportive, neutral or cautious time?",
     "Track the Nifty trend, India VIX, the rupee vs the dirham, sector momentum and RBI rates and inflation.",
     "Supportive / Neutral / Cautious verdict", [("macro", "Market & Macro")]),
    ("Plan", "Scan the whole market",
     "Open any stock's scorecard, charts and fundamentals if you want to dig in.",
     "Run all ~2,600 NSE stocks through a 10-stage funnel: liquidity, NRI eligibility, theme, risk, return, "
     "fundamentals and valuation.",
     "A ranked shortlist with traffic lights", [("funnel", "Funnel"), ("scorecards", "Scorecards")]),
    ("Build", "Build & tailor",
     "Pick a strategy (or keep our default for your profile); swap, lock or exclude any stock.",
     "Optimise the mix and convert your budget into whole shares, within sector and stock limits.",
     "Your portfolio: stocks, weights, share counts", [("build", "Build"), ("customise", "Customise")]),
    ("Test", "Prove it before you invest",
     "See the worst case in your currency and decide if you can live with it.",
     "Check diversification, replay 2008 and COVID, shock the rupee, run 10,000 Monte Carlo paths and "
     "a walk-forward backtest with costs and NRI tax.",
     "Pass / fail gates and the worst case", [("risk", "Risk"), ("stress", "Stress"), ("backtest", "Backtest")]),
    ("Own", "Invest, monitor, rebalance",
     "Fund a paper portfolio, follow it live and approve suggested trades.",
     "Split your P&L into stock-price and currency effects; suggest a trade only when the benefit beats "
     "costs and TDS.",
     "Decision checklist + PDF reports", [("portfolio", "My Portfolio"), ("monitoring", "Monitoring"),
                                          ("decision", "Decision")]),
]

FUNNEL = [("~2,600", "NSE stocks"), ("Liquid & clean", "data + trading volume"), ("NRI-eligible", "PIS rules"),
          ("On-theme", "your chosen theme"), ("Risk & return", "fits your profile"), ("Fundamentals", "quality & value"),
          ("Top ranked", "composite score"), ("10–25", "your portfolio")]


def how_it_works() -> None:
    st.markdown("### How it works")
    st.markdown('<div class="page-sub" style="margin:-.2rem 0 .9rem">Six steps from "I have some dirhams to invest" '
                'to a tested, monitored portfolio. You decide at every step; the app does the heavy lifting. '
                'Click a link to jump straight to that step.</div>', unsafe_allow_html=True)
    cards = []
    for i, (ph, t, you, we, get, links) in enumerate(STEPS, 1):
        lk = "<br>".join(f'<a class="flow-link" href="{p}" target="_self">{html.escape(n)} →</a>' for p, n in links)
        cards.append(
            f'<div class="flow-step"><div class="flow-num"><span class="n">{i}</span><span class="ph">{ph}</span></div>'
            f'<div class="flow-t">{html.escape(t)}</div>'
            f'<div class="flow-row"><b>You:</b> {html.escape(you)}</div>'
            f'<div class="flow-row"><b>We:</b> {html.escape(we)}</div>'
            f'<div class="flow-out"><span>✓ {html.escape(get)}</span><div>{lk}</div></div></div>')
    st.markdown(f'<div class="flow">{"".join(cards)}</div>', unsafe_allow_html=True)

    cols = ramp(len(FUNNEL))
    strip = "".join(
        f'<div style="background:{c};color:#FFFFFF;flex:{len(FUNNEL) - i + 2}"><b>{html.escape(a)}</b>'
        f'<span style="opacity:.85">{html.escape(b)}</span></div>'
        for i, (c, (a, b)) in enumerate(zip(cols, FUNNEL)))
    st.markdown('<div class="eyebrow" style="margin-top:.6rem">Step 3 in detail · from the whole market to your portfolio</div>'
                f'<div class="funnel-strip">{strip}</div>', unsafe_allow_html=True)

    with st.expander("See the full 17-stage process behind these six steps"):
        from core.methodology import STAGES

        group = {1: 1, 2: 2, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 10: 3, 9: 5, 11: 4, 12: 4, 13: 5, 14: 5, 15: 5,
                 16: 6, 17: 6}
        rows = "".join(
            f'<tr><td style="padding:.45rem .5rem"><span class="chip neutral">Step {group.get(n, "")}</span></td>'
            f'<td style="padding:.45rem .5rem;font-weight:700;white-space:nowrap">{n:02d} · {html.escape(name)}</td>'
            f'<td style="padding:.45rem .5rem;color:#5B6478;font-size:.84rem">{html.escape(how)}</td>'
            f'<td style="padding:.45rem .5rem;font-size:.82rem;white-space:nowrap">{html.escape(page)}</td></tr>'
            for n, name, page, how in STAGES)
        st.markdown('<div style="overflow-x:auto"><table style="width:100%;border-collapse:collapse">'
                    '<tr style="text-align:left;font-size:.75rem;color:#C2913E;letter-spacing:.08em">'
                    '<th>STEP</th><th>STAGE</th><th>WHAT HAPPENS</th><th>WHERE</th></tr>'
                    + rows.replace("<tr>", '<tr style="border-top:1px solid #ECE6DA">') + "</table></div>",
                    unsafe_allow_html=True)
