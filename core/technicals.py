"""Technical analysis: OHLC data and indicators (pure pandas), plus a TradingView-style signal summary.

Indicators (standard definitions):
- SMA(n): simple moving average of close.          EMA(n): exponential, α = 2/(n+1).
- Bollinger(20, 2): SMA20 ± 2·σ20.
- RSI(14) (Wilder): 100 − 100/(1 + avg gain/avg loss), smoothed with α = 1/14.
- MACD(12, 26, 9): EMA12 − EMA26; signal = EMA9 of MACD; histogram = MACD − signal.
- Stochastic(14, 3): %K = 100·(C − L14)/(H14 − L14); %D = SMA3(%K).
- ATR(14) (Wilder): smoothed true range = max(H−L, |H−C₋₁|, |L−C₋₁|).
- Classic pivot points from the previous period's H, L, C: P = (H+L+C)/3, R1 = 2P−L, S1 = 2P−H, R2 = P+(H−L), S2 = P−(H−L).
- Heikin-Ashi candles: HA close = (O+H+L+C)/4, HA open = average of the previous HA open and close.

Educational only — technical signals are not recommendations.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from core import state
from core.config import cache_dir

log = logging.getLogger(__name__)

# interval → (yfinance interval, max lookback the source allows, label)
INTERVALS = {"15m": ("15m", "60d", "15 min"), "1h": ("60m", "730d", "1 hour"), "1D": ("1d", "max", "Daily"),
             "1W": ("1wk", "max", "Weekly"), "1M": ("1mo", "max", "Monthly")}


# ── data ─────────────────────────────────────────────────────────────────────

def get_ohlc(sym: str, interval: str = "1D") -> pd.DataFrame:
    """Open/High/Low/Close/Volume (split- and dividend-adjusted) for an NSE symbol or Yahoo index.

    Daily/weekly/monthly bars are cached on disk for a day; intraday bars are fetched fresh. Empty frame
    in demo mode or on failure (the caller falls back to close-only data).
    """
    if state.demo_mode():
        return pd.DataFrame()
    yi, period, _ = INTERVALS[interval]
    from core.providers.yf import to_yahoo

    f = cache_dir() / "ohlc" / f"{sym.replace('^', '_')}_{interval}.parquet"
    if interval in ("1D", "1W", "1M") and f.exists():
        if datetime.now() - datetime.fromtimestamp(f.stat().st_mtime) < timedelta(hours=6):
            return pd.read_parquet(f)
    try:
        import yfinance as yf

        df = yf.Ticker(to_yahoo(sym)).history(period=period, interval=yi, auto_adjust=True)
    except Exception as e:
        log.info("OHLC %s %s failed: %s", sym, interval, e)
        return pd.read_parquet(f) if f.exists() else pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    if df.index.tz is not None:
        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
    if interval in ("1D", "1W", "1M"):
        f.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(f)
    return df


def from_close(close: pd.Series, volume: pd.Series | None = None) -> pd.DataFrame:
    """Close-only fallback (demo mode): O = previous close, H/L = max/min of O and C."""
    c = close.dropna()
    o = c.shift(1).fillna(c)
    df = pd.DataFrame({"Open": o, "High": np.maximum(o, c), "Low": np.minimum(o, c), "Close": c})
    df["Volume"] = volume.reindex(c.index) if volume is not None else np.nan
    return df


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    return df.resample(rule).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last",
                                  "Volume": "sum"}).dropna(subset=["Close"])


# ── indicators ───────────────────────────────────────────────────────────────

def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def bollinger(s: pd.Series, n: int = 20, k: float = 2.0) -> tuple[pd.Series, pd.Series, pd.Series]:
    m, sd = s.rolling(n).mean(), s.rolling(n).std(ddof=0)
    return m + k * sd, m, m - k * sd


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).where(dn != 0, 100.0)


def macd(s: pd.Series, fast: int = 12, slow: int = 26, sig: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    m = ema(s, fast) - ema(s, slow)
    sg = ema(m, sig)
    return m, sg, m - sg


def stochastic(df: pd.DataFrame, n: int = 14, d: int = 3) -> tuple[pd.Series, pd.Series]:
    lo, hi = df["Low"].rolling(n).min(), df["High"].rolling(n).max()
    k = 100 * (df["Close"] - lo) / (hi - lo).replace(0, np.nan)
    return k, k.rolling(d).mean()


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
    ha = pd.DataFrame(index=df.index)
    ha["Close"] = (df["Open"] + df["High"] + df["Low"] + df["Close"]) / 4
    o = np.empty(len(df))
    o[0] = (df["Open"].iloc[0] + df["Close"].iloc[0]) / 2
    hc = ha["Close"].values
    for i in range(1, len(df)):
        o[i] = (o[i - 1] + hc[i - 1]) / 2
    ha["Open"] = o
    ha["High"] = pd.concat([df["High"], ha["Open"], ha["Close"]], axis=1).max(axis=1)
    ha["Low"] = pd.concat([df["Low"], ha["Open"], ha["Close"]], axis=1).min(axis=1)
    ha["Volume"] = df["Volume"]
    return ha[["Open", "High", "Low", "Close", "Volume"]]


def pivots(df: pd.DataFrame) -> dict[str, float]:
    """Classic pivots from the last COMPLETED month (for daily charts)."""
    m = resample(df, "ME")
    if len(m) < 2:
        return {}
    h, l_, c = m["High"].iloc[-2], m["Low"].iloc[-2], m["Close"].iloc[-2]
    p = (h + l_ + c) / 3
    return {"R2": p + (h - l_), "R1": 2 * p - l_, "Pivot": p, "S1": 2 * p - h, "S2": p - (h - l_)}


# ── signal summary (TradingView-style) ───────────────────────────────────────

def signals(df: pd.DataFrame) -> dict:
    """Buy/Neutral/Sell votes from moving averages and oscillators on the latest bar."""
    c = df["Close"]
    last = float(c.iloc[-1])
    ma_rows = []
    for n in (10, 20, 50, 100, 200):
        for kind, fn in (("SMA", sma), ("EMA", ema)):
            v = fn(c, n).iloc[-1]
            if pd.notna(v):
                ma_rows.append((f"{kind} {n}", float(v), "Buy" if last > v else "Sell"))
    osc = []
    r = rsi(c).iloc[-1]
    if pd.notna(r):
        osc.append(("RSI (14)", float(r), "Buy" if r < 30 else "Sell" if r > 70 else "Neutral"))
    k, d = stochastic(df)
    if pd.notna(k.iloc[-1]) and pd.notna(d.iloc[-1]):
        osc.append(("Stochastic %K (14,3)", float(k.iloc[-1]),
                    "Buy" if k.iloc[-1] < 20 and k.iloc[-1] > d.iloc[-1] else
                    "Sell" if k.iloc[-1] > 80 and k.iloc[-1] < d.iloc[-1] else "Neutral"))
    m, sg, _ = macd(c)
    if pd.notna(m.iloc[-1]):
        osc.append(("MACD (12,26)", float(m.iloc[-1]), "Buy" if m.iloc[-1] > sg.iloc[-1] else "Sell"))
    mom = c.iloc[-1] / c.iloc[-11] - 1 if len(c) > 11 else np.nan
    if pd.notna(mom):
        osc.append(("Momentum (10)", float(mom * 100), "Buy" if mom > 0 else "Sell"))
    up, mid, lo = bollinger(c)
    if pd.notna(up.iloc[-1]):
        osc.append(("Bollinger position", float((last - lo.iloc[-1]) / (up.iloc[-1] - lo.iloc[-1]) * 100),
                    "Buy" if last < lo.iloc[-1] else "Sell" if last > up.iloc[-1] else "Neutral"))

    def score(rows):
        b = sum(1 for *_, s in rows if s == "Buy")
        s_ = sum(1 for *_, s in rows if s == "Sell")
        n = sum(1 for *_, s in rows if s == "Neutral")
        sc = (b - s_) / max(len(rows), 1)
        return {"buy": b, "sell": s_, "neutral": n, "score": sc, "label": label(sc)}

    allr = ma_rows + osc
    trend = []
    s50, s200 = sma(c, 50), sma(c, 200)
    if pd.notna(s200.iloc[-1]):
        trend.append(f"Price is {'above' if last > s200.iloc[-1] else 'below'} its 200-day average "
                     f"({'long-term uptrend' if last > s200.iloc[-1] else 'long-term downtrend'}).")
        cross = (s50 > s200).astype(int).diff().iloc[-60:]
        if (cross == 1).any():
            trend.append(f"Golden cross (50-day rose above 200-day) on {cross[cross == 1].index[-1]:%d %b %Y}.")
        if (cross == -1).any():
            trend.append(f"Death cross (50-day fell below 200-day) on {cross[cross == -1].index[-1]:%d %b %Y}.")
    if pd.notna(r):
        trend.append(f"RSI {r:.0f}: " + ("overbought — rallies often pause here." if r > 70 else
                                         "oversold — selling may be overdone." if r < 30 else "neutral momentum."))
    return {"ma": ma_rows, "osc": osc, "ma_score": score(ma_rows), "osc_score": score(osc), "all": score(allr),
            "notes": trend}


def label(sc: float) -> str:
    return ("Strong buy" if sc > 0.5 else "Buy" if sc > 0.1 else "Strong sell" if sc < -0.5 else
            "Sell" if sc < -0.1 else "Neutral")
