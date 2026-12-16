# NRI Portfolio Studio — Gulf pilot

A thematic, goal-based portfolio builder for **Non-Resident Indians in the Gulf** investing in Indian listed
shares. Every number is shown in **AED**. Built for the *Equity Analysis & Portfolio Management* group assignment
(SP Jain School of Global Management) and following the course's **Investment Portfolio Construction – Decision
Flowchart**: all 17 stages and all checkpoints 1–106 are mapped on the in-app *Methodology* page and in
[METHODOLOGY.md](METHODOLOGY.md).

> Educational project. Not investment advice; not a SEBI-registered adviser or portfolio manager. Paper (simulated)
> trading only — the app never places real orders. Tax, NRI-limit and cost figures are simplified: verify before use.

---

## What it does (the journey)

| Stage | Page | In one line |
|---|---|---|
| 01 | **Investor Profile & IPS** | 6-step onboarding → risk profile → downloadable Investment Policy Statement (PDF) |
| 02 | **Market & Macro** | Market regime, India VIX, rupee trend, sector momentum → "is the environment supportive?" |
| 03–10 | **Universe Funnel** · **Stock Scorecards** · **Technical Charts** · **News & Sentiment** | Scans the entire NSE (~2,600 stocks) through 10 stages of checkpoints → shortlist of ~40; Screener fundamentals, macro sensitivity, TradingView-style charts, news & sentiment (Google News, Yahoo, ET, Mint; optional Marketaux) |
| 11–12 | **Build Portfolio** · **Customise** | 10 construction methods, efficient frontier, AED → whole shares; your strategy (profile default, styles, tweakable limits and assumptions); swap / lock / exclude / re-weight |
| 13 | **Risk & Validation** | VaR/ES in AED, money vs risk, correlations, liquidity, validation gate |
| 14 | **Stress Tests** | 2008/2013/2016/2020/2022 replays in AED, 13 shocks incl. rupee −20%, Monte Carlo |
| 15 | **Backtest** | Walk-forward on prices since 2005 (look-back 2–10 years), no look-ahead, costs + NRI tax, sensitivity analysis |
| 16 | **Decision & Checklist** | All gates → Approve / Reconstruct / Reject; the brief's 20-item checklist; seven questions |
| — | **Reports (PDF)** | Client report, portfolio report and per-stock equity research reports, in AED or INR |
| 17 | **My Portfolio** · **Monitoring & Rebalancing** | Paper portfolio, live M2M in AED (price vs FX), checks that trade only when worth it |

Data: live quotes from **Angel One SmartAPI** (read-only, optional) → **Yahoo Finance** (delayed) → **offline demo
snapshot**. A badge on every page shows which one is in use. Company fundamentals: **Screener.in** (one page per
stock, cached daily, credited) with Yahoo as backup. Macro: **RBI** policy rates (live, rbi.org.in), **MoSPI/NSO**
CPI and GDP releases, **World Bank** history.

---

## 1. Install (Windows, one time)

You need **Python 3.12**. If you don't have it, open PowerShell and run:

```powershell
winget install --id Python.Python.3.12 -e --scope user
```

Create the app's private Python environment **outside OneDrive** (OneDrive paths are too long for some packages) and
install the packages. In PowerShell, from this project folder:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv "$env:USERPROFILE\venvs\nriapp"
& "$env:USERPROFILE\venvs\nriapp\Scripts\python.exe" -m pip install -r requirements.txt
```

## 2. Run

```powershell
& "$env:USERPROFILE\venvs\nriapp\Scripts\streamlit.exe" run app.py
```

Your browser opens at <http://localhost:8501>. For a presentation with no internet, switch on **Demo data
(offline)** in the sidebar — everything works from the bundled snapshot in `data/demo/`.

## 3. Optional: live broker prices (Angel One)

1. Open an Angel One account (NRI supported) → <https://smartapi.angelbroking.com> → *My Apps* → create an app
   (type **Market Feeds**) → copy the **API key**.
2. Enable TOTP at <https://smartapi.angelbroking.com/enable-totp> and copy the text code under the QR.
3. Copy `.env.example` to `.env` (same folder) and fill in the four lines yourself:

```
ANGEL_API_KEY=
ANGEL_CLIENT_CODE=
ANGEL_PIN=
ANGEL_TOTP_SECRET=
```

4. Restart the app and click **Connect to broker** in the sidebar (once a day). `.env` is never committed to git and
   keys are never logged. The app is **read-only**: it contains no order functions (a test checks this).

## 4. Refresh data

| What | How | Time |
|---|---|---|
| Prices for the whole NSE | *Data & connections* page → **Refresh market data** | 2–6 min |
| Long history for Backtest & Stress | `python scripts/build_stress_backtest_data.py` | ~9 min |
| India VIX & sector indices | `python scripts/add_macro_series.py` | ~1 min |
| Rebuild the offline demo snapshot | `python scripts/build_demo_snapshot.py` | 5–10 min |
| Run the funnel from the command line | `python scripts/run_funnel.py --theme shariah --profile Conservative` | ~1 min |

(Run scripts with the app's Python: `& "$env:USERPROFILE\venvs\nriapp\Scripts\python.exe" scripts\...`.)

Hand-maintained files: `data/nri_restricted.csv` (RBI caution/ban list — instructions inside),
`data/nse_holidays.csv` (add each year's festival holidays), `config/macro.yaml` (latest CPI, GDP and 10-year yield releases; the repo rate is fetched live from the RBI).

## 5. Tests

```powershell
& "$env:USERPROFILE\venvs\nriapp\Scripts\python.exe" -m pytest -q tests
```

79 tests: every metric against hand-calculable examples (incl. the brief's Sharpe 0.53), every construction method
against every limit, NRI TDS and the ₹1.25 lakh exemption, long-term-lots-first selling, no look-ahead in the
backtest, the cost-benefit rule, and that all 106 checkpoints are mapped.

## 6. Settings (no code changes needed)

| File | Controls |
|---|---|
| `config/app.yaml` | Name, risk-free rate, data sources, refresh timings, benchmarks |
| `config/thresholds.yaml` | Screening limits by risk profile and horizon, liquidity, shortlist size |
| `config/themes.yaml` | The 13 themes (incl. Shariah screens) |
| `config/tax_and_costs.yaml` | NRI TDS rates, brokerage, STT, stamp, GST, PIS, slippage, FX spread — **verify before use** |
| `config/portfolio.yaml` | Recommended method per profile, volatility caps, default limits, expected-return model, monitoring rules |
| `config/scenarios.yaml` | Stress scenarios and Monte Carlo settings |
| `config/macro.yaml` | Latest official CPI / GDP / G-sec releases, and how each industry is exposed to macro factors |

## 7. Deploy to Streamlit Community Cloud (live link for the professor)

1. **Install git** (one time): `winget install --id Git.Git -e`
2. **Create a GitHub account** (free) and a new **private or public repository** named e.g. `nri-portfolio-studio`
   (don't add a README there).
3. In PowerShell, from this project folder:

```powershell
git init
git add .
git commit -m "NRI Portfolio Studio"
git branch -M main
git remote add origin https://github.com/<your-username>/nri-portfolio-studio.git
git push -u origin main
```

   (`.gitignore` already keeps out `.env`, caches and your local paper portfolio. The demo snapshot in `data/demo/`
   — about 50 MB — is included so the cloud app works without downloading anything.)

4. Go to <https://share.streamlit.io>, sign in with GitHub → **Create app** → pick the repository, branch `main`,
   main file `app.py`, and under *Advanced settings* choose **Python 3.12**.
5. In *Advanced settings → Secrets*, paste:

```toml
DEMO_MODE = "true"
# optional — live broker prices:
# ANGEL_API_KEY = "..."
# ANGEL_CLIENT_CODE = "..."
# ANGEL_PIN = "..."
# ANGEL_TOTP_SECRET = "..."
```

   `DEMO_MODE = "true"` makes the cloud app open on the offline snapshot (Yahoo often rate-limits cloud servers);
   visitors can still switch live data on in the sidebar.
6. Click **Deploy**. You get a link like `https://<name>.streamlit.app` to share.

Notes: Streamlit Cloud's disk is temporary — profiles, plans and paper portfolios reset when the app restarts, so
use the cloud link for demonstrations and your own computer for the full journey.

---

## Project structure

```
app.py                  entry point & navigation
pages/                  one file per screen (17 pages)
core/                   all logic — pure, testable functions
  data.py providers/    data hub: Angel One → yfinance → demo; caching
  fx.py instruments.py market_clock.py universe.py fundamentals.py
  metrics.py            checkpoint metrics (formulas in docstrings)
  screening.py themes.py pipeline.py      the 10-stage funnel
  optimise.py allocation.py               10 methods, frontier, whole shares in AED
  risk.py stress.py backtest.py macro.py valuation.py
  costs_tax.py          costs & NRI TDS
  portfolio_store.py paper.py rebalance.py simulate.py   SQLite paper portfolio & monitoring engine
  profile.py ips_pdf.py journey.py methodology.py
ui/                     theme, components, shared page helpers
config/                 every number you might want to change
data/                   lists, holidays, NRI list, demo snapshot (cache/ is rebuilt automatically)
scripts/                data builders & command-line tools
tests/                  pytest suite
```
