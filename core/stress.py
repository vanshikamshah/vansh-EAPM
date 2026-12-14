"""Stress testing & scenarios (brief Phase I, Section 11). Scenario definitions: config/scenarios.yaml.

Conventions
- `fx` in scenarios = change in the rupee's value vs AED; AED value multiplies by (1 + fx).
- AED return = (1 + INR return) × (1 + fx) − 1. With an FX path, (1 + fx) = FX_start / FX_end
  where FX is INR per AED.
- Hypothetical stock shock: rᵢ = βᵢ·market + sector add-on + size add-on (+ high-debt add-on), floored at −95%.
- Recovery months: n = ln(1 / (1 + loss)) / ln(1 + r_m), r_m = (1 + E[R])^(1/12) − 1.
- Correlation shock: Σ' = D (ρ·J + (1−ρ)·I) D, loss = −z · σ'_p · √(h/252).
- Monte Carlo: monthly steps; V_t = V_{t−1}(1 + r_t) + top-up. 'bootstrap' resamples the portfolio's
  historical monthly AED returns after re-centring them on the model's expected return (keeps the
  real fat tails without the selection-biased past average); 'normal' draws log-normal returns
  with the model's μ and the portfolio's AED volatility.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from core import state
from core.config import app_cfg, cache_dir, demo_dir, load_yaml


def cfg() -> dict:
    return load_yaml("scenarios")


# ── data for historical windows ──────────────────────────────────────────────

def _stress_dir():
    d = (demo_dir() if state.demo_mode() else cache_dir()) / "stress"
    d.mkdir(parents=True, exist_ok=True)
    return d


def window_closes(key: str, symbols: list[str]) -> pd.DataFrame:
    """Daily closes for a scenario window (padded ±10 days), cached per window; fetches only new symbols."""
    sc = cfg()["historical"][key]
    f = _stress_dir() / f"{key}.parquet"
    have = pd.read_parquet(f) if f.exists() else pd.DataFrame()
    nodata_f = _stress_dir() / f"{key}_nodata.txt"
    nodata = set(nodata_f.read_text().split()) if nodata_f.exists() else set()
    need = [s for s in symbols if s not in have.columns and s not in nodata]
    if need and not state.demo_mode():
        from core.providers import yf as yfp

        start = pd.Timestamp(sc["start"]) - pd.Timedelta(days=10)
        end = pd.Timestamp(sc["end"]) + pd.Timedelta(days=10)
        try:
            close, _ = yfp.download([yfp.to_yahoo(s) for s in need], start=start.date(), end=end.date())
            close.columns = [yfp.from_yahoo(c) for c in close.columns]
            have = have.join(close, how="outer") if not have.empty else close
            have.to_parquet(f)
            missing = set(need) - set(close.columns)
        except Exception:
            missing = set(need)
        if missing:
            nodata_f.write_text(" ".join(sorted(nodata | missing)))
    return have.reindex(columns=[s for s in symbols if s in have.columns])


def fx_long(start: date, end: date) -> pd.Series:
    """INR per AED over any period: Yahoo AEDINR=X spliced with USDINR ÷ 3.6725 where missing."""
    if state.demo_mode():
        f = _stress_dir() / "fx_long.parquet"
        s = pd.read_parquet(f)["AEDINR"] if f.exists() else pd.Series(dtype=float)
        return s.loc[pd.Timestamp(start): pd.Timestamp(end)]
    from core.providers import yf as yfp

    c = app_cfg()["currency"]
    close, _ = yfp.download([c["fx_tickers"]["direct"], c["fx_tickers"]["usd_inr"]], start=start, end=end)
    direct = close.get(c["fx_tickers"]["direct"], pd.Series(dtype=float))
    derived = close.get(c["fx_tickers"]["usd_inr"], pd.Series(dtype=float)) / c["aed_usd_peg"]
    s = direct.where((direct > 8) & (direct < 40)).combine_first(derived).ffill()
    return s.rename("AEDINR")


# ── historical replay ────────────────────────────────────────────────────────

@dataclass
class Replay:
    key: str
    label: str
    story: str
    start: str
    end: str
    port_inr: float
    fx_change: float
    port_aed: float
    bench_aed: float
    detail: pd.DataFrame          # per holding: weight, source, ret_inr, contribution
    path: pd.Series               # portfolio AED value (start = 1)
    bench_path: pd.Series
    path_inr: pd.Series | None = None   # same, in rupees (no currency effect) — for the INR display view


def _window_return(s: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> tuple[float, pd.Series] | None:
    s = s.dropna()
    a = s[s.index >= start]
    b = s[s.index <= end]
    if a.empty or b.empty or (a.index[0] - start).days > 7 or s.index.min() > start + pd.Timedelta(days=7):
        return None
    seg = s.loc[a.index[0]: b.index[-1]]
    if seg.pct_change().abs().max() > MAX_DAILY_JUMP:    # corrupt data (exchange circuit limits make this impossible)
        return None
    return float(seg.iloc[-1] / seg.iloc[0] - 1), seg / seg.iloc[0]


MAX_DAILY_JUMP = 1.5   # a >150% one-day move in a listed Indian stock = bad data, not a real price


def historical_replay(key: str, weights: pd.Series, sectors: pd.Series, bench: str) -> Replay:
    c = cfg()
    sc = c["historical"][key]
    start, end = pd.Timestamp(sc["start"]), pd.Timestamp(sc["end"])
    proxies = sorted(set(c["sector_proxy"].values()) | set(c["fallback_proxies"]) | {bench})
    closes = window_closes(key, list(weights.index) + proxies)
    fx = fx_long((start - pd.Timedelta(days=15)).date(), (end + pd.Timedelta(days=15)).date())
    rows, paths = [], {}
    for sym, w in weights.items():
        got, src = None, sym
        if sym in closes:
            got = _window_return(closes[sym], start, end)
            if got is None and closes[sym].loc[start:end].notna().sum() > 5:
                src = "bad data"
        if got is None:
            for p in [c["sector_proxy"].get(sectors.get(sym, ""), None)] + c["fallback_proxies"]:
                if p and p in closes:
                    got = _window_return(closes[p], start, end)
                    if got is not None:
                        src = f"proxy: {p}" + (" (own data corrupt)" if src == "bad data" else "")
                        break
        if got is None:
            rows.append({"symbol": sym, "weight": w, "source": "no data", "ret_inr": np.nan})
            continue
        rows.append({"symbol": sym, "weight": w, "source": "own price" if src == sym else src, "ret_inr": got[0]})
        paths[sym] = got[1]
    det = pd.DataFrame(rows).set_index("symbol")
    ok = det["ret_inr"].notna()
    wn = det.loc[ok, "weight"] / det.loc[ok, "weight"].sum()
    port_inr = float((wn * det.loc[ok, "ret_inr"]).sum())
    fxw = fx.loc[start - pd.Timedelta(days=7): end].dropna()
    fx0 = float(fxw[fxw.index <= start].iloc[-1]) if (fxw.index <= start).any() else float(fxw.iloc[0])
    fx1 = float(fxw.iloc[-1])
    fx_change = fx0 / fx1 - 1
    pv = pd.DataFrame(paths).ffill().bfill()
    path_inr = (pv[wn.index] * wn).sum(axis=1)
    fx_path = fx.reindex(path_inr.index.union(fx.index)).ffill().reindex(path_inr.index)
    path = path_inr * (fx0 / fx_path)
    bres = _window_return(closes[bench], start, end) if bench in closes else None
    if bres is None:
        bres = _window_return(closes["^NSEI"], start, end) if "^NSEI" in closes else (np.nan, pd.Series(dtype=float))
    bp = bres[1] * (fx0 / fx.reindex(bres[1].index.union(fx.index)).ffill().reindex(bres[1].index)) \
        if len(bres[1]) else bres[1]
    det["contribution_inr"] = det["weight"] * det["ret_inr"]
    return Replay(key, sc["label"], sc["story"], sc["start"], sc["end"], port_inr, fx_change,
                  (1 + port_inr) * (1 + fx_change) - 1, (1 + bres[0]) * (1 + fx_change) - 1, det, path, bp,
                  path_inr)


# ── hypothetical, NRI and correlation shocks ─────────────────────────────────

@dataclass
class Shock:
    key: str
    label: str
    kind: str                     # "Hypothetical" | "NRI currency" | "Correlation"
    port_inr: float
    fx_change: float
    port_aed: float
    detail: pd.DataFrame | None = None
    note: str = ""


def stock_shocks(sc: dict, betas: pd.Series, sectors: pd.Series, caps: pd.Series,
                 debt_to_equity: pd.Series | None = None) -> pd.Series:
    """rᵢ = βᵢ·market + sector add-on + size add-on (+ high-debt add-on), floored at −95%."""
    r = betas.fillna(1.0) * sc.get("market", 0.0)
    r = r + sectors.reindex(r.index).map(sc.get("sectors", {})).fillna(0.0)
    r = r + caps.reindex(r.index).map(sc.get("caps", {})).fillna(0.0)
    if "high_debt" in sc and debt_to_equity is not None:
        r = r + (debt_to_equity.reindex(r.index) > 1).astype(float) * sc["high_debt"]
    return r.clip(lower=-0.95)


def apply_shock(key: str, sc: dict, kind: str, weights: pd.Series, betas: pd.Series, sectors: pd.Series,
                caps: pd.Series, de: pd.Series | None = None) -> Shock:
    r = stock_shocks(sc, betas.reindex(weights.index), sectors, caps, de)
    port = float((weights * r).sum())
    note = ""
    if "extra_slippage" in sc:
        slip = float((weights * caps.reindex(weights.index).map(sc["extra_slippage"]).fillna(0)).sum())
        port -= slip
        note = f"includes {slip:.1%} extra cost to sell in a thin market"
    fxc = sc.get("fx", 0.0)
    det = pd.DataFrame({"weight": weights, "shock_inr": r, "contribution_inr": weights * r})
    return Shock(key, sc["label"], kind, port, fxc, (1 + port) * (1 + fxc) - 1, det, note)


def correlation_shock(weights: pd.Series, cov: pd.DataFrame) -> Shock:
    c = cfg()["correlation_shock"]
    S = cov.loc[weights.index, weights.index].to_numpy()
    sd = np.sqrt(np.diag(S))
    n = len(sd)
    rho = np.full((n, n), c["rho"])
    np.fill_diagonal(rho, 1.0)
    S2 = np.outer(sd, sd) * rho
    w = weights.to_numpy(float)
    h = math.sqrt(c["horizon_days"] / 252)
    normal = -c["z"] * math.sqrt(w @ S @ w) * h
    stressed = -c["z"] * math.sqrt(w @ S2 @ w) * h
    return Shock("corr_09", c["label"], "Correlation", stressed, 0.0, stressed, None,
                 f"1-month 99% loss {stressed:.1%} vs {normal:.1%} with today's correlations")


def all_shocks(weights, betas, sectors, caps, cov, de=None) -> list[Shock]:
    c = cfg()
    out = [apply_shock(k, v, "Hypothetical", weights, betas, sectors, caps, de) for k, v in c["hypothetical"].items()]
    out.append(correlation_shock(weights, cov))
    out += [apply_shock(k, v, "NRI currency", weights, betas, sectors, caps, de) for k, v in c["nri"].items()]
    return out


def months_to_recover(loss: float, exp_return: float) -> float:
    """Months to climb back from `loss` (e.g. −0.25) growing at `exp_return` a year."""
    if loss >= 0:
        return 0.0
    if exp_return <= 0:
        return float("inf")
    rm = (1 + exp_return) ** (1 / 12) - 1
    return math.log(1 / (1 + loss)) / math.log(1 + rm)


# ── Monte Carlo ──────────────────────────────────────────────────────────────

@dataclass
class MonteCarlo:
    months: int
    bands: pd.DataFrame           # index month, columns p5,p25,p50,p75,p95 (AED)
    final: np.ndarray             # final AED values per path
    invested: float               # amount + top-ups
    prob_loss: float
    prob_target: float
    target: float


def monte_carlo(amount: float, years: float, exp_return: float, vol_aed: float,
                hist_monthly_aed: pd.Series | None = None, topup: float = 0.0, target: float | None = None,
                method: str = "bootstrap", paths: int | None = None, seed: int | None = None) -> MonteCarlo:
    mc = cfg()["monte_carlo"]
    paths = paths or mc["paths"]
    rng = np.random.default_rng(mc["seed"] if seed is None else seed)
    n = max(int(round(years * 12)), 1)
    mu_m = (1 + exp_return) ** (1 / 12) - 1
    if method == "bootstrap" and hist_monthly_aed is not None and len(hist_monthly_aed) >= 24:
        resid = hist_monthly_aed.to_numpy() - hist_monthly_aed.mean()
        draws = rng.choice(resid, size=(paths, n), replace=True) + mu_m
    else:
        s = vol_aed / math.sqrt(12)
        m = math.log(1 + mu_m) - s ** 2 / 2
        draws = np.exp(rng.normal(m, s, size=(paths, n))) - 1
    draws = np.clip(draws, -0.95, None)
    v = np.empty((paths, n + 1))
    v[:, 0] = amount
    for t in range(1, n + 1):
        v[:, t] = v[:, t - 1] * (1 + draws[:, t - 1]) + topup
    invested = amount + topup * n
    target = target if target is not None else invested * (1 + exp_return) ** years
    q = np.percentile(v, [5, 25, 50, 75, 95], axis=0).T
    bands = pd.DataFrame(q, columns=["p5", "p25", "p50", "p75", "p95"])
    fin = v[:, -1]
    return MonteCarlo(n, bands, fin, invested, float((fin < invested).mean()), float((fin >= target).mean()), target)
