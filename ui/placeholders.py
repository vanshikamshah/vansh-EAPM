"""Content for pages that arrive in later phases (keeps navigation complete from Phase 1)."""
from ui.components import coming_soon, footer, page_header

PAGES = {
    "profile": ("Plan", "Investor Profile & IPS", "Tell us your goal, horizon and risk — get your Investment Policy Statement.", 3,
                ["NRE / NRO account, country, AED amount and monthly top-up",
                 "Objective, horizon and an 8-question risk questionnaire → Conservative / Moderate / Aggressive",
                 "Theme, constraints, benchmark, monitoring frequency and approval mode",
                 "Downloadable IPS (PDF)"]),
    "funnel": ("Plan", "Universe Funnel", "From every NSE stock to a shortlist of ~40, stage by stage.", 2,
               ["10 screening stages with counts at each step", "Drill into who dropped out and why",
                "Traffic-light decision per stock: Proceed / Investigate / Reduce / Reject"]),
    "scorecards": ("Plan", "Stock Scorecards", "Every checkpoint metric for any stock, explained.", 2,
                   ["Return, risk, distribution, beta/alpha, fundamentals and risk-adjusted ratios",
                    "Price vs benchmark, drawdown and return-histogram charts",
                    "Notes for competitive position and future catalysts (checkpoints 32–33)"]),
    "build": ("Build", "Build Portfolio", "The best return for your level of risk.", 3,
              ["Nine construction methods compared side by side", "Efficient frontier with your portfolio marked",
               "AED → INR → whole shares, with buy costs and leftover cash in AED"]),
    "customise": ("Build", "Customise", "You're in control: swap, lock, exclude or re-weight.", 4,
                  ["Instant before/after impact panel", "Theme-compliance check", "Every override logged"]),
    "risk": ("Test", "Risk & Validation", "Portfolio-level checks before you commit.", 4,
             ["VaR and expected shortfall in AED", "Capital allocation vs risk allocation",
              "Correlations, diversification ratio, effective number of bets"]),
    "stress": ("Test", "Stress Tests", "Could you live with the worst case?", 5,
               ["2008, 2013, 2016, 2020 and 2022 replays in AED", "Rupee −10% / −20% vs AED",
                "Monte Carlo fan chart over your horizon"]),
    "backtest": ("Test", "Backtest", "Walk-forward, no look-ahead, costs and NRI tax included.", 5,
                 ["Versus benchmark, equal weight and buy-and-hold", "Value of the cost-benefit trading rule"]),
    "portfolio": ("Own", "My Portfolio", "Live mark-to-market in AED.", 6,
                  ["Prices refresh every 60 s during NSE hours", "P&L split: stock price effect vs currency effect",
                   "Lots, trades and realised P&L after costs and TDS"]),
    "monitoring": ("Own", "Monitoring & Rebalancing", "Monitor often, trade only when it's worth it.", 6,
                   ["Weekly / monthly / quarterly checks", "Trades proposed only when benefit > total cost incl. TDS",
                    "Simulate the last N weeks for the class demo"]),
    "decision": ("Decide", "Decision & Checklist", "Approve, reject or reconstruct.", 7,
                 ["All gates summarised", "The 20-item checklist, auto-ticked", "The seven fundamental questions answered"]),
    "methodology": ("Decide", "Methodology", "Every checkpoint (1–106) mapped to the app, with formulas.", 7,
                    ["17 stages and Phases A–J", "Formulas and data sources"]),
}


def render(key: str) -> None:
    eyebrow, title, sub, phase, bullets = PAGES[key]
    page_header(title, sub, eyebrow=eyebrow)
    coming_soon(phase, title, bullets)
    footer()
