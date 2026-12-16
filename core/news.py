"""News for every stock and for the market, from free sources, with sentiment and a 0–100 news score.

Sources (all free):

* **Google News** (RSS, no key) — company headlines from Indian and global outlets, last 30 days.
* **Yahoo Finance** (via yfinance, no key) — company news stream.
* **Economic Times** Markets + Stocks and **Mint** Markets (RSS, no key) — the market-wide feed.
* **Marketaux** (optional, free key: 100 calls a day) — adds articles and its own entity-level sentiment.
  Put ``MARKETAUX_API_TOKEN`` in ``.env`` / Streamlit secrets. Used only when an investor opens a stock,
  never in the bulk funnel scan, so the free allowance is enough.

Stock news is cached on disk for 3 hours, market news for 1 hour. Demo mode reads a bundled snapshot.
We store only headline, source, link and time (never article text) and always link to the publisher.

**From headlines to a news score** (see ``summarise``):

1. Each headline gets a sentiment from −1 to +1 (``core.sentiment``).
2. Recent news matters more: weight = 0.5^(age in days / 5), so a 5-day-old headline counts half.
3. Few articles are not evidence: the average is shrunk towards neutral by n / (n + 5).
4. News score = 50 + 50 × shrunk average → 0 (very negative) … 50 (neutral / no news) … 100.
5. Red-flag events (fraud, regulator action, default …) are counted separately.
"""
from __future__ import annotations

import html
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import numpy as np
import pandas as pd
import requests

from core import sentiment as S
from core import state
from core.config import cache_dir, demo_dir, get_secret, load_yaml

log = logging.getLogger(__name__)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36", "Accept-Language": "en-IN,en;q=0.9"}
COLS = ["title", "source", "url", "published", "provider", "sentiment", "provider_sentiment", "label", "red_flag"]
MARKET_FEEDS = {
    "Economic Times · Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "Economic Times · Stocks": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "Mint · Markets": "https://www.livemint.com/rss/markets",
}
GOOGLE = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
MARKETAUX = "https://api.marketaux.com/v1/news/all"
SECTORS = {
    "Banks & finance": r"\b(bank|banks|banking|nbfc|lender|rbi|credit|loan|psu bank|insurance|insurer)",
    "IT & tech": r"\b(it stocks?|infosys|tcs|wipro|hcl|tech mahindra|software|it sector|ai\b|digital)",
    "Pharma & health": r"\b(pharma|drug|usfda|hospital|healthcare|biotech)",
    "Auto": r"\b(auto|automobile|car sales|two-wheeler|ev\b|electric vehicle|tata motors|maruti)",
    "Energy & oil": r"\b(oil|crude|gas|ongc|reliance|refin|power|energy|coal|solar|renewable)",
    "Metals & mining": r"\b(metal|steel|aluminium|copper|mining|zinc|iron ore)",
    "FMCG & consumer": r"\b(fmcg|consumer|retail|hul\b|itc\b|nestle|britannia|demand)",
    "Realty & infra": r"\b(realty|real estate|housing|cement|infra|construction|l&t)",
    "Gold & commodities": r"\b(gold|silver|commodit)",
    "Rupee & global": r"\b(rupee|dollar|fed\b|us market|wall street|global|fii|fpi|foreign investor)",
}
_SECT = {k: re.compile(v, re.I) for k, v in SECTORS.items()}
_GROUP = {"tata", "adani", "reliance", "bajaj", "birla", "aditya", "godrej", "jindal", "hinduja", "mahindra",
          "jsw", "indian", "india", "bank", "state", "national", "new", "the", "hindustan", "bharat", "united"}


def cfg() -> dict:
    d = {"lookback_days": 30, "half_life_days": 5, "shrink_k": 5, "weight": 0.10, "min_articles": 3,
         "candidates_multiple": 2, "stock_cache_hours": 3, "market_cache_hours": 1, "workers": 8}
    d.update(load_yaml("thresholds").get("news", {}) or {})
    return d


# ── helpers ──────────────────────────────────────────────────────────────────

def clean_name(name: str) -> str:
    n = re.sub(r"\b(limited|ltd\.?|ltd|the|\(india\)|india\s+ltd)\b", "", name or "", flags=re.I)
    return re.sub(r"\s+", " ", n).strip(" .,-")


def _relevant(title: str, sym: str, name: str) -> bool:
    t = title.lower()
    cn = clean_name(name).lower()
    if cn and cn in t:
        return True
    if re.search(rf"\b{re.escape(sym.lower())}\b", t):
        return True
    words = [w for w in re.findall(r"[a-z0-9&]+", cn)]
    if len(words) >= 2 and " ".join(words[:2]) in t:
        return True
    first = words[0] if words else ""
    return len(first) >= 5 and first not in _GROUP and re.search(rf"\b{re.escape(first)}\b", t) is not None


def _ts(x) -> pd.Timestamp | None:
    if not x:
        return None
    try:
        return pd.Timestamp(parsedate_to_datetime(x)).tz_convert("UTC")
    except Exception:
        try:
            t = pd.Timestamp(x)
            return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        except Exception:
            return None


def _rss(url: str, provider: str, timeout: int = 12) -> list[dict]:
    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        src_el = it.find("source")
        src = (src_el.text or "").strip() if src_el is not None else ""
        if provider == "Google News" and src and title.endswith(" - " + src):
            title = title[: -len(src) - 3].strip()
        out.append({"title": title, "source": src or provider.split(" · ")[0], "url": it.findtext("link") or "",
                    "published": _ts(it.findtext("pubDate")), "provider": provider})
    return out


def _google(query: str, days: int) -> list[dict]:
    return _rss(GOOGLE.format(q=quote_plus(f"{query} when:{days}d")), "Google News")


def _yahoo(sym: str) -> list[dict]:
    import yfinance as yf

    out = []
    for n in (yf.Ticker(sym if sym.startswith("^") else f"{sym}.NS").news or []):
        c = n.get("content", n)
        url = (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or ""
        out.append({"title": (c.get("title") or "").strip(), "source": (c.get("provider") or {}).get("displayName")
                    or "Yahoo Finance", "url": url, "published": _ts(c.get("pubDate")), "provider": "Yahoo Finance"})
    return out


def _marketaux(sym: str, days: int) -> list[dict]:
    token = get_secret("MARKETAUX_API_TOKEN")
    if not token:
        return []
    after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")
    out = []
    try:
        r = requests.get(MARKETAUX, params={"symbols": f"{sym}.NS", "filter_entities": "true", "language": "en",
                                            "published_after": after, "api_token": token}, timeout=12)
        if r.status_code != 200:
            log.info("Marketaux returned HTTP %s", r.status_code)   # never log the URL: it holds the key
            return []
        for a in r.json().get("data", []):
            ents = [e.get("sentiment_score") for e in a.get("entities", []) if e.get("sentiment_score") is not None]
            out.append({"title": (a.get("title") or "").strip(), "source": a.get("source") or "Marketaux",
                        "url": a.get("url") or "", "published": _ts(a.get("published_at")), "provider": "Marketaux",
                        "provider_sentiment": float(np.mean(ents)) if ents else np.nan})
    except Exception as e:
        log.info("Marketaux unavailable: %s", type(e).__name__)
    return out


def _frame(rows: list[dict], days: int) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=COLS)
    df = pd.DataFrame(rows)
    df = df[df["title"].astype(str).str.len() > 12].copy()
    df["published"] = pd.to_datetime(df["published"], utc=True, errors="coerce")
    cut = as_of() - pd.Timedelta(days=days)
    df = df[df["published"].notna() & (df["published"] >= cut)]
    # de-duplicate the same story syndicated by several outlets
    df["_k"] = df["title"].str.lower().str.replace(r"[^a-z0-9 ]", "", regex=True).str.slice(0, 70)
    df = df.sort_values("published", ascending=False).drop_duplicates("_k").drop(columns="_k")
    return _rescore(df).reindex(columns=COLS).reset_index(drop=True)


def _rescore(df: pd.DataFrame) -> pd.DataFrame:
    """(Re)compute tone, label and red flag from the headline, so cached news always uses the current engine."""
    if df.empty:
        return df
    df = df.copy()
    if "provider_sentiment" not in df:
        df["provider_sentiment"] = np.nan
    ours = df["title"].map(S.score)
    df["sentiment"] = np.where(df["provider_sentiment"].notna(), 0.5 * ours + 0.5 * df["provider_sentiment"], ours)
    df["label"] = df["sentiment"].map(S.label)
    df["red_flag"] = df["title"].map(S.red_flag)
    return df


def _path(kind: str, key: str, demo: bool):
    d = (demo_dir() if demo else cache_dir()) / "news" / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key.upper().replace('^', '_')}.parquet"


def _read(kind: str, key: str, max_age_h: float) -> pd.DataFrame | None:
    for demo in ([True] if state.demo_mode() else [False, True]):
        p = _path(kind, key, demo)
        if p.exists():
            fresh = datetime.now() - datetime.fromtimestamp(p.stat().st_mtime) < timedelta(hours=max_age_h)
            if demo or fresh:
                try:
                    return _rescore(pd.read_parquet(p))
                except Exception:
                    pass
    return None


def _write(kind: str, key: str, df: pd.DataFrame, demo: bool = False) -> None:
    try:
        df.to_parquet(_path(kind, key, demo), index=False)
    except Exception as e:
        log.info("news cache write failed: %s", e)


# ── public API ───────────────────────────────────────────────────────────────

def stock_news(sym: str, name: str = "", deep: bool = True, force: bool = False) -> pd.DataFrame:
    """Last ``lookback_days`` of headlines about one stock, newest first, with sentiment.
    ``deep`` adds Marketaux (if a key is set); the bulk funnel scan uses deep=False."""
    c = cfg()
    kind = "stock_deep" if deep and not state.demo_mode() and get_secret("MARKETAUX_API_TOKEN") else "stock"
    if not force:
        hit = _read(kind, sym, c["stock_cache_hours"])
        if hit is not None:
            return hit
    if state.demo_mode():
        return pd.DataFrame(columns=COLS)
    rows: list[dict] = []
    q = f'"{clean_name(name)}"' if name else sym
    for fn in (lambda: _google(q, c["lookback_days"]), lambda: _yahoo(sym)):
        try:
            rows += fn()
        except Exception as e:
            log.info("news source failed for %s: %s", sym, type(e).__name__)
    if name:
        rows = [r for r in rows if r["provider"] != "Google News" or _relevant(r["title"], sym, name)]
    if deep:
        rows += _marketaux(sym, c["lookback_days"])
    df = _frame(rows, c["lookback_days"])
    _write(kind, sym, df)
    return df


def market_news(force: bool = False) -> pd.DataFrame:
    """India market headlines from the last 3 days (ET, Mint, Google News), newest first."""
    c = cfg()
    if not force:
        hit = _read("market", "MARKET", c["market_cache_hours"])
        if hit is not None:
            return hit
    if state.demo_mode():
        return pd.DataFrame(columns=COLS)
    rows: list[dict] = []
    for prov, url in MARKET_FEEDS.items():
        try:
            rows += _rss(url, prov)
        except Exception as e:
            log.info("feed %s failed: %s", prov, type(e).__name__)
    try:
        rows += _google("Sensex OR Nifty", 3)
    except Exception as e:
        log.info("Google market news failed: %s", type(e).__name__)
    df = _frame(rows, 3)
    _write("market", "MARKET", df)
    return df


def as_of() -> pd.Timestamp:
    """'Now' for news ageing: the real clock, or the snapshot date in demo mode."""
    if state.demo_mode():
        p = demo_dir() / "news" / "as_of.txt"
        if p.exists():
            try:
                return pd.Timestamp(p.read_text().strip()).tz_convert("UTC")
            except Exception:
                pass
    return pd.Timestamp.now(tz="UTC")


def summarise(df: pd.DataFrame, now: pd.Timestamp | None = None) -> dict:
    """Turn a stock's headlines into the numbers used by the score (see module docstring)."""
    c = cfg()
    now = now or as_of()
    out = {"n": 0, "n7": 0, "pos": 0, "neg": 0, "neu": 0, "raw": 0.0, "score": 0.0, "news_score": 50.0,
           "label": "No news", "trend": np.nan, "buzz": np.nan, "red_flags": [], "latest": None,
           "confidence": "none"}
    if df is None or df.empty:
        return out
    d = df.dropna(subset=["published"]).copy()
    d["age"] = (now - pd.to_datetime(d["published"], utc=True)).dt.total_seconds() / 86400
    d = d[(d["age"] >= -1) & (d["age"] <= c["lookback_days"])]
    if d.empty:
        return out
    w = 0.5 ** (d["age"].clip(lower=0) / c["half_life_days"])
    raw = float((w * d["sentiment"]).sum() / w.sum())
    n = len(d)
    shrunk = raw * n / (n + c["shrink_k"])
    last7, prev = d[d["age"] <= 7], d[d["age"] > 7]
    span_prev = max(c["lookback_days"] - 7, 1)
    out.update({
        "n": n, "n7": len(last7), "pos": int((d["label"] == "Positive").sum()),
        "neg": int((d["label"] == "Negative").sum()), "neu": int((d["label"] == "Neutral").sum()),
        "raw": raw, "score": shrunk, "news_score": float(np.clip(50 + 50 * shrunk, 0, 100)),
        "label": S.label(shrunk) if n >= c["min_articles"] else "Too little news",
        "trend": float(last7["sentiment"].mean() - d["sentiment"].mean()) if len(last7) >= 2 else np.nan,
        "buzz": float((len(last7) / 7) / (len(prev) / span_prev)) if len(prev) else np.nan,
        "latest": d["published"].max(),
        "confidence": "high" if n >= 12 else "medium" if n >= c["min_articles"] else "low",
        "red_flags": [(r.red_flag, r.title, r.published, r.url, r.source)
                      for r in d[d["red_flag"].notna()].itertuples()],
    })
    return out


def daily(df: pd.DataFrame) -> pd.DataFrame:
    """Daily average sentiment and article count (IST dates) for charts."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["sentiment", "articles"])
    d = df.copy()
    d["day"] = pd.to_datetime(d["published"], utc=True).dt.tz_convert("Asia/Kolkata").dt.normalize().dt.tz_localize(None)
    g = d.groupby("day").agg(sentiment=("sentiment", "mean"), articles=("title", "size"))
    return g.sort_index()


def sector_mood(df: pd.DataFrame) -> pd.DataFrame:
    """Which sectors the market headlines talk about, and in what tone."""
    rows = []
    for sec, rx in _SECT.items():
        m = df[df["title"].map(lambda t: bool(rx.search(str(t))))] if not df.empty else df
        if len(m):
            rows.append({"sector": sec, "articles": len(m), "sentiment": float(m["sentiment"].mean()),
                         "positive": int((m["label"] == "Positive").sum()),
                         "negative": int((m["label"] == "Negative").sum())})
    return pd.DataFrame(rows).sort_values("articles", ascending=False) if rows else pd.DataFrame(
        columns=["sector", "articles", "sentiment", "positive", "negative"])


def market_mood(df: pd.DataFrame | None = None) -> dict:
    df = market_news() if df is None else df
    s = summarise(df)
    n = max(len(df), 1)
    s["breadth"] = (s["pos"] - s["neg"]) / n          # share of positive minus share of negative headlines
    s["verdict"] = ("Upbeat" if s["score"] >= 0.08 else "Gloomy" if s["score"] <= -0.08 else "Mixed") \
        if len(df) else "No data"
    return s


def funnel_scores(symbols: list[str], names: dict[str, str]) -> pd.DataFrame:
    """News score for a batch of stocks (parallel, cached; never raises). Index = symbol."""
    c = cfg()

    def one(sym: str) -> dict:
        try:
            s = summarise(stock_news(sym, names.get(sym, ""), deep=False))
        except Exception:
            s = summarise(pd.DataFrame(columns=COLS))
        flags = sorted({f[0] for f in s["red_flags"]})
        return {"symbol": sym, "news_score": s["news_score"], "news_n": s["n"], "news_label": s["label"],
                "news_red": " · ".join(flags), "news_red_title": s["red_flags"][0][1] if s["red_flags"] else ""}

    if not symbols:
        return pd.DataFrame(columns=["news_score", "news_n", "news_label", "news_red", "news_red_title"])
    with ThreadPoolExecutor(max_workers=int(c["workers"])) as ex:
        rows = list(ex.map(one, symbols))
    return pd.DataFrame(rows).set_index("symbol")


def snapshot_to_demo(symbols: list[str], names: dict[str, str]) -> int:
    """Copy fresh stock + market news into data/demo/news so demo mode has realistic headlines."""
    n = 0
    for s in symbols:
        df = stock_news(s, names.get(s, ""), deep=False)
        _write("stock", s, df, demo=True)
        n += len(df)
    _write("market", "MARKET", market_news(), demo=True)
    (demo_dir() / "news" / "as_of.txt").write_text(pd.Timestamp.now(tz="UTC").isoformat())
    return n
