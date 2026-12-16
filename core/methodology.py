"""Mapping of the brief ('Investment Portfolio Construction – Decision Flowchart') to the app.

Single source for the Methodology page and METHODOLOGY.md. Status: ✅ implemented, ◐ partial / proxy,
➖ not applicable to this product (with the reason).
"""
from __future__ import annotations

# (stage no., stage name, page, how)
STAGES = [
    (1, "Investment Objective", "Investor Profile & IPS",
     "6-step onboarding: objective, horizon, 8-question risk score → profile, liquidity, constraints → IPS PDF."),
    (2, "Macroeconomic & Market Analysis", "Market & Macro",
     "Market regime (Nifty vs 200-day average), India VIX percentile, rupee trend, sector momentum, official RBI policy rates (live from rbi.org.in), MoSPI CPI & GDP releases, 10-year G-sec, World Bank history → Supportive/Neutral/Cautious."),
    (3, "Investment Universe", "Universe Funnel (stages 0–4)",
     "Entire NSE main board (EQ/BE, ~2,600) → data quality → liquidity → NRI eligibility → theme rules."),
    (4, "Individual Asset Return Analysis", "Stock Scorecards · Funnel stage 5", "Checkpoints 1–4."),
    (5, "Individual Asset Risk Analysis", "Stock Scorecards · Funnel stage 5", "Checkpoints 5–7, 10–14."),
    (6, "Return Distribution Analysis", "Stock Scorecards · Funnel stage 6", "Checkpoints 8–9; fat-left-tail flag."),
    (7, "Systematic Risk Analysis", "Stock Scorecards · Funnel stage 7", "Checkpoints 15–23."),
    (8, "Fundamental & Valuation Analysis", "Stock Scorecards · Funnel stage 8", "Checkpoints 24–33."),
    (9, "Cross-Asset Relationship Analysis", "Risk & Validation", "Checkpoints 34–44."),
    (10, "Risk-Adjusted Performance Analysis", "Funnel stage 9 · Scorecards", "Checkpoints 45–52 → composite score, tilted 10% by news sentiment (red flags → 🟡)."),
    (11, "Portfolio Construction", "Build Portfolio · Customise", "Checkpoints 53–56, 65; AED → whole shares."),
    (12, "Portfolio Optimization", "Build Portfolio", "Checkpoints 57–64; constrained efficient frontier."),
    (13, "Portfolio-Level Risk Validation", "Risk & Validation", "Checkpoints 66–82; validation gate."),
    (14, "Scenario Analysis & Stress Testing", "Stress Tests", "Checkpoints 83–94; survival question."),
    (15, "Backtesting & Robustness", "Backtest · Stress Tests (Monte Carlo)", "Checkpoints 95–106."),
    (16, "Final Investment Decision", "Decision & Checklist", "All gates → Approve / Reconstruct / Reject; 20-item checklist; seven questions."),
    (17, "Continuous Monitoring & Rebalancing", "My Portfolio · Monitoring & Rebalancing",
     "SQLite paper portfolio, live M2M in AED (price vs FX), scheduled checks, cost-benefit trades incl. NRI TDS, simulate N weeks."),
]

PHASE_A = [
    ("Investment objective", "Profile step 2 (Growth / Income / Capital preservation / Balanced) → IPS §2", "✅"),
    ("Risk tolerance", "8-question score 0–100 → Conservative/Moderate/Aggressive; stated loss tolerance; override with warning", "✅"),
    ("Time horizon", "<1y (warning), 1–3, 3–5, 5+ years; tightens/loosens drawdown & volatility limits", "✅"),
    ("Return objective", "'Best expected return for your level of risk' → frontier point by profile", "✅"),
    ("Liquidity", "AED amount and timing → IPS; checked against the worst stress case", "✅"),
    ("Benchmark", "Auto-suggested per theme (Nifty 50/500, sector indices), editable; all comparisons in AED", "✅"),
    ("Economic environment", "Market & Macro page (stage 02)", "✅"),
    ("Investment constraints", "Stocks 10–25, weight 2–10%, sector ≤30%, small-cap cap by profile, exclusions; long-only, no leverage (PIS); currency = INR→AED shown everywhere", "✅"),
]

# (no., name, where, how / formula, status)
CHECKPOINTS = [
    # Phase B — individual asset statistics
    (1, "Mean return", "Scorecards; funnel stage 5", "R̄ = mean(r_daily) × 252", "✅"),
    (2, "CAGR", "Scorecards; funnel", "(P_end/P_start)^(252/N) − 1", "✅"),
    (3, "Expected return", "Build (μ)", "μ = ½·[0.3·μ_hist + 0.7·μ_benchmark] + ½·[r_f + β·ERP]", "✅"),
    (4, "Median return", "Scorecards", "Median of monthly returns", "✅"),
    (5, "Variance", "Scorecards", "var(r_daily) × 252", "✅"),
    (6, "Standard deviation", "Scorecards; funnel limit", "std(r_daily) × √252", "✅"),
    (7, "Downside deviation", "Scorecards; Sortino", "√mean(min(r − r_f,d, 0)²) × √252", "✅"),
    (8, "Skewness", "Scorecards; funnel stage 6", "Sample skewness of daily returns; fat-left-tail flag", "✅"),
    (9, "Kurtosis", "Scorecards; funnel stage 6", "Sample excess kurtosis; histogram vs normal curve", "✅"),
    (10, "Maximum drawdown", "Scorecards; funnel limit", "min_t (P_t / max_{s≤t} P_s − 1)", "✅"),
    (11, "Recovery duration", "Scorecards; Stress (months to recover)", "Trading days trough → previous peak; n = ln(1/(1+L))/ln(1+r_m)", "✅"),
    (12, "Value at Risk", "Scorecards; Risk (95/99%, hist. & normal, AED)", "Historical: 5th percentile of daily returns; normal: μ + z·σ", "✅"),
    (13, "Expected shortfall", "Scorecards; Risk", "Mean of returns ≤ VaR; normal: μ − σ·φ(z)/(1−α)", "✅"),
    (14, "Return consistency", "Scorecards; funnel limit", "Share of positive months", "✅"),
    # Phase C — systematic & unsystematic risk
    (15, "Beta", "Scorecards; funnel stage 7; Risk", "Cov(r, r_b)/Var(r_b); portfolio Σwβ and regression β", "✅"),
    (16, "Alpha", "Scorecards; Risk", "Jensen: R̄ − [r_f + β(R̄_b − r_f)]", "✅"),
    (17, "R-squared", "Scorecards", "Corr(r, r_b)²", "✅"),
    (18, "Systematic risk", "Scorecards", "β²·σ_b²", "✅"),
    (19, "Unsystematic risk", "Scorecards", "σ² − β²·σ_b²", "✅"),
    (20, "Upside capture", "Scorecards", "mean(r | r_b>0)/mean(r_b | r_b>0), monthly", "✅"),
    (21, "Downside capture", "Scorecards; funnel flag >125%", "mean(r | r_b<0)/mean(r_b | r_b<0), monthly", "✅"),
    (22, "Factor exposure", "Scorecards; Risk (factor overlap)", "Cross-sectional percentiles: size, value, momentum, quality, low-vol, growth, dividend", "✅"),
    (23, "Macro sensitivity", "Scorecards (market-risk tab); Stress (rate/inflation/oil/FX shocks)", "OLS r = a + b_m·r_m + b_fx·ΔFX (rupee) and + b_bank·r_bank (rates proxy)", "◐"),
    # Phase D — fundamentals
    (24, "Profitability", "Scorecards; funnel stage 8; theme rules", "ROE, ROA, ROIC = EBIT(1−t)/invested capital, margins", "✅"),
    (25, "Growth", "Scorecards; Growth theme", "Revenue and earnings growth (y/y)", "✅"),
    (26, "Financial leverage", "Scorecards; funnel limits", "Debt/equity, interest cover = EBIT/interest (not scored for lenders)", "✅"),
    (27, "Financial liquidity", "Scorecards; funnel flag", "Current ratio, quick ratio", "✅"),
    (28, "Cash generation", "Scorecards; funnel flag", "Operating & free cash flow", "✅"),
    (29, "Valuation", "Scorecards; Value theme; stretch flag", "P/E, P/B, EV/EBITDA, FCF yield; P/E > 2.5× industry median flagged", "✅"),
    (30, "Intrinsic value", "Scorecards (fundamentals tab)", "Two-stage FCFE DCF (levered FCF) at CAPM cost of equity → value/share & margin of safety; flagged when FCF is distorted", "✅"),
    (31, "Earnings quality", "Scorecards; funnel flag", "Cash conversion = CFO/net income", "✅"),
    (32, "Competitive position", "Scorecards notes; monitoring thesis reminder", "Qualitative notes saved per stock", "✅"),
    (33, "Future catalysts", "Scorecards notes; monitoring thesis reminder", "Qualitative notes saved per stock", "✅"),
    # Phase E — cross-asset
    (34, "Correlation", "Risk (heatmap)", "Correlation from Ledoit–Wolf Σ", "✅"),
    (35, "Covariance", "Build; Risk", "Ledoit–Wolf shrunk covariance × 252", "✅"),
    (36, "Rolling correlation", "Risk", "6-month rolling average pairwise and per-pair", "✅"),
    (37, "Downside correlation", "Risk", "Correlation on benchmark-down days", "✅"),
    (38, "Tail dependence", "Risk", "P(j in worst 5% | i in worst 5%)", "✅"),
    (39, "Sector overlap", "Risk; sector caps", "Sector weights vs limit", "✅"),
    (40, "Geographic overlap", "Risk (exposures)", "Single-country by design (India); stated explicitly", "➖"),
    (41, "Factor overlap", "Risk", "Weighted factor percentiles", "✅"),
    (42, "Holdings overlap", "—", "No ETFs or funds are held — direct equities only", "➖"),
    (43, "Currency exposure", "Risk; My Portfolio; Stress (NRI)", "100% INR → AED; FX effect split in every P&L", "✅"),
    (44, "Diversification ratio", "Risk; Customise impact panel", "Σwᵢσᵢ / σ_p; effective number of bets", "✅"),
    # Phase F — risk-adjusted
    (45, "Sharpe ratio", "Scorecards; Build; Risk", "(R − r_f)/σ  — brief example 0.53 tested", "✅"),
    (46, "Sortino ratio", "Scorecards; Risk", "(R − r_f)/downside deviation", "✅"),
    (47, "Treynor ratio", "Scorecards", "(R − r_f)/β", "✅"),
    (48, "Calmar ratio", "Scorecards; Backtest", "CAGR/|max drawdown|", "✅"),
    (49, "Information ratio", "Scorecards", "Active return / tracking error", "✅"),
    (50, "Jensen's alpha", "Scorecards; Risk", "See 16", "✅"),
    (51, "Omega ratio", "Scorecards", "Σmax(r−τ,0)/Σmax(τ−r,0)", "✅"),
    (52, "Tracking error", "Scorecards", "std(r − r_b) × √252", "✅"),
    # Phase G — construction & optimisation
    (53, "Strategic asset allocation", "Profile → IPS", "Long-term policy: theme, profile, limits, benchmark", "✅"),
    (54, "Tactical asset allocation", "Market & Macro; monitoring", "No market timing by design (equity-only mandate); macro regime informs alerts only", "◐"),
    (55, "Equal-weight portfolio", "Build", "1/N, projected onto limits", "✅"),
    (56, "Market-cap-weighted", "Build", "w ∝ market cap, projected onto limits", "✅"),
    (57, "Minimum-variance", "Build (Conservative default)", "min wᵀΣw", "✅"),
    (58, "Maximum-Sharpe", "Build (Moderate default)", "max (wᵀμ − r_f)/√(wᵀΣw)", "✅"),
    (59, "Mean-variance optimization", "Build (frontier; Aggressive default)", "max wᵀμ s.t. σ ≤ cap; efficient frontier", "✅"),
    (60, "Risk-parity", "Build", "Equal risk contributions (SLSQP)", "✅"),
    (61, "Maximum-diversification", "Build", "max Σwσ/σ_p", "✅"),
    (62, "Hierarchical risk parity", "Build", "López de Prado HRP, projected onto limits", "✅"),
    (63, "Black-Litterman", "Build", "Prior π = δΣw_mkt; views = model μ on top-10 (Idzorek 50%) → max Sharpe", "✅"),
    (64, "Conditional VaR optimization", "Build", "min CVaR₉₅ (EfficientCVaR)", "✅"),
    (65, "Position & concentration constraints", "Build; Customise", "2–10%/stock, sector ≤30%, small-cap cap, 10–25 holdings, locks", "✅"),
    # Phase H — portfolio validation
    (66, "Portfolio expected return", "Risk; Build", "Σwᵢμᵢ", "✅"),
    (67, "Portfolio variance", "Risk", "wᵀΣw", "✅"),
    (68, "Portfolio standard deviation", "Risk", "√(wᵀΣw)", "✅"),
    (69, "Portfolio beta", "Risk", "Σwᵢβᵢ and regression β", "✅"),
    (70, "Portfolio alpha", "Risk", "Jensen on portfolio returns", "✅"),
    (71, "Portfolio skewness", "Risk", "Of daily AED portfolio returns", "✅"),
    (72, "Portfolio kurtosis", "Risk", "Of daily AED portfolio returns", "✅"),
    (73, "Portfolio Sharpe", "Risk", "(E[R] − r_f)/σ_p", "✅"),
    (74, "Portfolio Sortino", "Risk", "On AED returns", "✅"),
    (75, "Portfolio max drawdown", "Risk", "On AED value path", "✅"),
    (76, "Portfolio VaR", "Risk (AED, 95/99, hist./normal)", "As 12, in AED", "✅"),
    (77, "Portfolio expected shortfall", "Risk", "As 13, in AED", "✅"),
    (78, "Marginal contribution to risk", "Risk", "MCRᵢ = (Σw)ᵢ/σ_p", "✅"),
    (79, "Component contribution to risk", "Risk (money vs risk chart)", "CCRᵢ = wᵢ·MCRᵢ; flag risk share > 1.5× weight", "✅"),
    (80, "Portfolio concentration", "Risk", "HHI = Σwᵢ²", "✅"),
    (81, "Effective number of investments", "Risk", "1/HHI; effective number of bets (PCA)", "✅"),
    (82, "Portfolio liquidity", "Risk; funnel stage 2", "Days to liquidate at 20% of median volume; ₹5 cr/day minimum", "✅"),
    # Phase I — stress
    (83, "Equity market −30%", "Stress", "β × −30%", "✅"),
    (84, "Rates +200 bps", "Stress", "Market −8% + rate-sensitive sector add-ons", "✅"),
    (85, "Inflation accelerates", "Stress", "Market −10% + consumer/commodity add-ons, rupee −3%", "✅"),
    (86, "Recession", "Stress", "Market −25% + cyclical/defensive add-ons", "✅"),
    (87, "US dollar strengthens", "Stress (NRI)", "Rupee −10% / −20% vs AED (AED is USD-pegged)", "✅"),
    (88, "Oil +50%", "Stress", "Market −8% + oil-user sector add-ons, rupee −4%", "✅"),
    (89, "Technology correction", "Stress", "IT −25%, telecom −10%", "✅"),
    (90, "Correlations increase", "Stress", "All ρ → 0.9: 1-month 99% loss", "✅"),
    (91, "Liquidity deteriorates", "Stress", "Small/mid add-ons + extra exit slippage", "✅"),
    (92, "Credit spreads widen", "Stress", "Financials −12%, D/E>1 −10%", "✅"),
    (93, "Multiple shocks", "Stress", "Market −25%, rupee −10%, financials & small caps", "✅"),
    (94, "Recovery takes years", "Stress", "Months to recover per scenario; 2008/2013/2016/2020/2022 replays in AED", "✅"),
    # Phase J — backtest & implementation
    (95, "Historical backtesting", "Backtest", "2015→today, AED, after costs & TDS", "✅"),
    (96, "Rolling-window performance", "Backtest", "Rolling 1-year Sharpe", "✅"),
    (97, "Bull vs bear", "Backtest", "Regimes by benchmark vs 200-day average", "✅"),
    (98, "Out-of-sample testing", "Backtest", "Every rebalance uses only past data", "✅"),
    (99, "Walk-forward validation", "Backtest", "Quarterly/monthly re-screen & re-optimise", "✅"),
    (100, "Monte Carlo simulation", "Stress", "5,000 paths; bootstrap (re-centred) or log-normal", "✅"),
    (101, "Parameter sensitivity", "Backtest", "Shortlist 20/40/60 × look-back 3/5 years (look-back 2–10 years selectable; history from 2005)", "✅"),
    (102, "Transaction costs & slippage", "Everywhere (config/tax_and_costs.yaml)", "Brokerage, STT, exchange, SEBI, GST, stamp, PIS, slippage, FX spread", "✅"),
    (103, "Rebalancing frequency", "Backtest; Monitoring", "Monthly/quarterly; weekly-regardless comparison; band rule", "✅"),
    (104, "Survivorship & look-ahead bias", "Backtest", "No look-ahead (tested); survivorship disclosed", "✅"),
    (105, "Tax implications", "Backtest; Monitoring; My Portfolio", "NRI TDS: STCG 20%, LTCG 12.5% > ₹1.25 lakh/FY, surcharge, cess; LT lots first", "✅"),
    (106, "Execution feasibility", "Build; Risk; My Portfolio", "Whole shares under PIS, liquidity days, delivery-only long-only", "✅"),
]

MONITORING = [
    ("Performance drift", "Annualised return vs expected after 3 months", "✅"),
    ("Volatility drift", "Portfolio σ vs at purchase (+20%)", "✅"),
    ("Beta drift", "Portfolio β vs at purchase (±0.2)", "✅"),
    ("Correlation drift", "Average correlation +0.15", "✅"),
    ("Skewness drift", "Skew −0.5 vs at purchase", "✅"),
    ("Kurtosis drift", "Excess kurtosis +3", "✅"),
    ("Weight drift", "±25% relative or ±3 pp band", "✅"),
    ("Fundamental deterioration", "Stage-8 checks on latest fundamentals (live checks)", "✅"),
    ("Valuation changes", "P/E stretch & loss-making flags", "✅"),
    ("Regime transitions", "Benchmark crossing its 200-day average", "✅"),
    ("Investment thesis", "Reminder when checkpoint 32–33 notes are missing or > 90 days old", "✅"),
]

PHASES = [("B — Individual asset statistics", 1, 14), ("C — Systematic & unsystematic risk", 15, 23),
          ("D — Fundamental & valuation", 24, 33), ("E — Cross-asset relationships", 34, 44),
          ("F — Risk-adjusted performance", 45, 52), ("G — Construction & optimisation", 53, 65),
          ("H — Portfolio validation", 66, 82), ("I — Stress testing", 83, 94), ("J — Backtesting & implementation", 95, 106)]


def to_markdown() -> str:
    out = ["# Methodology — mapping the brief to the app", "",
           "Source: *Investment Portfolio Construction – Decision Flowchart* (course brief). Status: ✅ implemented · "
           "◐ partial/proxy · ➖ not applicable (reason given). Conventions: daily total-return prices, simple returns, "
           "×252 annualisation, monthly returns for median/consistency/capture; all money shown in AED "
           "(FX = INR per AED; AED/INR derived from USD/INR ÷ 3.6725 where needed).", "",
           "## The 17 stages", "", "| # | Stage | Where | How |", "|---|---|---|---|"]
    out += [f"| {n:02d} | {name} | {where} | {how} |" for n, name, where, how in STAGES]
    out += ["", "## Phase A — Investment foundation (→ IPS)", "", "| Checkpoint | Implementation | Status |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in PHASE_A]
    for title, lo, hi in PHASES:
        out += ["", f"## Phase {title} (checkpoints {lo}–{hi})", "", "| # | Checkpoint | Where | Formula / method | Status |",
                "|---|---|---|---|---|"]
        out += [f"| {n} | {name} | {w} | {how} | {st} |" for n, name, w, how, st in CHECKPOINTS if lo <= n <= hi]
    out += ["", "## Post-investment monitoring (section 10)", "", "| Area | Rule | Status |", "|---|---|---|"]
    out += [f"| {a} | {b} | {c} |" for a, b, c in MONITORING]
    out += ["", "## Decision rule at every checkpoint", "",
            "Each check returns 🟢 Proceed · 🟡 Investigate · 🟠 Reduce · 🔴 Reject with a plain-English reason. "
            "Limits live in `config/thresholds.yaml` and depend on risk profile and horizon.", ""]
    return "\n".join(out)
