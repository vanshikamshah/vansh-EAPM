"""Portfolio-level validation (brief Phase H, Section 10) and cross-asset analysis (Phase E, Section 7).

All functions are pure. Conventions as in core/metrics.py (daily simple returns, ×252).

Key formulas
- Portfolio variance          σ²_p = wᵀ Σ w
- Marginal contribution       MCR_i = (Σ w)_i / σ_p
- Component contribution      CCR_i = w_i · MCR_i          (Σ CCR_i = σ_p)
- % risk contribution         PCR_i = CCR_i / σ_p           (Σ PCR_i = 1)
- Diversification ratio       DR = Σ w_i σ_i / σ_p          (1 = no diversification benefit)
- Concentration (HHI)         HHI = Σ w_i²;  effective number of investments = 1 / HHI
- Effective number of bets    ENB = exp(−Σ p_k ln p_k), p_k = (eₖᵀw)² λ_k / σ²_p  (Meucci, PCA factors)
- Parametric VaR (normal)     VaR_α = μ + z_(1−α) σ;  ES_α = μ − σ φ(z_(1−α)) / (1−α)
- AED return                  r_AED,t = (1 + r_INR,t) · FX_{t−1} / FX_t − 1,  FX = INR per AED
- Tail dependence (i, j)      P(j in its worst q days | i in its worst q days)
- Days to liquidate           shares / (participation × median daily volume)
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.stats import norm

from core import metrics as M

TD = M.TRADING_DAYS


# ── return series ────────────────────────────────────────────────────────────

def port_returns(weights: pd.Series, rets: pd.DataFrame) -> pd.Series:
    """Daily portfolio returns with constant weights (daily rebalanced), r_p = R · w."""
    w = weights[weights.abs() > 0]
    return (rets[w.index].fillna(0.0) @ w).rename("portfolio")


def to_aed_returns(r_inr: pd.Series, fx_inr_per_aed: pd.Series) -> pd.Series:
    """Convert INR returns to AED returns: (1 + r) · FX_{t−1}/FX_t − 1."""
    fx = fx_inr_per_aed.reindex(r_inr.index.union(fx_inr_per_aed.index)).ffill().reindex(r_inr.index)
    fx_prev = fx.shift(1)
    out = (1 + r_inr) * (fx_prev / fx) - 1
    return out.dropna()


# ── risk decomposition ───────────────────────────────────────────────────────

def risk_contributions(weights: pd.Series, cov: pd.DataFrame) -> pd.DataFrame:
    """Per holding: weight, marginal (MCR), component (CCR) and % contribution to portfolio volatility."""
    w = weights.astype(float)
    S = cov.loc[w.index, w.index].to_numpy()
    sw = S @ w.to_numpy()
    vol = math.sqrt(float(w.to_numpy() @ sw))
    mcr = sw / vol
    ccr = w.to_numpy() * mcr
    return pd.DataFrame({"weight": w.to_numpy(), "mcr": mcr, "ccr": ccr, "pct_risk": ccr / vol}, index=w.index)


def volatility(weights: pd.Series, cov: pd.DataFrame) -> float:
    w = weights.to_numpy(float)
    return float(math.sqrt(w @ cov.loc[weights.index, weights.index].to_numpy() @ w))


def diversification_ratio(weights: pd.Series, cov: pd.DataFrame) -> float:
    """Σ wᵢσᵢ / σ_p."""
    sd = np.sqrt(np.diag(cov.loc[weights.index, weights.index].to_numpy()))
    return float(weights.to_numpy(float) @ sd / volatility(weights, cov))


def hhi(weights: pd.Series) -> float:
    return float((weights.astype(float) ** 2).sum())


def effective_n(weights: pd.Series) -> float:
    """1 / HHI — the number of equal-weight holdings with the same concentration."""
    h = hhi(weights)
    return 1 / h if h > 0 else float("nan")


def effective_number_of_bets(weights: pd.Series, cov: pd.DataFrame) -> float:
    """Meucci's ENB using principal components of Σ: exp of the entropy of risk shares."""
    S = cov.loc[weights.index, weights.index].to_numpy()
    lam, E = np.linalg.eigh(S)
    lam = np.clip(lam, 0, None)
    f = E.T @ weights.to_numpy(float)
    contrib = f ** 2 * lam
    p = contrib / contrib.sum()
    p = p[p > 1e-12]
    return float(np.exp(-(p * np.log(p)).sum()))


# ── tail risk ────────────────────────────────────────────────────────────────

def var_es_parametric(r: pd.Series, level: float) -> tuple[float, float]:
    """Normal VaR and ES (daily, negative numbers = losses)."""
    mu, sd = float(r.mean()), float(r.std(ddof=1))
    z = norm.ppf(1 - level)
    return mu + z * sd, mu - sd * norm.pdf(z) / (1 - level)


def var_table(r_daily: pd.Series, value_aed: float) -> pd.DataFrame:
    """Historical and parametric VaR / ES at 95% and 99%, 1-day, in % and AED."""
    rows = []
    for level in (0.95, 0.99):
        hv, he = M.var_historical(r_daily, level), M.expected_shortfall(r_daily, level)
        pv, pe = var_es_parametric(r_daily, level)
        for method, v, e in (("Historical", hv, he), ("Parametric (normal)", pv, pe)):
            rows.append({"Method": method, "Confidence": f"{level:.0%}", "VaR %": v, "VaR AED": v * value_aed,
                         "ES %": e, "ES AED": e * value_aed})
    return pd.DataFrame(rows)


# ── correlation structure ────────────────────────────────────────────────────

def corr_from_cov(cov: pd.DataFrame) -> pd.DataFrame:
    sd = np.sqrt(np.diag(cov.to_numpy()))
    c = cov.to_numpy() / np.outer(sd, sd)
    return pd.DataFrame(np.clip(c, -1, 1), index=cov.index, columns=cov.columns)


def downside_correlation(rets: pd.DataFrame, bench: pd.Series) -> pd.DataFrame:
    """Correlations computed only on days the benchmark fell."""
    down = bench[bench < 0].index
    return rets.loc[rets.index.intersection(down)].corr()


def avg_pairwise(c: pd.DataFrame) -> float:
    a = c.to_numpy()
    n = a.shape[0]
    return float((a.sum() - np.trace(a)) / (n * (n - 1))) if n > 1 else float("nan")


def rolling_avg_correlation(rets: pd.DataFrame, window: int = 126, step: int = 5) -> pd.Series:
    """Average pairwise correlation over a rolling window (every `step` days, for speed)."""
    out = {}
    idx = rets.index
    for end in range(window, len(idx) + 1, step):
        out[idx[end - 1]] = avg_pairwise(rets.iloc[end - window:end].corr())
    return pd.Series(out, name="avg_corr")


def tail_dependence(rets: pd.DataFrame, q: float = 0.05) -> pd.DataFrame:
    """Matrix of P(j in its worst-q days | i in its worst-q days). Symmetric-ish; diagonal = 1."""
    worst = rets.apply(lambda s: s <= s.quantile(q)).astype(float)
    co = worst.T @ worst
    n_i = worst.sum()
    return co.div(n_i, axis=0)


def correlated_groups(c: pd.DataFrame, threshold: float = 0.75) -> list[list[str]]:
    """Clusters of holdings linked by correlation ≥ threshold (connected components)."""
    names = list(c.index)
    seen, groups = set(), []
    for n in names:
        if n in seen:
            continue
        stack, comp = [n], []
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            comp.append(x)
            stack += [y for y in names if y not in seen and c.at[x, y] >= threshold]
        if len(comp) > 1:
            groups.append(sorted(comp))
    return groups


# ── liquidity ────────────────────────────────────────────────────────────────

def days_to_liquidate(shares: pd.Series, median_volume: pd.Series, participation: float = 0.2) -> pd.Series:
    """Trading days needed to sell each position trading at most `participation` of daily volume."""
    v = median_volume.reindex(shares.index)
    return (shares / (participation * v)).where(v > 0)


# ── one-stop summary ─────────────────────────────────────────────────────────

def summary(weights: pd.Series, mu: pd.Series, cov: pd.DataFrame, rets: pd.DataFrame, betas: pd.Series,
            bench_rets: pd.Series, rf: float, fx: pd.Series | None = None) -> dict:
    """Everything the validation page and the impact panel need, for one set of weights."""
    w = weights[weights > 1e-9]
    w = w / w.sum()
    rp = port_returns(w, rets)
    r_aed = to_aed_returns(rp, fx) if fx is not None and len(fx) else rp
    prices_aed = (1 + r_aed).cumprod()
    vol = volatility(w, cov)
    er = float(w @ mu[w.index])
    dd = M.downside_deviation(r_aed, M.rf_daily(rf))
    rc = risk_contributions(w, cov)
    return {
        "exp_return": er, "volatility": vol, "variance": vol ** 2,
        "sharpe": (er - rf) / vol if vol else float("nan"),
        "sortino": (M.mean_return(r_aed) - rf) / dd if dd else float("nan"),
        "beta_weighted": float(w @ betas[w.index]), "beta_regression": M.beta(rp, bench_rets),
        "alpha": M.jensen_alpha(rp, bench_rets, rf),
        "skewness": M.skewness(r_aed), "excess_kurtosis": M.excess_kurtosis(r_aed),
        "max_drawdown": M.max_drawdown(prices_aed), "hist_cagr_aed": M.cagr(prices_aed),
        "hist_vol_aed": M.volatility(r_aed),
        "var95": M.var_historical(r_aed, 0.95), "es95": M.expected_shortfall(r_aed, 0.95),
        "var99": M.var_historical(r_aed, 0.99), "es99": M.expected_shortfall(r_aed, 0.99),
        "diversification_ratio": diversification_ratio(w, cov), "hhi": hhi(w), "effective_n": effective_n(w),
        "enb": effective_number_of_bets(w, cov), "n": len(w), "risk_contrib": rc,
        "returns_aed": r_aed, "returns_inr": rp,
    }


def insights(s: dict, corr: pd.DataFrame, sectors: pd.Series, max_sector: float,
             flag_ratio: float = 1.5) -> list[tuple[str, str]]:
    """Plain-English findings as (decision, sentence) pairs."""
    out = []
    rc = s["risk_contrib"]
    big = rc[(rc["pct_risk"] > flag_ratio * rc["weight"]) & (rc["pct_risk"] > 0.05)]
    for sym, r in big.sort_values("pct_risk", ascending=False).iterrows():
        out.append(("investigate", f"This {r['weight']:.0%} position in {sym} drives {r['pct_risk']:.0%} of portfolio risk."))
    for g in correlated_groups(corr.loc[rc.index, rc.index], 0.75):
        out.append(("investigate", f"{', '.join(g)} behave almost like one investment (correlation ≥ 0.75)."))
    sec = rc["weight"].groupby(sectors.reindex(rc.index)).sum().sort_values(ascending=False)
    if len(sec) and sec.iloc[0] > max_sector + 1e-3:
        out.append(("reduce", f"{sec.index[0]} is {sec.iloc[0]:.0%} of the portfolio — above your {max_sector:.0%} sector limit."))
    if s["diversification_ratio"] >= 1.4:
        out.append(("proceed", f"Diversification ratio {s['diversification_ratio']:.2f}: holding these together cuts risk "
                               f"by about {1 - 1 / s['diversification_ratio']:.0%} versus owning them separately."))
    elif s["diversification_ratio"] < 1.2:
        out.append(("investigate", f"Diversification ratio only {s['diversification_ratio']:.2f} — the holdings move together."))
    # In equity portfolios the market factor dominates, so an ENB of ~2 is typical; below ~1.3 means
    # almost all risk is one bet.
    out.append(("proceed" if s["enb"] >= 1.6 else "investigate",
                f"{s['n']} holdings behave like about {s['enb']:.1f} independent bets — normal for shares, where "
                f"the overall market drives most of the risk." if s["enb"] >= 1.6 else
                f"{s['n']} holdings behave like only {s['enb']:.1f} independent bets — almost all risk comes from one "
                f"common driver."))
    return out
