"""Company fundamentals from Screener.in (primary) with a Yahoo Finance fallback.

Screener's public company page (allowed by its robots.txt) holds ~12 years of P&L, balance sheet, cash
flow and ratios, 13 quarters of results, the shareholding pattern, compounded growth rates and key
ratios. We fetch ONE page when an investor opens that stock, cache it for a day on disk and credit
Screener with a link. Screener's terms allow personal, non-commercial viewing — this is an
educational project. If Screener is unreachable, the same layout is built from Yahoo's statements.

All amounts are as published: ₹ crore (per-share lines in ₹). Converting to the display currency is
done in the UI, at each period's own exchange rate.
"""
from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timedelta
from io import StringIO

import pandas as pd

from core import state
from core.config import cache_dir, demo_dir

log = logging.getLogger(__name__)

BASE = "https://www.screener.in/company/{sym}/{basis}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/126.0 Safari/537.36", "Accept-Language": "en-IN,en;q=0.9"}
SECTIONS = {"quarters": "Quarterly results", "profit-loss": "Profit & loss", "balance-sheet": "Balance sheet",
            "cash-flow": "Cash flow", "ratios": "Ratios", "shareholding": "Shareholding"}
CACHE_HOURS = 24
_NUM = re.compile(r"-?[\d,]*\.?\d+")


def _num(text: str) -> float:
    t = (text or "").replace("₹", "").replace("%", "").replace(",", "").strip()
    if t in ("", "-", "—"):
        return float("nan")
    m = _NUM.search(t)
    try:
        return float(m.group()) if m else float("nan")
    except ValueError:
        return float("nan")


def _clean_label(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("+", "").replace("\xa0", " ")).strip()


# ── parsing ──────────────────────────────────────────────────────────────────

def _table(sec) -> pd.DataFrame:
    """First data-table in a section → DataFrame (rows = line items, columns = periods)."""
    if sec is None:
        return pd.DataFrame()
    tbl = sec.find("table", class_="data-table")
    if tbl is None:
        return pd.DataFrame()
    head = [_clean_label(th.get_text(" ")) for th in tbl.find("thead").find_all("th")] if tbl.find("thead") else []
    rows, labels = [], []
    for tr in (tbl.find("tbody") or tbl).find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        label = _clean_label(tds[0].get_text(" ")).split(" Share of")[0]
        if not label or label.lower().startswith("raw pdf"):
            continue
        labels.append(label)
        rows.append([_num(td.get_text(" ")) for td in tds[1:]])
    cols = head[1:] if len(head) > 1 else [f"c{i}" for i in range(len(rows[0]) if rows else 0)]
    width = len(cols)
    rows = [(r + [float("nan")] * width)[:width] for r in rows]
    df = pd.DataFrame(rows, index=labels, columns=cols)
    df = df.loc[:, ~df.isna().all()]
    return df[~df.index.duplicated()]


def parse(html: str) -> dict:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    out: dict = {"source": "Screener.in"}
    h1 = soup.find("h1")
    out["name"] = _clean_label(h1.get_text(" ")) if h1 else ""
    about = soup.select_one(".company-profile .about")
    if about:
        for sup in about.find_all("sup"):
            sup.decompose()
        out["about"] = _clean_label(about.get_text(" "))[:900]
    ratios = {}
    for li in soup.select("#top-ratios li"):
        n, v = li.find(class_="name"), li.find(class_="value")
        if n and v:
            nums = [_num(x.get_text()) for x in v.find_all(class_="number")]
            ratios[_clean_label(n.get_text())] = {"text": _clean_label(v.get_text(" ")), "values": nums}
    out["ratios"] = ratios
    out["pros"] = [_clean_label(li.get_text(" ")) for li in soup.select(".pros li")]
    out["cons"] = [_clean_label(li.get_text(" ")) for li in soup.select(".cons li")]
    growth = {}
    for t in soup.select("table.ranges-table"):
        th = t.find("th")
        if not th:
            continue
        growth[_clean_label(th.get_text())] = {
            _clean_label(tr.find_all("td")[0].get_text()).rstrip(":"): _num(tr.find_all("td")[1].get_text())
            for tr in t.find_all("tr") if len(tr.find_all("td")) == 2}
    out["growth"] = growth
    tables = {}
    for sid in SECTIONS:
        sec = soup.find(id=sid)
        if sid == "shareholding" and sec is not None:
            sec = sec.find(id="quarterly-shp") or sec
        tables[sid] = _table(sec)
    out["tables"] = tables
    sub = soup.select_one("#quarters p.sub") or soup.select_one("#profit-loss p.sub")
    out["basis_note"] = _clean_label(sub.get_text(" ")).split("/")[0] if sub else ""
    peers = soup.select_one("#peers a[href*='/market/']")
    out["sector"] = _clean_label(peers.get_text()) if peers else ""
    return out


# ── cache (JSON on disk) ─────────────────────────────────────────────────────

def _to_json(d: dict) -> str:
    x = dict(d)
    x["tables"] = {k: v.to_json(orient="split") for k, v in d["tables"].items()}
    return json.dumps(x)


def _from_json(s: str) -> dict:
    d = json.loads(s)
    d["tables"] = {k: pd.read_json(StringIO(v), orient="split") if v else pd.DataFrame()
                   for k, v in d.get("tables", {}).items()}
    return d


def _cache_path(sym: str, demo: bool = False):
    d = (demo_dir() if demo else cache_dir()) / "screener"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{sym.upper()}.json"


def _read_cache(sym: str, max_age_h: float | None) -> dict | None:
    for demo in ([True] if state.demo_mode() else [False, True]):
        p = _cache_path(sym, demo)
        if p.exists():
            try:
                d = _from_json(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            age = datetime.now() - datetime.fromisoformat(d.get("fetched_at", "2000-01-01T00:00:00"))
            if max_age_h is None or demo or age < timedelta(hours=max_age_h):
                return d
    return None


# ── fetching ─────────────────────────────────────────────────────────────────

def fetch_screener(sym: str) -> dict:
    """Live fetch (consolidated first, standalone if the company doesn't report consolidated)."""
    import requests

    last = None
    for basis, label in (("consolidated/", "Consolidated"), ("", "Standalone")):
        url = BASE.format(sym=sym.upper(), basis=basis)
        r = requests.get(url, headers=UA, timeout=20)
        if r.status_code == 404:
            last = "not found on Screener"
            continue
        r.raise_for_status()
        d = parse(r.text)
        if not d["tables"]["profit-loss"].empty:
            d.update(url=url, basis=label, fetched_at=datetime.now().isoformat(timespec="seconds"))
            return d
        last = "no financial tables on the page"
    raise RuntimeError(last or "Screener returned nothing")


def _yahoo_fallback(sym: str) -> dict:
    """Same shape as the Screener dict, built from Yahoo's statements (₹ crore)."""
    import yfinance as yf

    t = yf.Ticker(f"{sym}.NS")
    cr = 1e7

    def stmt(df: pd.DataFrame, rows: dict[str, list[str]], scale=True) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame()
        df = df[sorted(df.columns)]
        out = {}
        for label, names in rows.items():
            for n in names:
                if n in df.index:
                    out[label] = df.loc[n].astype(float) / (cr if scale else 1)
                    break
        res = pd.DataFrame(out).T
        res.columns = [pd.Timestamp(c).strftime("%b %Y") for c in res.columns]
        return res

    pl_rows = {"Sales": ["Total Revenue"], "Expenses": ["Total Expenses"], "Operating Profit": ["EBITDA"],
               "Other Income": ["Other Non Operating Income Expenses"], "Interest": ["Interest Expense"],
               "Depreciation": ["Reconciled Depreciation"], "Profit before tax": ["Pretax Income"],
               "Net Profit": ["Net Income Common Stockholders", "Net Income"]}
    pl = stmt(t.income_stmt, pl_rows)
    q = stmt(t.quarterly_income_stmt, pl_rows)
    eps = stmt(t.income_stmt, {"EPS in Rs": ["Diluted EPS", "Basic EPS"]}, scale=False)
    pl = pd.concat([pl, eps])
    for df in (pl, q):
        if "Operating Profit" in df.index and "Sales" in df.index:
            df.loc["OPM %"] = df.loc["Operating Profit"] / df.loc["Sales"] * 100
    bs = stmt(t.balance_sheet, {"Equity Capital": ["Capital Stock", "Common Stock"],
                                "Reserves": ["Retained Earnings"], "Borrowings": ["Total Debt"],
                                "Total Liabilities": ["Total Liabilities Net Minority Interest"],
                                "Fixed Assets": ["Net PPE"], "Investments": ["Investments And Advances"],
                                "Total Assets": ["Total Assets"]})
    cf = stmt(t.cashflow, {"Cash from Operating Activity": ["Operating Cash Flow"],
                           "Cash from Investing Activity": ["Investing Cash Flow"],
                           "Cash from Financing Activity": ["Financing Cash Flow"],
                           "Net Cash Flow": ["Changes In Cash"], "Free Cash Flow": ["Free Cash Flow"]})
    info = t.info or {}

    def r(name, val, fmt):
        return {"text": fmt.format(val), "values": [val]} if val is not None and val == val else None

    mc = info.get("marketCap")
    ratios = {k: v for k, v in {
        "Market Cap": r("Market Cap", mc / cr if mc else None, "₹ {:,.0f} Cr."),
        "Current Price": r("Current Price", info.get("currentPrice"), "₹ {:,.2f}"),
        "Stock P/E": r("P/E", info.get("trailingPE"), "{:.1f}"),
        "Book Value": r("Book Value", info.get("bookValue"), "₹ {:,.1f}"),
        "Dividend Yield": r("Dividend Yield", info.get("dividendYield"), "{:.2f} %"),
        "ROE": r("ROE", (info.get("returnOnEquity") or float("nan")) * 100, "{:.1f} %"),
    }.items() if v}
    if info.get("fiftyTwoWeekHigh"):
        ratios["High / Low"] = {"text": f"₹ {info['fiftyTwoWeekHigh']:,.0f} / {info.get('fiftyTwoWeekLow', 0):,.0f}",
                                "values": [info["fiftyTwoWeekHigh"], info.get("fiftyTwoWeekLow")]}
    if pl.empty and not ratios:
        raise RuntimeError("Yahoo has no statements for this company")
    return {"source": "Yahoo Finance", "name": info.get("longName", sym), "about": (info.get("longBusinessSummary") or "")[:900],
            "ratios": ratios, "pros": [], "cons": [], "growth": {},
            "tables": {"quarters": q, "profit-loss": pl, "balance-sheet": bs, "cash-flow": cf,
                       "ratios": pd.DataFrame(), "shareholding": pd.DataFrame()},
            "basis": "Consolidated", "basis_note": "Figures in Rs. Crores", "sector": info.get("sector", ""),
            "url": f"https://finance.yahoo.com/quote/{sym}.NS/financials",
            "fetched_at": datetime.now().isoformat(timespec="seconds")}


def get(sym: str, force: bool = False) -> dict:
    """Fundamentals for one NSE symbol: fresh cache → Screener → Yahoo → stale cache. Never raises;
    on total failure returns {'error': …}."""
    if not force:
        d = _read_cache(sym, CACHE_HOURS)
        if d:
            return d
    if state.demo_mode():
        return _read_cache(sym, None) or {"error": "Not in the offline snapshot. Switch Demo data off to fetch it."}
    errors = []
    for name, fn in (("Screener", fetch_screener), ("Yahoo", _yahoo_fallback)):
        try:
            d = fn(sym)
            try:
                _cache_path(sym).write_text(_to_json(d), encoding="utf-8")
            except Exception:
                pass
            if errors:
                d["warning"] = "; ".join(errors)
            return d
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__} {str(e)[:80]}")
            log.info("fundamentals %s via %s failed: %s", sym, name, e)
    old = _read_cache(sym, None)
    if old:
        old["warning"] = "Showing the last saved copy — live sources unavailable (" + "; ".join(errors) + ")"
        return old
    return {"error": "Fundamentals unavailable right now (" + "; ".join(errors) + ")"}


def save_to_demo(sym: str) -> bool:
    """Copy a fetched company into the offline snapshot (used by scripts/build_demo_fundamentals.py)."""
    d = get(sym)
    if "error" in d:
        return False
    _cache_path(sym, demo=True).write_text(_to_json(d), encoding="utf-8")
    return True


# ── helpers for the checkpoint metrics ───────────────────────────────────────

def ratio(d: dict, name: str, i: int = 0) -> float:
    try:
        v = d["ratios"][name]["values"][i]
        return float(v) if v is not None else float("nan")
    except (KeyError, IndexError, TypeError):
        return float("nan")


def checkpoint_fill(d: dict) -> dict:
    """Checkpoint inputs derivable from Screener, used when Yahoo's are missing (decimal units)."""
    if not d or "error" in d:
        return {}
    pe, roe, dy = ratio(d, "Stock P/E"), ratio(d, "ROE"), ratio(d, "Dividend Yield")
    bv, px, mc = ratio(d, "Book Value"), ratio(d, "Current Price"), ratio(d, "Market Cap")
    out = {"pe": pe, "roe": roe / 100 if roe == roe else roe, "dividend_yield": dy / 100 if dy == dy else dy,
           "pb": px / bv if bv and bv == bv and bv > 0 and px == px else float("nan"),
           "market_cap": mc * 1e7 if mc == mc else mc}
    pl = d["tables"].get("profit-loss", pd.DataFrame())
    pl = pl[[c for c in pl.columns if c != "TTM"]]
    try:
        s = pl.loc["Sales"].dropna() if "Sales" in pl.index else pl.loc["Revenue"].dropna()
        out["revenue_growth"] = float(s.iloc[-1] / s.iloc[-2] - 1)
        np_ = pl.loc["Net Profit"].dropna()
        out["earnings_growth"] = float(np_.iloc[-1] / np_.iloc[-2] - 1) if np_.iloc[-2] > 0 else float("nan")
        out["profit_margin"] = float(np_.iloc[-1] / s.iloc[-1])
    except Exception:
        pass
    return {k: v for k, v in out.items() if isinstance(v, float) and not math.isnan(v)}
