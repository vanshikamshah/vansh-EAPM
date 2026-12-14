"""Fundamentals & valuation from Yahoo Finance (checkpoints 24–31), cached daily.

Fetched only for stocks that survive funnel stages 1–7 (slow: ~1.7 s per stock, run in
parallel). Cached in data/cache/fundamentals.parquet; rows older than `cache_hours` are
refetched. In demo mode the snapshot copy in data/demo/ is used.

Yahoo quirks handled here: `debtToEquity` and `dividendYield` arrive as percentages.
"""
from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Callable

import pandas as pd

from core import state
from core.config import app_cfg, cache_dir, demo_dir

log = logging.getLogger(__name__)

COLUMNS = ["market_cap", "roe", "roa", "roic", "profit_margin", "operating_margin", "revenue_growth",
           "earnings_growth", "debt_to_equity", "interest_coverage", "current_ratio", "quick_ratio", "operating_cf",
           "free_cf", "net_income", "pe", "pb", "ev_ebitda", "fcf_yield", "cash_conversion",
           "dividend_yield", "payout_ratio", "total_debt", "cash_and_investments", "receivables",
           "yahoo_sector", "yahoo_industry", "error", "fetched_at"]


def _num(x) -> float:
    try:
        v = float(x)
        return v if math.isfinite(v) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _row(df: pd.DataFrame, *names: str) -> float:
    """Latest annual value of the first statement line that exists."""
    if df is None or df.empty:
        return float("nan")
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            if len(s):
                return _num(s.iloc[0])
    return float("nan")


def fetch_one(symbol: str) -> dict:
    """Fetch and derive all fundamentals for one NSE symbol. Never raises."""
    import yfinance as yf

    out = {c: float("nan") for c in COLUMNS}
    out.update(yahoo_sector=None, yahoo_industry=None, error=None,
               fetched_at=datetime.now().isoformat(timespec="seconds"))
    try:
        t = yf.Ticker(f"{symbol}.NS")
        info = t.info or {}
        inc, bs = t.income_stmt, t.balance_sheet
    except Exception as e:
        out["error"] = f"Yahoo fundamentals unavailable ({type(e).__name__})"
        return out
    g = lambda k: _num(info.get(k))  # noqa: E731
    mcap = g("marketCap")
    ebit = _row(inc, "EBIT", "Operating Income")
    interest = abs(_row(inc, "Interest Expense", "Interest Expense Non Operating"))
    tax_rate = _row(inc, "Tax Rate For Calcs")
    invested = _row(bs, "Invested Capital")
    ni = g("netIncomeToCommon")
    ocf, fcf = g("operatingCashflow"), g("freeCashflow")
    de = g("debtToEquity")
    dy = g("dividendYield")
    total_debt = g("totalDebt")
    out.update(
        market_cap=mcap, roe=g("returnOnEquity"), roa=g("returnOnAssets"),
        roic=(ebit * (1 - (tax_rate if 0 <= tax_rate < 0.6 else 0.25)) / invested)
        if invested and invested > 0 and not math.isnan(ebit) else float("nan"),
        profit_margin=g("profitMargins"), operating_margin=g("operatingMargins"),
        revenue_growth=g("revenueGrowth"), earnings_growth=g("earningsGrowth"),
        debt_to_equity=de / 100 if not math.isnan(de) else float("nan"),
        interest_coverage=(ebit / interest) if interest and interest > 0 and not math.isnan(ebit)
        else (999.0 if (total_debt == 0 or math.isnan(interest)) and not math.isnan(ebit) else float("nan")),
        current_ratio=g("currentRatio"), quick_ratio=g("quickRatio"), operating_cf=ocf, free_cf=fcf, net_income=ni,
        pe=g("trailingPE"), pb=g("priceToBook"), ev_ebitda=g("enterpriseToEbitda"),
        fcf_yield=fcf / mcap if mcap and mcap > 0 and not math.isnan(fcf) else float("nan"),
        cash_conversion=ocf / ni if ni and ni > 0 and not math.isnan(ocf) else float("nan"),
        dividend_yield=dy / 100 if not math.isnan(dy) else _num(info.get("trailingAnnualDividendYield")),
        payout_ratio=g("payoutRatio"), total_debt=total_debt,
        cash_and_investments=_row(bs, "Cash Cash Equivalents And Short Term Investments",
                                  "Cash And Cash Equivalents"),
        receivables=_row(bs, "Accounts Receivable", "Receivables"),
        yahoo_sector=info.get("sector"), yahoo_industry=info.get("industry"),
    )
    if math.isnan(mcap) and math.isnan(out["roe"]):
        out["error"] = "No fundamentals on Yahoo"
    return out


def _cache_file():
    return cache_dir() / "fundamentals.parquet"


TEXT_COLS = {"yahoo_sector", "yahoo_industry", "error", "fetched_at"}


def _typed(df: pd.DataFrame) -> pd.DataFrame:
    df = df.reindex(columns=COLUMNS)
    for c in COLUMNS:
        if c not in TEXT_COLS:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def load_cached() -> pd.DataFrame:
    f = demo_dir() / "fundamentals.parquet" if state.demo_mode() else _cache_file()
    if f.exists():
        return _typed(pd.read_parquet(f))
    return _typed(pd.DataFrame(columns=COLUMNS).rename_axis("symbol"))


def get_fundamentals(symbols: list[str], progress: Callable[[float, str], None] | None = None,
                     ) -> pd.DataFrame:
    """Fundamentals for symbols (index = symbol). Fetches only missing / stale rows."""
    cached = load_cached()
    if state.demo_mode():
        return cached.reindex(symbols)
    cfg = app_cfg()["fundamentals"]
    cutoff = datetime.now() - timedelta(hours=cfg["cache_hours"])
    fresh = set()
    if not cached.empty:
        ts = pd.to_datetime(cached["fetched_at"], errors="coerce")
        fresh = set(cached.index[ts >= cutoff])
    todo = [s for s in symbols if s not in fresh]
    if todo:
        rows = {}
        with ThreadPoolExecutor(max_workers=cfg["workers"]) as ex:
            futs = {ex.submit(fetch_one, s): s for s in todo}
            for i, fut in enumerate(as_completed(futs), 1):
                rows[futs[fut]] = fut.result()
                if progress:
                    progress(i / len(todo), f"Fundamentals {i} of {len(todo)}")
        new = pd.DataFrame.from_dict(rows, orient="index")
        new.index.name = "symbol"
        # keep a good old row if today's fetch failed
        if not cached.empty:
            failed = new.index[new["error"].notna()]
            keep_old = [s for s in failed if s in cached.index and pd.isna(cached.loc[s, "error"])]
            new = new.drop(index=keep_old)
        merged = _typed(pd.concat([cached.drop(index=[s for s in new.index if s in cached.index]),
                                   _typed(new)]))
        merged.to_parquet(_cache_file())
        cached = merged
    return cached.reindex(symbols)
