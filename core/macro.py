"""Stage 02 — macroeconomic & market analysis from market prices (pure functions).

- Market regime:     index vs its 200-day average (bull above, bear below) and 6/12-month returns
- Volatility regime: India VIX today vs its 1-year range (percentile)
- Rupee trend:       1-year change in INR per AED (positive = rupee weaker)
- Sector outlook:    3/6/12-month returns of NSE sector indices and whether each is above its 200-day average
- Verdict:           'Supportive' / 'Neutral' / 'Cautious' from the signals above
"""
from __future__ import annotations

import pandas as pd


def regime(index_prices: pd.Series) -> dict:
    p = index_prices.dropna()
    ma = p.rolling(200).mean()
    last = float(p.iloc[-1])

    def ret(days):
        return float(p.iloc[-1] / p.iloc[-days] - 1) if len(p) > days else float("nan")

    hi = float(p.tail(252).max())
    return {"level": last, "ma200": float(ma.iloc[-1]), "above_ma": last >= float(ma.iloc[-1]),
            "ret_3m": ret(63), "ret_6m": ret(126), "ret_12m": ret(252), "off_high": last / hi - 1}


def vix_state(vix: pd.Series) -> dict:
    v = vix.dropna().tail(252)
    if v.empty:
        return {}
    now = float(v.iloc[-1])
    return {"level": now, "pctile": float((v < now).mean()), "median": float(v.median())}


def sector_table(prices: pd.DataFrame, names: dict[str, str]) -> pd.DataFrame:
    rows = []
    for t, n in names.items():
        if t not in prices or prices[t].dropna().shape[0] < 260:
            continue
        r = regime(prices[t])
        rows.append({"Sector": n, "3 months": r["ret_3m"], "6 months": r["ret_6m"], "12 months": r["ret_12m"],
                     "Trend": "▲ above 200-day" if r["above_ma"] else "▼ below 200-day"})
    df = pd.DataFrame(rows)
    return df.sort_values("6 months", ascending=False) if len(df) else df


def verdict(reg: dict, vix: dict, fx_1y: float | None) -> tuple[str, str, list[str]]:
    """Returns (decision chip, label, reasons)."""
    score, why = 0, []
    if reg["above_ma"]:
        score += 1
        why.append("The market is above its 200-day average (uptrend).")
    else:
        score -= 1
        why.append("The market is below its 200-day average (downtrend).")
    if vix:
        if vix["pctile"] >= 0.8:
            score -= 1
            why.append(f"Volatility is high (India VIX {vix['level']:.1f}, higher than {vix['pctile']:.0%} of the past year).")
        elif vix["pctile"] <= 0.4:
            score += 1
            why.append(f"Volatility is calm (India VIX {vix['level']:.1f}).")
        else:
            why.append(f"Volatility is normal (India VIX {vix['level']:.1f}).")
    if fx_1y is not None:
        if fx_1y > 0.05:
            score -= 1
            why.append(f"The rupee weakened {fx_1y:.1%} vs AED over the year — a headwind for AED returns.")
        elif fx_1y > 0:
            why.append(f"The rupee weakened {fx_1y:.1%} vs AED over the year — a mild headwind.")
        else:
            why.append(f"The rupee strengthened {-fx_1y:.1%} vs AED over the year — a tailwind for AED returns.")
    if reg["off_high"] < -0.15:
        why.append(f"The market is {reg['off_high']:.0%} below its 1-year high — cheaper, but in a correction.")
    if score >= 1:
        return "proceed", "Supportive", why
    if score <= -1:
        return "investigate", "Cautious", why
    return "investigate", "Neutral", why
