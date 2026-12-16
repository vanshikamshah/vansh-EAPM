"""Portfolio strategy: the default the app applies for each risk profile, and the investor's own tweaks.

A "strategy" is every choice that turns a shortlist into a portfolio and keeps it on track:
  1. Construction method        — which point on the efficient frontier (config/portfolio.yaml → recommended_method)
  2. Holding limits             — number of stocks, max/min per stock, max per sector, max in small caps
  3. Return & risk assumptions  — look-back, shrinkage to the market, CAPM blend, equity risk premium, volatility cap
  4. Rebalancing rules          — drift bands that trigger a trade, and the turnover cap

Defaults come from config/portfolio.yaml (and the investor's onboarding answers for limits). Tweaks are kept
in session state under "strategy_overrides" and merged on top — they never edit the YAML. Every page that
optimises (Build, Customise, Backtest, Monitoring) reads the merged values through this module.
"""
from __future__ import annotations

import copy

from core import state
from core.config import load_yaml

KEY = "strategy_overrides"
LIMIT_KEYS = ("min_stocks", "max_stocks", "max_weight", "min_weight", "max_sector_weight", "max_smallcap")
ASSUMPTION_KEYS = ("lookback_years", "shrink_to_market", "capm_weight", "equity_risk_premium")
REBAL_KEYS = ("band_rel", "band_abs", "max_turnover")

# Ready-made styles an investor can start from (applied on top of their profile's limits).
PRESETS = {
    "Profile default": {},
    "Defensive": {"method": "min_variance", "max_weight": 0.08, "max_sector_weight": 0.25, "max_smallcap": 0.10,
                  "min_stocks": 15, "max_stocks": 30, "vol_cap": 0.16},
    "Balanced": {"method": "max_sharpe", "max_weight": 0.10, "max_sector_weight": 0.30, "max_smallcap": 0.25},
    "Growth": {"method": "max_return_vol_cap", "max_weight": 0.12, "max_sector_weight": 0.35, "max_smallcap": 0.40,
               "min_stocks": 10, "max_stocks": 20, "vol_cap": 0.26},
    "Diversifier": {"method": "hrp", "max_weight": 0.07, "max_sector_weight": 0.25, "min_stocks": 18, "max_stocks": 30},
    "Simple & robust": {"method": "equal_weight", "min_stocks": 15, "max_stocks": 20},
}
PRESET_BLURB = {
    "Profile default": "Exactly what the app recommends for your risk profile.",
    "Defensive": "Calmest mix, more stocks, smaller positions, few small caps.",
    "Balanced": "Best return per unit of risk with standard limits.",
    "Growth": "Highest expected return under a wider volatility cap; more concentrated, more small caps allowed.",
    "Diversifier": "Hierarchical risk parity — spreads risk across clusters of stocks that move differently.",
    "Simple & robust": "Equal amounts in 15–20 stocks; no forecasts needed, hard to beat over time.",
}


def overrides() -> dict:
    return dict(state.get(KEY) or {})


def set_overrides(d: dict) -> None:
    state.set(KEY, {k: v for k, v in d.items() if v is not None})


def reset() -> None:
    state.set(KEY, {})


def portfolio_cfg(profile: str | None = None) -> dict:
    """config/portfolio.yaml with the investor's tweaks merged in (used by core.optimise.cfg)."""
    c = copy.deepcopy(load_yaml("portfolio"))
    ov = overrides()
    for k in ASSUMPTION_KEYS:
        if k in ov:
            c["expected_returns"][k] = ov[k]
    if "vol_cap" in ov:
        c["vol_cap"] = {p: ov["vol_cap"] for p in c["vol_cap"]}
    if "method" in ov:
        c["recommended_method"] = {p: ov["method"] for p in c["recommended_method"]}
    for k in REBAL_KEYS:
        if k in ov:
            c["monitoring"][k] = ov[k]
    return c


def default_method(profile: str) -> str:
    return load_yaml("portfolio")["recommended_method"][profile]


def constraints(profile: str, base: dict | None = None) -> dict:
    """Holding limits: onboarding answers (or profile defaults) with the investor's tweaks on top."""
    from core.profile import default_constraints

    c = dict(base or default_constraints(profile))
    ov = overrides()
    c.update({k: ov[k] for k in LIMIT_KEYS if k in ov})
    c["min_stocks"] = min(c["min_stocks"], c["max_stocks"])
    return c


def is_tweaked() -> bool:
    return bool(overrides())


def cache_key() -> tuple:
    return tuple(sorted(overrides().items()))


def summary(profile: str, base_limits: dict | None = None) -> list[dict]:
    """Rows describing the strategy in force: element, default, current value, where it is applied."""
    from core import optimise as O
    from core.profile import default_constraints

    y = load_yaml("portfolio")
    eff = portfolio_cfg()
    d_lim = dict(base_limits or default_constraints(profile))
    lim = constraints(profile, base_limits)
    er0, er = y["expected_returns"], eff["expected_returns"]
    mo0, mo = y["monitoring"], eff["monitoring"]
    pct = lambda v: f"{v:.0%}"  # noqa: E731
    pct1 = lambda v: f"{v:.1%}"  # noqa: E731
    rows = [
        ("Construction method", O.METHODS[y["recommended_method"][profile]], O.METHODS[eff["recommended_method"][profile]],
         "Build → picks the weights; Backtest re-runs it at every rebalance"),
        ("Volatility cap (max-return method)", pct(y["vol_cap"][profile]), pct(eff["vol_cap"][profile]),
         "Build, Backtest"),
        ("Number of stocks", f"{d_lim['min_stocks']}–{d_lim['max_stocks']}", f"{lim['min_stocks']}–{lim['max_stocks']}",
         "Build, Customise, Backtest"),
        ("Max in one stock", pct(d_lim["max_weight"]), pct(lim["max_weight"]), "Build, Customise, Backtest"),
        ("Min in one stock", pct(d_lim["min_weight"]), pct(lim["min_weight"]), "Build, Customise"),
        ("Max in one sector", pct(d_lim["max_sector_weight"]), pct(lim["max_sector_weight"]), "Build, Customise, Backtest"),
        ("Max in small caps", pct(d_lim["max_smallcap"]), pct(lim["max_smallcap"]), "Build, Customise, Backtest"),
        ("Price history used", f"{er0['lookback_years']} years", f"{er['lookback_years']} years", "Build (risk & return estimates)"),
        ("Shrink past returns to the market", pct(er0["shrink_to_market"]), pct(er["shrink_to_market"]), "Build"),
        ("Weight on CAPM in expected return", pct(er0["capm_weight"]), pct(er["capm_weight"]), "Build"),
        ("Equity risk premium (India)", pct1(er0["equity_risk_premium"]), pct1(er["equity_risk_premium"]), "Build"),
        ("Rebalance when a weight drifts by", f"±{mo0['band_rel']:.0%} of target or ±{mo0['band_abs']:.0%} pts",
         f"±{mo['band_rel']:.0%} of target or ±{mo['band_abs']:.0%} pts", "My Portfolio → monitoring, Backtest"),
        ("Max turnover per check", pct(mo0["max_turnover"]), pct(mo["max_turnover"]), "My Portfolio → monitoring"),
    ]
    return [{"Element": a, "Default for you": b, "In force now": c, "Changed": "✎" if b != c else "",
             "Where it's applied": d} for a, b, c, d in rows]
