"""'Simulate the last N weeks' — replay the monitoring engine week by week for the class demo.

Funds a separate simulation portfolio (data/sim_portfolio.sqlite) N weeks ago at that day's prices
and AED/INR rate, then at each week's last trading day runs the same check the live app runs, using
only data available up to that day, and (optionally) auto-approves proposals. Also tracks a
buy-and-hold copy of the starting portfolio and the benchmark, all in AED.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np
import pandas as pd

from core import backtest as B
from core import optimise as O
from core import paper
from core import rebalance as RB
from core import risk as R
from core.portfolio_store import SIM_DB, Store


def baseline(close_window: pd.DataFrame, weights: pd.Series, bench: pd.Series | None = None) -> dict:
    """Portfolio risk profile at purchase — the reference for drift alerts (volatility, correlation,
    beta, skewness, kurtosis, market regime)."""
    from core import metrics as M

    cols = [c for c in weights.index if c in close_window]
    r = close_window[cols].pct_change(fill_method=None).dropna(how="all").fillna(0)
    if r.shape[1] < 2:
        return {}
    w = weights.reindex(cols).fillna(0)
    w = w / w.sum()
    cov = r.cov() * 252
    rp = (r @ w).tail(252)
    out = {"target_vol": math.sqrt(float(w @ cov @ w)), "avg_corr": R.avg_pairwise(r.corr()),
           "base_skew": float(rp.skew()), "base_kurt": float(rp.kurt())}
    if bench is not None and bench.dropna().shape[0] > 200:
        b = bench.dropna()
        out["base_beta"] = float(M.beta(rp, b.pct_change().dropna()))
        out["last_regime"] = "bull" if b.iloc[-1] >= b.rolling(200).mean().iloc[-1] else "bear"
    return out


def weekly_dates(index: pd.DatetimeIndex, n_weeks: int) -> list[pd.Timestamp]:
    """Last trading day of each of the last n_weeks weeks, plus the starting day before them."""
    s = pd.Series(index, index=index)
    wk = s.groupby(index.to_period("W-FRI")).last()
    return list(wk.iloc[-(n_weeks + 1):])


def simulate(n_weeks: int, weights: pd.Series, amount_aed: float, close: pd.DataFrame, volume: pd.DataFrame,
             bench: str, fx: pd.Series, meta: pd.DataFrame, profile: str, theme: str, horizon: str,
             cons: O.Constraints, method: str, locked: list, excluded: list, rf: float, horizon_years: float,
             auto_approve: bool = True, progress: Callable[[float, str], None] | None = None) -> dict:
    store = Store(SIM_DB)
    store.reset()
    dates = weekly_dates(close.index, n_weeks)
    fxd = fx.reindex(fx.index.union(close.index)).ffill().bfill()
    d0 = dates[0]
    px0 = close.loc[d0]
    w = weights[[s for s in weights.index if s in close and px0.get(s, np.nan) == px0.get(s, np.nan)]]
    w = w / w.sum()
    smalls = set(meta.index[meta["cap_bucket"] == "Small"]) & set(w.index)
    paper.fund(store, d0, amount_aed, float(fxd.loc[d0]), w, px0, smalls,
               {"benchmark": bench, "method": method, "risk_profile": profile, "theme": theme, "frequency": "Weekly",
                "approval_mode": "auto" if auto_approve else "propose", "simulation": True})
    win0 = close.loc[close.index <= d0].tail(3 * 252)
    store.set_meta(**baseline(win0, w, win0[bench] if bench in win0 else None))
    allowed = B.theme_ok_symbols(meta, theme)
    start_shares = store.positions()
    start_cash = store.cash_inr()
    for i, d in enumerate(dates[1:], 1):
        window = close.loc[close.index <= d]

        def cands(window=window, d=d):
            win = window.tail(3 * 252)
            vol = volume.reindex(index=win.index)
            cfg = B.BTConfig(profile=profile, theme=theme, horizon=horizon, rf=rf, shortlist=40)
            return list(B.screen_at(win, vol, win[bench] if bench in win else win.iloc[:, 0], meta, allowed, cfg).index)

        ctx = RB.CheckContext(as_of=d.date(), prices=close.loc[d], fx=float(fxd.loc[d]), close=window, bench=bench,
                              meta=meta, profile=profile, theme=theme, horizon=horizon, cons=cons, method=method,
                              locked=locked, excluded=excluded, rf=rf,
                              remaining_years=max(horizon_years - (d - d0).days / 365.25, 0.25), candidates=cands)
        rep = RB.run_check(store, ctx, "simulated")
        if rep["trades"] and auto_approve:
            RB.apply_check(store, rep["check_id"], close.loc[d], float(fxd.loc[d]), d.date(), auto=True)
        if progress:
            progress(i / (len(dates) - 1), f"Week {i} of {len(dates) - 1} · {d:%d %b %Y}")
    idx = close.index[(close.index >= d0) & (close.index <= dates[-1])]
    values = paper.value_history(store, close.loc[idx], fxd)
    bh = ((close.loc[idx, start_shares.index].ffill() * start_shares).sum(axis=1) + start_cash) / fxd.reindex(idx)
    b = close.loc[idx, bench].ffill() / fxd.reindex(idx)
    bench_aed = b / b.iloc[0] * store.contributions_aed()
    return {"store": store, "values": values, "buyhold": bh, "bench": bench_aed, "checks": store.checks(),
            "trades": store.trades(), "dates": dates}
