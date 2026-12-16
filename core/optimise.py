"""Portfolio construction (brief Phase G) — nine methods on the shortlist, all with constraints.

Inputs
- Covariance Σ: Ledoit–Wolf shrunk covariance of daily returns, annualised (×252).
- Expected returns μ: a blend, never raw historical means alone:
      μ_shrunk = (1−δ)·μ_hist + δ·μ_market                      (James–Stein-style shrink toward the
                                                                 benchmark's historical mean; the shortlist
                                                                 was selected on past returns, so its raw
                                                                 means are biased upward)
      μ_CAPM   = r_f + β_i·ERP                                  (ERP = equity risk premium)
      μ        = (1−w)·μ_shrunk + w·μ_CAPM                      (δ, w, ERP in config/portfolio.yaml)

Constraints (every method): long-only, sum(w)=1, min/max weight per stock, sector caps,
small-cap cap, holdings between min_stocks and max_stocks, locked stocks at fixed weights.

Holdings count (cardinality) is a mixed-integer problem; we use the standard two-step heuristic:
solve without a minimum weight → keep the largest positions (topped up by composite score if too
few) → re-solve on that subset with w_i ≥ min weight. Methods without a native constrained form
(HRP, equal weight, market-cap weight) are projected onto the constraint set: the closest feasible
weights in the least-squares sense.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from core import metrics as M
from core.config import load_yaml

warnings.filterwarnings("ignore", module="pypfopt")
warnings.filterwarnings("ignore", module="cvxpy")

METHODS = {
    "equal_weight": "Equal weight",
    "market_cap": "Market-cap weight",
    "min_variance": "Minimum variance",
    "max_sharpe": "Maximum Sharpe",
    "max_return_vol_cap": "Max return at a volatility cap",
    "risk_parity": "Risk parity",
    "hrp": "Hierarchical risk parity",
    "max_diversification": "Maximum diversification",
    "min_cvar": "CVaR minimisation",
    "black_litterman": "Black-Litterman",
}
METHOD_BLURB = {
    "equal_weight": "Same amount in every stock — simple and robust.",
    "market_cap": "Bigger companies get more, like an index.",
    "min_variance": "The calmest mix: lowest expected volatility.",
    "max_sharpe": "The best return per unit of risk (tangency portfolio).",
    "max_return_vol_cap": "The highest expected return without exceeding your volatility cap.",
    "risk_parity": "Each stock contributes the same amount of risk.",
    "hrp": "Clusters similar stocks and splits risk between clusters.",
    "max_diversification": "Maximises the diversification ratio — owning stocks that don't move together.",
    "min_cvar": "Minimises the average loss on the worst 5% of days.",
    "black_litterman": "Starts from market-implied returns, blends in our views on the top-ranked stocks, then maximises Sharpe.",
}

BL_DELTA = 2.5            # market risk aversion (standard He–Litterman value)
BL_VIEW_CONFIDENCE = 0.5  # Idzorek confidence in each view (0–1)
BL_N_VIEWS = 10           # views on the top-N stocks by composite score


def black_litterman_returns(inp: "Inputs", subset: list[str]) -> pd.Series:
    """Posterior expected returns: prior = market-implied (π = δ Σ w_mkt, cap weights);
    views = our blended μ for the top-ranked stocks, Idzorek confidence 50%."""
    from pypfopt import BlackLittermanModel, black_litterman

    S = inp.cov.loc[subset, subset]
    mc = inp.mcap.reindex(subset)
    mc = mc.fillna(mc.median() if mc.notna().any() else 1.0).clip(lower=1.0)
    prior = black_litterman.market_implied_prior_returns(mc, BL_DELTA, S, risk_free_rate=inp.rf)
    top = inp.score.reindex(subset).sort_values(ascending=False).head(BL_N_VIEWS).index
    views = {s: float(inp.mu[s]) for s in top}
    bl = BlackLittermanModel(S, pi=prior, absolute_views=views, omega="idzorek",
                             view_confidences=[BL_VIEW_CONFIDENCE] * len(views))
    return bl.bl_returns()


def cfg() -> dict:
    """config/portfolio.yaml with the investor's strategy tweaks (core.strategy) merged in."""
    from core.strategy import portfolio_cfg

    return portfolio_cfg()


@dataclass
class Constraints:
    min_stocks: int = 10
    max_stocks: int = 25
    max_weight: float = 0.10
    min_weight: float = 0.02
    max_sector_weight: float = 0.30
    max_smallcap: float = 0.25
    locked: dict = field(default_factory=dict)        # {symbol: weight}

    @classmethod
    def from_dict(cls, d: dict, locked: dict | None = None) -> "Constraints":
        keys = cls.__dataclass_fields__
        return cls(**{k: v for k, v in d.items() if k in keys and k != "locked"}, locked=locked or {})


@dataclass
class Inputs:
    prices: pd.DataFrame          # daily adjusted closes of candidates
    returns: pd.DataFrame         # daily simple returns
    mu: pd.Series                 # expected annual returns (blend)
    mu_hist: pd.Series
    mu_capm: pd.Series
    cov: pd.DataFrame             # annualised Ledoit–Wolf covariance
    beta: pd.Series
    sectors: pd.Series
    caps: pd.Series               # Large / Mid / Small
    mcap: pd.Series
    score: pd.Series              # composite score (ranking for top-ups)
    bench_returns: pd.Series
    rf: float

    @property
    def symbols(self) -> list[str]:
        return list(self.mu.index)

    def subset(self, symbols: list[str]) -> "Inputs":
        s = [x for x in symbols if x in self.mu.index]
        return Inputs(self.prices[s], self.returns[s], self.mu[s], self.mu_hist[s], self.mu_capm[s],
                      self.cov.loc[s, s], self.beta[s], self.sectors[s], self.caps[s], self.mcap.reindex(s),
                      self.score.reindex(s).fillna(0), self.bench_returns, self.rf)


def build_inputs(prices: pd.DataFrame, bench_prices: pd.Series, sectors: pd.Series, caps: pd.Series,
                 mcap: pd.Series, score: pd.Series, rf: float) -> Inputs:
    from pypfopt import risk_models

    c = cfg()["expected_returns"]
    lb = prices.index.max() - pd.DateOffset(years=c["lookback_years"])
    px = prices.loc[prices.index >= lb].dropna(axis=1, thresh=int(0.9 * (prices.index >= lb).sum())).ffill()
    px = px.dropna(axis=1)
    rets = px.pct_change(fill_method=None).dropna(how="all").fillna(0.0)
    cov = risk_models.CovarianceShrinkage(px, frequency=M.TRADING_DAYS).ledoit_wolf()
    rb = bench_prices.dropna().pct_change(fill_method=None).dropna()
    mu_hist = rets.mean() * M.TRADING_DAYS
    d = c["shrink_to_market"]
    market_mean = float(rb.loc[rb.index >= lb].mean() * M.TRADING_DAYS)
    mu_shrunk = (1 - d) * mu_hist + d * market_mean     # shortlist is selected on past returns → shrink hard
    beta = pd.Series({s: M.beta(rets[s], rb) for s in rets.columns})
    mu_capm = rf + beta * c["equity_risk_premium"]
    mu = ((1 - c["capm_weight"]) * mu_shrunk + c["capm_weight"] * mu_capm)
    mu = mu.clip(-c["max_abs_expected_return"], c["max_abs_expected_return"])
    syms = list(rets.columns)
    return Inputs(px, rets, mu, mu_hist, mu_capm, cov.loc[syms, syms], beta,
                  sectors.reindex(syms).fillna("Unclassified"), caps.reindex(syms).fillna("Small"),
                  mcap.reindex(syms), score.reindex(syms).fillna(0), rb, rf)


@dataclass
class PortfolioResult:
    method: str
    weights: pd.Series
    exp_return: float
    volatility: float
    sharpe: float
    beta: float
    max_drawdown: float
    hist_return: float
    n: int
    note: str = ""

    @property
    def label(self) -> str:
        return METHODS[self.method]


# ── helpers ──────────────────────────────────────────────────────────────────

def _bounds(subset: list[str], cons: Constraints, lower: float) -> list[tuple[float, float]]:
    out = []
    for s in subset:
        if s in cons.locked:
            w = float(cons.locked[s])
            out.append((w, w))
        else:
            out.append((lower, cons.max_weight))
    return out


def _linear_caps(subset: list[str], inp: Inputs, cons: Constraints) -> list[tuple[np.ndarray, float]]:
    """(mask, cap) pairs meaning mask·w ≤ cap: one per sector, plus small caps."""
    out = []
    sec = inp.sectors.reindex(subset)
    for name in sec.unique():
        out.append(((sec == name).to_numpy(float), cons.max_sector_weight))
    small = (inp.caps.reindex(subset) == "Small").to_numpy(float)
    if small.any():
        out.append((small, cons.max_smallcap))
    return out


def _feasible(w: pd.Series, inp: Inputs, cons: Constraints, lower: float, tol: float = 1e-4) -> bool:
    subset = list(w.index)
    if abs(w.sum() - 1) > tol:
        return False
    for (lo, hi), x in zip(_bounds(subset, cons, lower), w.to_numpy()):
        if x < lo - tol or x > hi + tol:
            return False
    return all(mask @ w.to_numpy() <= cap + tol for mask, cap in _linear_caps(subset, inp, cons))


def _qp_project(target: np.ndarray, subset: list[str], inp: Inputs, cons: Constraints,
                lower: float) -> pd.Series | None:
    """Closest weights to `target` (least squares) that satisfy every constraint — an exact QP."""
    import cvxpy as cp

    n = len(subset)
    b = np.array(_bounds(subset, cons, lower))
    w = cp.Variable(n)
    cs = [cp.sum(w) == 1, w >= b[:, 0], w <= b[:, 1]]
    cs += [mask @ w <= cap for mask, cap in _linear_caps(subset, inp, cons)]
    prob = cp.Problem(cp.Minimize(cp.sum_squares(w - target)), cs)
    try:
        prob.solve()
    except Exception:
        return None
    if w.value is None or prob.status not in ("optimal", "optimal_inaccurate"):
        return None
    out = pd.Series(np.clip(w.value, 0, None), index=subset)
    return out / out.sum()


def _slsqp(objective, subset: list[str], inp: Inputs, cons: Constraints, lower: float,
           x0: np.ndarray | None = None) -> pd.Series | None:
    w = _slsqp_raw(objective, subset, inp, cons, lower, x0)
    if w is None:
        return None
    if not _feasible(w, inp, cons, lower):            # polish onto the constraint set
        w = _qp_project(w.to_numpy(), subset, inp, cons, lower)
    return w


def _slsqp_raw(objective, subset: list[str], inp: Inputs, cons: Constraints, lower: float,
               x0: np.ndarray | None = None) -> pd.Series | None:
    n = len(subset)
    x0 = np.full(n, 1 / n) if x0 is None else x0
    lin = [{"type": "eq", "fun": lambda w: w.sum() - 1}]
    for mask, cap in _linear_caps(subset, inp, cons):
        lin.append({"type": "ineq", "fun": lambda w, m=mask, c=cap: c - m @ w})
    r = minimize(objective, x0, method="SLSQP", bounds=_bounds(subset, cons, lower), constraints=lin,
                 options={"maxiter": 500, "ftol": 1e-10})
    if not r.success and r.status not in (8, 9):  # accept 'iteration limit' results if feasible
        return None
    w = pd.Series(np.clip(r.x, 0, None), index=subset)
    return w / w.sum()


def _pypfopt(method: str, subset: list[str], inp: Inputs, cons: Constraints, lower: float,
             profile: str) -> tuple[pd.Series | None, str]:
    from pypfopt import EfficientCVaR, EfficientFrontier

    mu, S = inp.mu[subset], inp.cov.loc[subset, subset]
    if method == "black_litterman":
        mu = black_litterman_returns(inp, subset)
    wb = _bounds(subset, cons, lower)
    note = ""
    try:
        if method == "min_cvar":
            opt = EfficientCVaR(mu, inp.returns[subset], beta=cfg()["cvar_beta"], weight_bounds=wb)
        else:
            opt = EfficientFrontier(mu, S, weight_bounds=wb)
        sec = inp.sectors[subset].to_dict()
        opt.add_sector_constraints(sec, {}, {k: cons.max_sector_weight for k in set(sec.values())})
        small = (inp.caps[subset] == "Small").to_numpy(float)
        if small.any():
            opt.add_constraint(lambda w, m=small: m @ w <= cons.max_smallcap)
        if method == "min_variance":
            opt.min_volatility()
        elif method == "black_litterman":
            if (mu <= inp.rf).all():
                opt.min_volatility()
                note = "Posterior returns don't beat the risk-free rate, so minimum variance was used."
            else:
                opt.max_sharpe(risk_free_rate=inp.rf)
        elif method == "max_sharpe":
            if (mu <= inp.rf).all():
                opt.min_volatility()
                note = "No stock is expected to beat the risk-free rate, so minimum variance was used."
            else:
                opt.max_sharpe(risk_free_rate=inp.rf)
        elif method == "max_return_vol_cap":
            cap = cfg()["vol_cap"][profile]
            try:
                opt.efficient_risk(cap)
            except Exception:
                opt = EfficientFrontier(mu, S, weight_bounds=wb)
                opt.add_sector_constraints(sec, {}, {k: cons.max_sector_weight for k in set(sec.values())})
                if small.any():
                    opt.add_constraint(lambda w, m=small: m @ w <= cons.max_smallcap)
                opt.min_volatility()
                note = (f"Your {cap:.0%} volatility cap is below the calmest feasible mix, so the "
                        f"minimum-variance portfolio was used.")
        elif method == "min_cvar":
            opt.min_cvar()
        w = pd.Series(opt.clean_weights(cutoff=1e-5), dtype=float).reindex(subset).fillna(0)
        return (w / w.sum() if w.sum() > 0 else None), note
    except Exception as e:
        return None, f"Solver could not satisfy all constraints ({type(e).__name__})."


def _solve(method: str, subset: list[str], inp: Inputs, cons: Constraints, lower: float,
           profile: str) -> tuple[pd.Series | None, str]:
    if method in ("min_variance", "max_sharpe", "max_return_vol_cap", "min_cvar", "black_litterman"):
        return _pypfopt(method, subset, inp, cons, lower, profile)
    S = inp.cov.loc[subset, subset].to_numpy()
    if method == "risk_parity":
        n = len(subset)

        def obj(w):
            pv = w @ S @ w
            rc = w * (S @ w) / pv
            return float(((rc - 1 / n) ** 2).sum()) * 1e3
        return _slsqp(obj, subset, inp, cons, lower), ""
    if method == "max_diversification":
        sd = np.sqrt(np.diag(S))
        return _slsqp(lambda w: -(w @ sd) / np.sqrt(w @ S @ w), subset, inp, cons, lower), ""
    target = _target_weights(method, subset, inp)
    w = _qp_project(target, subset, inp, cons, lower)
    moved = w is not None and float(np.abs(w.to_numpy() - target).sum()) > 1e-3
    return w, ("Raw weights adjusted to fit your weight, sector and small-cap limits." if moved else "")


def _target_weights(method: str, subset: list[str], inp: Inputs) -> np.ndarray:
    if method == "equal_weight":
        return np.full(len(subset), 1 / len(subset))
    if method == "market_cap":
        m = inp.mcap.reindex(subset)
        m = m.fillna(m.median() if m.notna().any() else 1.0)
        return (m / m.sum()).to_numpy()
    if method == "hrp":
        from pypfopt import HRPOpt

        w = pd.Series(HRPOpt(inp.returns[subset], inp.cov.loc[subset, subset]).optimize())
        return w.reindex(subset).fillna(0).to_numpy()
    raise ValueError(method)


def _pick_subset(w: pd.Series | None, inp: Inputs, cons: Constraints, k_target: int | None = None) -> list[str]:
    """Largest positions (≤ max_stocks), topped up by composite score to ≥ min_stocks and
    to enough names that the max weight can add up to 100%."""
    n_all = len(inp.symbols)
    need = min(n_all, max(cons.min_stocks, int(np.ceil(1 / cons.max_weight - 1e-9)), len(cons.locked)))
    k = max(min(k_target or cons.max_stocks, cons.max_stocks, n_all), need)
    chosen = [s for s in cons.locked if s in inp.symbols]

    def fits(s: str) -> bool:
        """Adding s must keep 'count × min weight' within the sector and small-cap caps."""
        mw = cons.min_weight
        sec = inp.sectors[s]
        if (sum(inp.sectors[c] == sec for c in chosen) + 1) * mw > cons.max_sector_weight + 1e-9:
            return False
        if inp.caps[s] == "Small" and \
                (sum(inp.caps[c] == "Small" for c in chosen) + 1) * mw > cons.max_smallcap + 1e-9:
            return False
        return True

    def capacity_ok() -> bool:
        """Can the chosen names reach 100% without breaking max weight, sector or small-cap caps?"""
        if not chosen:
            return False
        cap_by_sector = {}
        small_room = cons.max_smallcap
        total = 0.0
        for c in chosen:
            room = cons.max_weight
            if inp.caps[c] == "Small":
                room = min(room, max(small_room, 0))
                small_room -= room
            sec = inp.sectors[c]
            used = cap_by_sector.get(sec, 0.0)
            room = min(room, max(cons.max_sector_weight - used, 0))
            cap_by_sector[sec] = used + room
            total += room
        return total >= 1 - 1e-9

    if w is not None:                       # keep the optimiser's largest positions
        for s in w[w > 1e-4].sort_values(ascending=False).index:
            if len(chosen) >= k:
                break
            if s not in chosen and fits(s):
                chosen.append(s)
        target = max(need, len(chosen))
    else:
        target = k
    for s in inp.score.sort_values(ascending=False).index:   # top up by composite score
        if len(chosen) >= target and capacity_ok():
            break
        if len(chosen) >= cons.max_stocks:
            break
        if s not in chosen and fits(s):
            chosen.append(s)
    return chosen


def evaluate(method: str, w: pd.Series, inp: Inputs, note: str = "") -> PortfolioResult:
    w = w[w > 1e-6]
    w = w / w.sum()
    S = inp.cov.loc[w.index, w.index]
    vol = float(np.sqrt(w @ S @ w))
    er = float(w @ inp.mu[w.index])
    port = (inp.returns[w.index] @ w)
    prices = (1 + port).cumprod()
    return PortfolioResult(method, w.sort_values(ascending=False), er, vol, (er - inp.rf) / vol if vol else np.nan,
                           float(w @ inp.beta[w.index]), M.max_drawdown(prices), M.cagr(prices),
                           len(w), note)


def optimise(method: str, inp: Inputs, cons: Constraints, profile: str = "Moderate") -> PortfolioResult:
    """Run one construction method with every constraint applied."""
    lower = cons.min_weight
    if method in ("equal_weight", "market_cap", "hrp"):
        subset = _pick_subset(None, inp, cons)
        w, note = _solve(method, subset, inp, cons, lower, profile)
    else:
        w0, note = _solve(method, inp.symbols, inp, cons, 0.0, profile)      # step 1: free solve
        subset = _pick_subset(w0, inp, cons)
        w, note2 = _solve(method, subset, inp, cons, lower, profile)          # step 2: with min weight
        note = note2 or note
        for _ in range(3):                                                    # relax if infeasible
            if w is not None:
                break
            subset = _pick_subset(None, inp, cons, k_target=len(subset) + 3)
            w, note = _solve(method, subset, inp, cons, lower, profile)
    if w is not None and not _feasible(w, inp, cons, lower):     # guarantee: never breach a limit
        w = _qp_project(w.to_numpy(), list(w.index), inp, cons, lower)
    if w is None:   # last resort: equal weight projected
        subset = _pick_subset(None, inp, cons)
        w, _ = _solve("equal_weight", subset, inp, cons, 0.0, profile)
        note = "Constraints were too tight for this method; showing a feasible equal-weight mix."
    if w is None:
        raise ValueError("No portfolio satisfies these constraints — loosen the sector, small-cap "
                         "or weight limits.")
    return evaluate(method, w, inp, note)


def all_methods(inp: Inputs, cons: Constraints, profile: str) -> dict[str, PortfolioResult]:
    out = {}
    for m in METHODS:
        try:
            out[m] = optimise(m, inp, cons, profile)
        except Exception as e:  # one failing method never breaks the page
            out[m] = None
            out[f"{m}__error"] = str(e)
    return out


def reoptimise(method: str, inp: Inputs, holdings: list[str], cons: Constraints, profile: str,
               fixed: dict[str, float]) -> pd.Series:
    """Re-optimise the weights of a FIXED set of holdings around pinned weights (`fixed`).

    Keeps every holding (no stocks dropped or added); pinned stocks stay at their weights.
    Raises ValueError if the limits can't be met (e.g. too few holdings for the max weight)."""
    from dataclasses import replace

    sub = inp.subset(holdings)
    n = len(sub.symbols)
    lo = min(cons.min_weight, max(0.0, (1 - sum(fixed.values())) / max(n - len(fixed), 1)))
    c2 = replace(cons, locked={k: v for k, v in fixed.items() if k in sub.symbols}, min_stocks=n,
                 max_stocks=n, min_weight=lo,
                 max_weight=max(cons.max_weight, max(fixed.values(), default=0)))
    if n * c2.max_weight < 1 - 1e-9:
        raise ValueError(f"{n} holdings × {c2.max_weight:.0%} max weight can't reach 100% — add a stock or "
                         f"raise the max weight.")
    return optimise(method, sub, c2, profile).weights


def recommended(profile: str) -> str:
    return cfg()["recommended_method"][profile]


def frontier(inp: Inputs, cons: Constraints, n: int | None = None) -> pd.DataFrame:
    """Constrained efficient frontier on the whole shortlist (no holdings-count limit)."""
    from pypfopt import EfficientFrontier

    n = n or cfg()["frontier_points"]
    syms = inp.symbols
    sec = inp.sectors.to_dict()
    small = (inp.caps == "Small").to_numpy(float)

    def make():
        ef = EfficientFrontier(inp.mu, inp.cov, weight_bounds=_bounds(syms, cons, 0.0))
        ef.add_sector_constraints(sec, {}, {k: cons.max_sector_weight for k in set(sec.values())})
        if small.any():
            ef.add_constraint(lambda w: small @ w <= cons.max_smallcap)
        return ef

    try:
        ef = make()
        ef.min_volatility()
        r0, v0, _ = ef.portfolio_performance(risk_free_rate=inp.rf)
    except Exception:
        return pd.DataFrame(columns=["volatility", "return"])
    # highest return reachable under the caps: greedy fill by μ
    hi = inp.mu.sort_values(ascending=False)
    r1 = float((hi.head(int(1 / cons.max_weight)) * cons.max_weight).sum()) if cons.max_weight > 0 else r0
    pts = []
    for tr in np.linspace(r0, max(r0, r1) * 0.999, n):
        try:
            ef = make()
            ef.efficient_return(tr)
            r, v, _ = ef.portfolio_performance(risk_free_rate=inp.rf)
            pts.append((v, r))
        except Exception:
            continue
    return pd.DataFrame(pts, columns=["volatility", "return"]).drop_duplicates().sort_values("volatility")
