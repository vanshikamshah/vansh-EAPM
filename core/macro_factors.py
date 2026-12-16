"""How each stock reacts to macro factors (checkpoint 23, extended).

Two complementary views:

1. **Measured sensitivity (statistics).** For each stock, monthly returns over the last 5 years are
   regressed on the market and four macro factors at once:

       r_stock = a + b_mkt·r_Nifty + b_inr·Δ%USDINR + b_oil·Δ%Brent + b_us·Δ(US 10y yield, pp) + b_gold·Δ%Gold + e

   Each b is the stock's move *beyond what the market explains* for a one-unit move in that factor,
   holding the others fixed. t-statistics tell us whether the link is reliable (|t| ≥ 2 ≈ 95%).
   A shock in a what-if scenario then implies  Δr ≈ Σ b_f × shock_f  (+ b_mkt × market move).

2. **Economic exposure (business logic).** A sector map of how domestic interest rates, inflation,
   crude oil and the rupee typically flow through to profits (config/macro.yaml → `exposure`), because
   Indian rates and inflation have no free daily price series to regress on.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Yahoo ticker → (label, transform, standard shock, shock label)
FACTORS = {
    "INR=X": ("Rupee weakness (USD/INR)", "pct", 0.05, "rupee 5% weaker vs USD (and AED)"),
    "BZ=F": ("Crude oil (Brent)", "pct", 0.20, "crude oil +20%"),
    "^TNX": ("US 10-yr yield", "diff", 0.50, "US 10-year yield +0.5 pp"),
    "GC=F": ("Gold", "pct", 0.10, "gold +10%"),
}
MARKET = "^NSEI"


def monthly(prices: pd.DataFrame) -> pd.DataFrame:
    return prices.resample("ME").last()


def factor_moves(prices: pd.DataFrame) -> pd.DataFrame:
    m = monthly(prices[[c for c in FACTORS if c in prices]])
    out = {}
    for t, (label, how, *_r) in FACTORS.items():
        if t not in m:
            continue
        out[t] = m[t].pct_change() if how == "pct" else m[t].diff()   # ^TNX is quoted in percent → diff = pp
    return pd.DataFrame(out)


def sensitivities(stocks: pd.DataFrame, market: pd.Series, factor_prices: pd.DataFrame,
                  min_months: int = 30) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Returns (betas, t-stats, R²) — rows = stocks, columns = 'mkt' + factor tickers."""
    rm = monthly(market.to_frame("mkt")).pct_change()["mkt"]
    F = factor_moves(factor_prices)
    X_all = pd.concat([rm, F], axis=1)
    R = monthly(stocks).pct_change()
    betas, tstats, r2 = {}, {}, {}
    for s in R.columns:
        df = pd.concat([R[s].rename("y"), X_all], axis=1).dropna()
        df = df[(df["y"].abs() < 1.5)]                       # corrupt-data guard
        if len(df) < min_months:
            continue
        y = df["y"].values
        X = np.column_stack([np.ones(len(df)), df[X_all.columns].values])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        resid = y - X @ coef
        dof = max(len(y) - X.shape[1], 1)
        s2 = resid @ resid / dof
        try:
            se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
        except np.linalg.LinAlgError:
            continue
        betas[s] = pd.Series(coef[1:], index=X_all.columns)
        tstats[s] = pd.Series(coef[1:] / np.where(se[1:] > 0, se[1:], np.nan), index=X_all.columns)
        tss = ((y - y.mean()) ** 2).sum()
        r2[s] = 1 - (resid @ resid) / tss if tss > 0 else np.nan
    return pd.DataFrame(betas).T, pd.DataFrame(tstats).T, pd.Series(r2, name="R²")


def shock_impact(betas: pd.DataFrame, shocks: dict[str, float], market_move: float = 0.0) -> pd.Series:
    """Estimated return of each stock for the given factor shocks (plus an optional market move)."""
    out = pd.Series(0.0, index=betas.index)
    for f, x in shocks.items():
        if f in betas:
            out = out + betas[f].fillna(0) * x
    if market_move and "mkt" in betas:
        out = out + betas["mkt"].fillna(0) * market_move
    return out


def standard_impacts(betas: pd.DataFrame) -> pd.DataFrame:
    """Impact of each factor's standard shock, net of the market (rows = stocks)."""
    return pd.DataFrame({t: betas[t] * FACTORS[t][2] for t in FACTORS if t in betas})


def strength(t: float) -> str:
    a = abs(t) if t == t else 0
    return "strong" if a >= 2.5 else "reliable" if a >= 2 else "weak" if a >= 1.2 else "no clear link"


def explain(sym: str, b: pd.Series, t: pd.Series) -> list[str]:
    """Plain-English lines for one stock."""
    lines = []
    if "mkt" in b and b["mkt"] == b["mkt"]:
        lines.append(f"Moves {b['mkt']:.2f}× the Nifty in a typical month (market beta).")
    for f, (label, how, shock, shock_label) in FACTORS.items():
        if f not in b or b[f] != b[f]:
            continue
        eff = b[f] * shock
        st_ = strength(t.get(f, np.nan))
        if st_ == "no clear link":
            lines.append(f"{label}: no clear link (t = {t.get(f, np.nan):.1f}).")
        else:
            lines.append(f"{label}: if {shock_label}, {sym} has tended to move {eff:+.1%} beyond the market "
                         f"({st_} link, t = {t[f]:.1f}).")
    return lines


ALIASES = [("bank", "Financial Services"), ("financ", "Financial Services"), ("insur", "Financial Services"),
           ("nbfc", "Financial Services"), ("broking", "Financial Services"), ("software", "Information Technology"),
           ("it -", "Information Technology"), ("pharma", "Healthcare"), ("hospital", "Healthcare"),
           ("health", "Healthcare"), ("auto", "Automobile"), ("tyre", "Automobile"), ("real estate", "Realty"),
           ("realty", "Realty"), ("cement", "Construction Materials"), ("steel", "Metals & Mining"),
           ("metal", "Metals & Mining"), ("mining", "Metals & Mining"), ("power", "Power"), ("refiner", "Oil Gas"),
           ("oil", "Oil Gas"), ("gas", "Oil Gas"), ("fmcg", "Fast Moving"), ("food", "Fast Moving"),
           ("tobacco", "Fast Moving"), ("personal care", "Fast Moving"), ("chemical", "Chemicals"),
           ("fertil", "Chemicals"), ("paint", "Chemicals"), ("telecom", "Telecommunication"), ("textile", "Textiles"),
           ("capital goods", "Capital Goods"), ("engineering", "Capital Goods"), ("electrical", "Capital Goods"),
           ("defence", "Capital Goods"), ("construction", "Construction"), ("infra", "Construction"),
           ("durable", "Consumer Durables"), ("retail", "Consumer Services"), ("hotel", "Consumer Services"),
           ("leisure", "Consumer Services"), ("media", "Media"), ("entertainment", "Media"),
           ("logistic", "Services"), ("shipping", "Services"), ("aviation", "Consumer Services")]


def exposure_for(industry: str, exposure_cfg: dict) -> dict | None:
    """Industry (NSE label or a Screener sector name) → exposure row from the config."""
    if not industry:
        return None
    low = industry.lower()
    for key, row in exposure_cfg.items():
        if key.lower() in low:
            return row
    for frag, target in ALIASES:
        if frag in low:
            for key, row in exposure_cfg.items():
                if key.lower().startswith(target.lower()):
                    return row
    return None
