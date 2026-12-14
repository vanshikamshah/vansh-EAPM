"""Checkpoint metrics — pure functions, no I/O.

Conventions (stated once, used everywhere):
- Input prices are daily, dividend/split-adjusted (total-return) closes.
- Returns are simple returns r_t = P_t / P_{t-1} − 1.
- Annualisation uses 252 trading days: mean × 252, volatility × √252.
- Monthly returns (month-end prices) are used where they are more meaningful:
  median return, % positive months, upside/downside capture.
- Daily returns are used for volatility, VaR/ES, skewness, kurtosis, beta and tracking error.
- `rf` is an annual risk-free rate (decimal); its daily equivalent is (1+rf)^(1/252) − 1.
- Return figures used in ratios (Sharpe, Sortino, Treynor, Jensen, IR) are the
  annualised ARITHMETIC mean of daily returns; Calmar uses CAGR (geometric).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252


# ── basics ───────────────────────────────────────────────────────────────────

def returns(prices: pd.Series) -> pd.Series:
    """Simple daily returns: r_t = P_t / P_{t−1} − 1 (NaNs dropped)."""
    return prices.dropna().pct_change().dropna()


def monthly_returns(prices: pd.Series) -> pd.Series:
    """Month-end to month-end simple returns."""
    p = prices.dropna()
    return p.groupby(p.index.to_period("M")).last().pct_change().dropna()


def rf_daily(rf: float) -> float:
    """Daily risk-free rate from annual: (1 + rf)^(1/252) − 1."""
    return (1 + rf) ** (1 / TRADING_DAYS) - 1


def mean_return(r: pd.Series) -> float:
    """Annualised arithmetic mean: mean(r_daily) × 252.   [checkpoint: mean return]"""
    return float(r.mean() * TRADING_DAYS)


def cagr(prices: pd.Series) -> float:
    """Compound annual growth rate: (P_end / P_start)^(252 / N) − 1, N = number of daily returns."""
    p = prices.dropna()
    n = len(p) - 1
    if n <= 0 or p.iloc[0] <= 0:
        return float("nan")
    return float((p.iloc[-1] / p.iloc[0]) ** (TRADING_DAYS / n) - 1)


def median_monthly_return(prices: pd.Series) -> float:
    """Median of monthly returns (not annualised)."""
    return float(monthly_returns(prices).median())


def variance(r: pd.Series) -> float:
    """Annualised variance: var(r_daily, ddof=1) × 252."""
    return float(r.var(ddof=1) * TRADING_DAYS)


def volatility(r: pd.Series) -> float:
    """Annualised standard deviation: std(r_daily, ddof=1) × √252."""
    return float(r.std(ddof=1) * math.sqrt(TRADING_DAYS))


def downside_deviation(r: pd.Series, mar: float = 0.0) -> float:
    """Annualised downside deviation below a daily minimum acceptable return (MAR):
    √( mean( min(r − MAR, 0)² ) ) × √252."""
    d = np.minimum(r - mar, 0.0)
    return float(math.sqrt((d ** 2).mean()) * math.sqrt(TRADING_DAYS))


# ── drawdowns ────────────────────────────────────────────────────────────────

def drawdown_series(prices: pd.Series) -> pd.Series:
    """Drawdown at each date: P_t / max(P_0..P_t) − 1 (≤ 0)."""
    p = prices.dropna()
    return p / p.cummax() - 1


def max_drawdown(prices: pd.Series) -> float:
    """Maximum drawdown: min over t of (P_t / running peak − 1). Negative number."""
    dd = drawdown_series(prices)
    return float(dd.min()) if len(dd) else float("nan")


def recovery_days(prices: pd.Series) -> float:
    """Trading days from the max-drawdown trough until the previous peak is regained.
    Returns NaN if the price has not yet recovered (still under water)."""
    p = prices.dropna()
    dd = drawdown_series(p)
    if dd.empty or dd.min() == 0:
        return 0.0
    trough = dd.idxmin()
    peak_level = p.loc[:trough].max()
    after = p.loc[trough:]
    rec = after[after >= peak_level]
    if rec.empty:
        return float("nan")
    return float(len(p.loc[trough:rec.index[0]]) - 1)


def longest_underwater_days(prices: pd.Series) -> int:
    """Longest run of consecutive trading days spent below a previous peak."""
    under = (drawdown_series(prices) < 0).astype(int)
    if under.empty:
        return 0
    runs = under.groupby((under != under.shift()).cumsum()).cumsum()
    return int(runs.max())


# ── tail risk ────────────────────────────────────────────────────────────────

def var_historical(r: pd.Series, level: float = 0.95) -> float:
    """Historical Value-at-Risk (daily): the (1 − level) quantile of returns. Negative number;
    e.g. −0.03 means 'on 5% of days you lose 3% or more'."""
    return float(np.quantile(r.dropna(), 1 - level))


def expected_shortfall(r: pd.Series, level: float = 0.95) -> float:
    """Historical Expected Shortfall / CVaR (daily): mean of returns at or below VaR."""
    v = var_historical(r, level)
    tail = r[r <= v]
    return float(tail.mean()) if len(tail) else v


def var_parametric(r: pd.Series, level: float = 0.95) -> float:
    """Parametric (normal) daily VaR: μ + z_(1−level) · σ."""
    from scipy.stats import norm

    return float(r.mean() + norm.ppf(1 - level) * r.std(ddof=1))


def pct_positive_months(prices: pd.Series) -> float:
    """Return consistency: share of months with a positive return."""
    m = monthly_returns(prices)
    return float((m > 0).mean()) if len(m) else float("nan")


# ── distribution ─────────────────────────────────────────────────────────────

def skewness(r: pd.Series) -> float:
    """Sample skewness (bias-corrected, as pandas): negative = fatter left tail (big falls)."""
    return float(r.skew())


def excess_kurtosis(r: pd.Series) -> float:
    """Sample excess kurtosis (normal = 0): high = more extreme days than a bell curve."""
    return float(r.kurt())


# ── systematic risk (vs benchmark) ───────────────────────────────────────────

def _align(r: pd.Series, rb: pd.Series) -> tuple[pd.Series, pd.Series]:
    df = pd.concat([r, rb], axis=1, join="inner").dropna()
    return df.iloc[:, 0], df.iloc[:, 1]


def beta(r: pd.Series, rb: pd.Series) -> float:
    """β = Cov(r, r_b) / Var(r_b), on overlapping daily returns."""
    a, b = _align(r, rb)
    vb = b.var(ddof=1)
    return float(a.cov(b) / vb) if vb > 0 else float("nan")


def jensen_alpha(r: pd.Series, rb: pd.Series, rf: float) -> float:
    """Jensen's alpha (annualised): α = R̄ − [rf + β (R̄_b − rf)], with R̄ = annualised mean returns."""
    a, b = _align(r, rb)
    bt = beta(a, b)
    return float(mean_return(a) - (rf + bt * (mean_return(b) - rf)))


def r_squared(r: pd.Series, rb: pd.Series) -> float:
    """R² of the market-model regression = correlation(r, r_b)²: share of variance explained by the market."""
    a, b = _align(r, rb)
    c = a.corr(b)
    return float(c ** 2) if not np.isnan(c) else float("nan")


def risk_split(r: pd.Series, rb: pd.Series) -> tuple[float, float]:
    """Annualised (systematic, unsystematic) variance: σ²_sys = β² σ²_b, σ²_unsys = σ² − σ²_sys."""
    a, b = _align(r, rb)
    bt = beta(a, b)
    sys = bt ** 2 * variance(b)
    return float(sys), float(max(variance(a) - sys, 0.0))


def capture_ratios(prices: pd.Series, bench_prices: pd.Series) -> tuple[float, float]:
    """Monthly (upside, downside) capture:
    up = mean(r | r_b > 0) / mean(r_b | r_b > 0);  down = mean(r | r_b < 0) / mean(r_b | r_b < 0).
    Up > 1 and down < 1 is the ideal combination."""
    a, b = _align(monthly_returns(prices), monthly_returns(bench_prices))
    up, dn = b > 0, b < 0
    upc = a[up].mean() / b[up].mean() if up.any() else float("nan")
    dnc = a[dn].mean() / b[dn].mean() if dn.any() else float("nan")
    return float(upc), float(dnc)


def tracking_error(r: pd.Series, rb: pd.Series) -> float:
    """Annualised std of active returns (r − r_b)."""
    a, b = _align(r, rb)
    return volatility(a - b)


def multi_beta(r: pd.Series, factors: pd.DataFrame) -> pd.Series:
    """OLS slopes of r on several factors at once: r = a + Σ bₖ·fₖ + e (checkpoint 23, macro sensitivity).
    E.g. factors = market return and the change in INR per AED → the second slope is the stock's
    rupee sensitivity after removing the market effect."""
    df = pd.concat([r.rename("_y"), factors], axis=1, join="inner").dropna()
    if len(df) < 30:
        return pd.Series(np.nan, index=factors.columns)
    X = np.column_stack([np.ones(len(df)), df[factors.columns].to_numpy()])
    coef, *_ = np.linalg.lstsq(X, df["_y"].to_numpy(), rcond=None)
    return pd.Series(coef[1:], index=factors.columns)


# ── risk-adjusted performance ────────────────────────────────────────────────

def sharpe_ratio(ann_return: float, ann_vol: float, rf: float) -> float:
    """Sharpe = (R − rf) / σ.  Example: (20% − 4%) / 30% = 0.533."""
    return (ann_return - rf) / ann_vol if ann_vol > 0 else float("nan")


def sortino_ratio(ann_return: float, downside_dev: float, rf: float) -> float:
    """Sortino = (R − rf) / downside deviation."""
    return (ann_return - rf) / downside_dev if downside_dev > 0 else float("nan")


def treynor_ratio(ann_return: float, beta_: float, rf: float) -> float:
    """Treynor = (R − rf) / β."""
    return (ann_return - rf) / beta_ if beta_ and beta_ > 0 else float("nan")


def calmar_ratio(cagr_: float, max_dd: float) -> float:
    """Calmar = CAGR / |max drawdown|."""
    return cagr_ / abs(max_dd) if max_dd < 0 else float("nan")


def information_ratio(r: pd.Series, rb: pd.Series) -> float:
    """IR = annualised mean active return / tracking error."""
    a, b = _align(r, rb)
    te = tracking_error(a, b)
    return float(mean_return(a - b) / te) if te > 0 else float("nan")


def omega_ratio(r: pd.Series, threshold: float = 0.0) -> float:
    """Omega(τ) = Σ max(r − τ, 0) / Σ max(τ − r, 0), on daily returns (τ daily)."""
    gains = np.maximum(r - threshold, 0).sum()
    losses = np.maximum(threshold - r, 0).sum()
    return float(gains / losses) if losses > 0 else float("nan")


def momentum_12_1(prices: pd.Series) -> float:
    """12-1 momentum: return from 12 months ago to 1 month ago (skips the latest month)."""
    p = prices.dropna()
    if len(p) < 253:
        return float("nan")
    return float(p.iloc[-22] / p.iloc[-253] - 1)


# ── one-stop table ───────────────────────────────────────────────────────────

def stock_metrics(prices: pd.Series, bench_prices: pd.Series, rf: float) -> dict:
    """All price-based checkpoint metrics for one stock (dict of floats)."""
    p = prices.dropna()
    r = returns(p)
    rb = returns(bench_prices)
    rfd = rf_daily(rf)
    mr, vol, dd_ = mean_return(r), volatility(r), downside_deviation(r, rfd)
    mdd, cg, bt = max_drawdown(p), cagr(p), beta(r, rb)
    sys_v, unsys_v = risk_split(r, rb)
    upc, dnc = capture_ratios(p, bench_prices)
    return {
        "mean_return": mr, "cagr": cg, "median_monthly_return": median_monthly_return(p),
        "variance": variance(r), "volatility": vol, "downside_deviation": dd_,
        "max_drawdown": mdd, "recovery_days": recovery_days(p),
        "longest_underwater_days": longest_underwater_days(p),
        "var_95_daily": var_historical(r, 0.95), "es_95_daily": expected_shortfall(r, 0.95),
        "pct_positive_months": pct_positive_months(p),
        "skewness": skewness(r), "excess_kurtosis": excess_kurtosis(r),
        "beta": bt, "alpha": jensen_alpha(r, rb, rf), "r_squared": r_squared(r, rb),
        "systematic_var": sys_v, "unsystematic_var": unsys_v,
        "systematic_share": sys_v / (sys_v + unsys_v) if (sys_v + unsys_v) > 0 else float("nan"),
        "upside_capture": upc, "downside_capture": dnc,
        "tracking_error": tracking_error(r, rb),
        "sharpe": sharpe_ratio(mr, vol, rf), "sortino": sortino_ratio(mr, dd_, rf),
        "treynor": treynor_ratio(mr, bt, rf), "calmar": calmar_ratio(cg, mdd),
        "information_ratio": information_ratio(r, rb), "omega": omega_ratio(r, rfd),
        "momentum_12_1": momentum_12_1(p),
        "years": len(r) / TRADING_DAYS,
    }
