"""News & Sentiment: today's market mood, any stock's news, and the news check on your shortlist and portfolio."""
import pandas as pd
import streamlit as st

from core import state
from core.universe import build_universe
from ui import news_ui as NU
from ui.components import footer, page_header

page_header("News & Sentiment", "What the news says about the market and about each stock, scored from −1 to +1 "
            "and turned into a 0–100 news score that tilts the stock ranking.", eyebrow="Plan · Analysis tools")


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def _uni(demo: bool) -> pd.DataFrame:
    return build_universe()


u = _uni(state.demo_mode())
NAMES = dict(zip(u["symbol"], u["name"]))
plan = state.get("portfolio_plan") or {}
mine = list((plan.get("weights") or {}).keys())
res = state.get("funnel_result")
short = list(res.shortlist["symbol"]) if res is not None and len(res.shortlist) else []

t1, t2, t3, t4 = st.tabs(["Market mood", "A stock", "Your shortlist & portfolio", "How it works"])

with t1:
    NU.market_panel()

with t2:
    opts = mine + [s for s in short if s not in mine] + [s for s in sorted(NAMES) if s not in mine and s not in short]
    default = state.get("news_symbol") or state.get("scorecard_symbol") or (mine[0] if mine else "RELIANCE")
    sym = st.selectbox("Stock", opts, index=opts.index(default) if default in opts else 0,
                       format_func=lambda s: f"{s} — {NAMES.get(s, s)}")
    state.set("news_symbol", sym)
    NU.stock_panel(sym, NAMES.get(sym, sym), key="pg")

with t3:
    if not mine and not short:
        st.info("Run the Universe Funnel or build a portfolio first; their stocks' news scores will appear here.")
    if mine:
        NU.watchlist(mine, NAMES, "Your portfolio")
    if short:
        NU.watchlist([s for s in short if s not in mine], NAMES, "Funnel shortlist")

with t4:
    st.markdown("""
#### Where the news comes from
| Source | Covers | Key needed? | Limits |
|---|---|---|---|
| **Google News** (RSS) | Every listed company: Indian and global outlets | No | Fair use; we cache each stock for 3 hours |
| **Yahoo Finance** | Company news stream | No | About 10 latest items per stock |
| **Economic Times · Markets & Stocks**, **Mint · Markets** (RSS) | Market-wide news | No | Last ~50 items per feed |
| **Marketaux** (optional) | Company news with its own sentiment score | Free key | 100 calls a day: used only when you open a stock |

We keep only the headline, source, time and link, never the article text, and you always read the article at the publisher.

#### How a headline is scored
1. **VADER**, a well-known rule-based sentiment model for short texts (it handles "not", "but" and intensifiers
   like "sharply"), with market words added: *soars, slumps, upgrade, misses, probe…*
2. A **finance word list** in the style of Loughran & McDonald (2011): finance meanings only, so "liability",
   "impairment" and "default" are negative, while "tax", "crude" or "cost" are not.
3. Headline tone = ½ × VADER + ½ × word list, from −1 to +1. Positive above +0.15, negative below −0.15.
   If Marketaux is connected, its own score is averaged in.

#### From headlines to a news score (0–100)
* **Recency:** weight = 0.5^(age in days ÷ 5), so a 5-day-old headline counts half and a 15-day-old one an eighth.
* **Evidence:** with *n* articles, the average is multiplied by *n* ÷ (*n* + 5). Three articles keep only
  38% of their tone, 20 articles keep 80%. A stock with no news stays at a neutral 50.
* **News score** = 50 + 50 × that shrunk average.

#### How it enters the stock ranking (Stage 9 of the funnel)
* For the leading candidates (2 × shortlist size), **composite = 90% price/factor score + 10% news score**.
  A score of 70 adds +2 points; 30 takes 2 away. The tilt is small on purpose: news is noisy and often already
  in the price.
* **Red flags** (fraud or governance issues, regulator action, default or a rating downgrade, auditor or
  CEO/CFO exit, promoter pledge, plant shutdown or USFDA action) add a 🟡 *investigate* flag (−3 points) and
  appear on the scorecard so you read the story before investing.
* All weights live in `config/thresholds.yaml → news`, so you can change them without touching code.

#### Limits to keep in mind
Keyword models miss sarcasm and context. A headline can mention two companies. Coverage is thinner for small
caps, which is why their score stays near 50. News is a **check**, not a reason to buy.
""")
footer()
