"""Walk-forward backtest (brief Phase J, Section 12).

At each rebalance date t we use ONLY prices before t (no look-ahead): re-run a fast, vectorised
version of the screening funnel (data quality, liquidity, NRI list, theme, return/risk limits,
beta limit, risk-adjusted ranking), re-optimise with the investor's method and limits, then trade
at day t's close in whole shares. Every trade pays the full cost model; every sale pays NRI TDS
(STCG/LTCG, ₹1.25 lakh LTCG exemption per Indian financial year), selling long-term lots first.
Values are tracked in INR and reported in AED with the actual AED/INR path.

Strategies compared (same screens and targets):
- "rule"     : trade at each rebalance only where a weight is outside its band
               (±25% relative or ±3 pp) or a stock enters/leaves — the app's cost-aware rule
- "weekly"   : rebalance fully to target EVERY week, regardless of cost
- "equal"    : equal weights across the top screened names, fully rebalanced each period
- "buyhold"  : buy the first portfolio and never trade
- benchmark  : the benchmark index in AED (no costs)

Simplifications (disclosed on the page): today's Nifty 500 list is used for the whole history
(survivorship bias); fundamentals (Stage 8) are skipped because point-in-time fundamentals are
not available; today's tax rules are applied throughout; losses only offset gains in the same sale.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from core import costs_tax as ct
from core import optimise as O
from core.config import load_yaml
from core.screening import ScreenSettings
from core.themes import business_check, themes

TD = 252


@dataclass
class BTConfig:
    profile: str = "Moderate"
    theme: str = "all_market"
    horizon: str = "3-5"
    method: str = "max_sharpe"
    cons: dict = field(default_factory=dict)
    amount_aed: float = 100000.0
    start: str | None = None
    rebalance: str = "Q"                 # "M" monthly or "Q" quarterly
    lookback_years: float = 3.0
    shortlist: int = 40
    band_rel: float = 0.25
    band_abs: float = 0.03
    rf: float = 0.056


# ── fast screen ──────────────────────────────────────────────────────────────

def theme_ok_symbols(meta: pd.DataFrame, theme_key: str) -> set[str]:
    th = themes()[theme_key]
    ok = set()
    for sym, r in meta.iterrows():
        if business_check(r["name"], r["industry"], r["cap_bucket"], th)[0] != "reject" and not r.get("nri_restricted", False):
            ok.add(sym)
    return ok


def screen_at(close: pd.DataFrame, volume: pd.DataFrame, bench: pd.Series, meta: pd.DataFrame,
              allowed: set[str], cfg: BTConfig) -> pd.Series:
    """Vectorised screen on data strictly before the rebalance date. Returns composite scores of the
    shortlist, best first."""
    th = load_yaml("thresholds")
    rules = th["profiles"][cfg.profile]
    hadj = th["horizon_adjust"].get(cfg.horizon, 1.0)
    n = len(close)
    cols = [c for c in close.columns if c in allowed]
    px = close[cols]
    ok = (px.notna().sum() >= 0.95 * n) & px.tail(10).notna().all()
    tv = (px * volume.reindex(columns=cols)).tail(126).median()
    ok &= tv >= th["liquidity"]["min_median_traded_value_inr"]
    px = px.loc[:, ok[ok].index].ffill()
    if px.shape[1] == 0:
        return pd.Series(dtype=float)
    r = px.pct_change(fill_method=None).iloc[1:].fillna(0.0)
    clean = r.abs().max() <= 1.5                     # drop corrupt series (impossible one-day jumps)
    px, r = px.loc[:, clean], r.loc[:, clean]
    rb = bench.reindex(px.index).ffill().pct_change(fill_method=None).iloc[1:].fillna(0.0)
    mean = r.mean() * TD
    vol = r.std() * math.sqrt(TD)
    dd = (px / px.cummax() - 1).min()
    rfd = (1 + cfg.rf) ** (1 / TD) - 1
    down = np.sqrt((np.minimum(r - rfd, 0) ** 2).mean()) * math.sqrt(TD)
    beta = ((r - r.mean()).mul(rb - rb.mean(), axis=0)).mean() / rb.var(ddof=0)
    years = len(r) / TD
    cagr = (px.iloc[-1] / px.iloc[0]) ** (1 / years) - 1
    keep = (dd > rules["max_drawdown"]["reject"] * hadj) & (vol < rules["volatility"]["reject"] * hadj) & \
        (beta < rules["beta"]["reject"])
    sharpe = (mean - cfg.rf) / vol
    sortino = (mean - cfg.rf) / down
    calmar = cagr / dd.abs()
    mom = px.iloc[-22] / px.iloc[-min(253, len(px))] - 1 if len(px) > 22 else mean
    score = pd.concat([sharpe.rank(pct=True), sortino.rank(pct=True), calmar.rank(pct=True),
                       mom.rank(pct=True)], axis=1).mean(axis=1) * 100
    score = score[keep[keep].index].sort_values(ascending=False)
    chosen, per = [], {}
    cap_ind = load_yaml("thresholds")["shortlist"]["max_per_industry"]
    for s in score.index:
        ind = meta.at[s, "industry"] if s in meta.index else "Unclassified"
        if per.get(ind, 0) < cap_ind:
            chosen.append(s)
            per[ind] = per.get(ind, 0) + 1
        if len(chosen) >= cfg.shortlist:
            break
    return score[chosen]


def targets_at(close: pd.DataFrame, bench: pd.Series, meta: pd.DataFrame, score: pd.Series,
               cfg: BTConfig) -> pd.Series:
    syms = list(score.index)
    inp = O.build_inputs(close[syms].ffill(), bench, meta["industry"], meta["cap_bucket"],
                         pd.Series(np.nan, index=syms), score, cfg.rf)
    cons = O.Constraints.from_dict(cfg.cons)
    return O.optimise(cfg.method, inp, cons, cfg.profile).weights


def schedule(dates: pd.DatetimeIndex, freq: str) -> list[pd.Timestamp]:
    """First trading day of each month ("M") or quarter ("Q")."""
    s = pd.Series(dates, index=dates)
    key = dates.to_period("Q" if freq == "Q" else "M")
    return list(s.groupby(key).first())


def build_targets(close: pd.DataFrame, volume: pd.DataFrame, bench: pd.Series, meta: pd.DataFrame,
                  cfg: BTConfig, progress: Callable[[float, str], None] | None = None) -> dict:
    """{rebalance date: (optimised weights, equal-weight targets)} using only data before each date."""
    allowed = theme_ok_symbols(meta.reindex([c for c in close.columns if c in meta.index]), cfg.theme)
    lb = int(cfg.lookback_years * TD)
    first_ok = close.index[min(lb + 5, len(close) - 1)]
    start = max(pd.Timestamp(cfg.start), first_ok) if cfg.start else first_ok
    dates = schedule(close.index[close.index >= start], cfg.rebalance)
    out = {}
    k_eq = int(cfg.cons.get("max_stocks", 25))
    for i, t in enumerate(dates):
        pos = close.index.get_loc(t)
        win = slice(max(0, pos - lb), pos)                      # strictly before t
        cw, vw, bw = close.iloc[win], volume.iloc[win], bench.iloc[win]
        sc = screen_at(cw, vw, bw, meta, allowed, cfg)
        if len(sc) >= max(5, int(cfg.cons.get("min_stocks", 10)) // 2):
            try:
                w = targets_at(cw, bw, meta, sc, cfg)
            except Exception:
                w = pd.Series(1 / len(sc), index=sc.index)
            eq = pd.Series(1.0, index=sc.index[:k_eq])
            out[t] = (w, eq / eq.sum())
        if progress:
            progress((i + 1) / len(dates), f"Re-screening & optimising · {t:%b %Y} ({i + 1}/{len(dates)})")
    return out


# ── simulation with lots, costs and tax ──────────────────────────────────────

def indian_fy(d: pd.Timestamp) -> int:
    return d.year if d.month >= 4 else d.year - 1


@dataclass
class SimResult:
    name: str
    value_aed: pd.Series
    costs_aed: float
    taxes_aed: float
    traded_aed: float
    n_trades: int
    trades: pd.DataFrame


def simulate(name: str, close: pd.DataFrame, fx: pd.Series, targets: dict, mode: str, cfg: BTConfig,
             smallcaps: set[str]) -> SimResult:
    reb = sorted(targets)
    if not reb:
        return SimResult(name, pd.Series(dtype=float), 0, 0, 0, 0, pd.DataFrame())
    days = close.index[close.index >= reb[0]]
    px_all = close.loc[days].ffill()
    fxd = fx.reindex(fx.index.union(days)).ffill().bfill().reindex(days)
    cash = cfg.amount_aed * fxd.iloc[0] * (1 - ct.fx_spread())
    shares: dict[str, int] = {}
    lots: dict[str, list[list]] = {}
    exempt: dict[int, float] = {}
    lt_ex = load_yaml("tax_and_costs")["tax"]["ltcg"]["annual_exemption_inr"]
    costs = taxes = traded = 0.0
    log = []
    values = np.empty(len(days))
    last_week = None
    ti = 0
    cur_target = None

    def sell(sym, qty, t, p):
        nonlocal cash, costs, taxes, traded
        if qty <= 0:
            return
        value = qty * p
        cb = ct.trade_cost_inr(value, "sell", sym in smallcaps).total
        cps = cb / qty                                   # selling cost per share (transfer expense)
        lt_d = ct.lt_qualifying_date
        # holding-period aware: sell long-term lots first (oldest first), then short-term lots
        ls = sorted(lots[sym], key=lambda l: (not (t.date() >= lt_d(l[0].date())), l[0]))
        left, st_g, lt_g = qty, 0.0, 0.0
        for l in ls:
            if left <= 0:
                break
            q = min(left, l[1])
            g = q * (p - l[2] - cps)
            if t.date() >= lt_d(l[0].date()):
                lt_g += g
            else:
                st_g += g
            l[1] -= q
            left -= q
        lots[sym] = [l for l in lots[sym] if l[1] > 0]
        if st_g < 0:                                     # losses offset gains within the same sale
            lt_g, st_g = lt_g + st_g, 0.0
        if lt_g < 0:
            st_g, lt_g = max(st_g + lt_g, 0.0), 0.0
        fy = indian_fy(t)
        left_ex = exempt.get(fy, lt_ex)
        tx = ct.nri_tds(st_g, lt_g, left_ex)
        exempt[fy] = left_ex - tx.ltcg_exempt_used_inr
        shares[sym] -= qty
        if shares[sym] == 0:
            del shares[sym]
        cash += value - cb - tx.total_inr
        costs += cb
        taxes += tx.total_inr
        traded += value
        log.append((t, sym, "SELL", qty, p, cb, tx.total_inr))

    def buy(sym, qty, t, p):
        nonlocal cash, costs, traded
        if qty <= 0:
            return
        value = qty * p
        cb = ct.trade_cost_inr(value, "buy", sym in smallcaps).total
        while qty > 0 and value + cb > cash:
            qty -= 1
            value = qty * p
            cb = ct.trade_cost_inr(value, "buy", sym in smallcaps).total if qty else 0
        if qty <= 0:
            return
        cash -= value + cb
        costs += cb
        traded += value
        shares[sym] = shares.get(sym, 0) + qty
        lots.setdefault(sym, []).append([t, qty, p])
        log.append((t, sym, "BUY", qty, p, cb, 0.0))

    def rebalance(target: pd.Series, t, p: pd.Series, bands: bool):
        V = cash + sum(q * p[s] for s, q in shares.items())
        cur = {s: q * p[s] / V for s, q in shares.items()}
        for s in list(shares):                                   # sells first
            tw = target.get(s, 0.0)
            if tw == 0:
                sell(s, shares[s], t, p[s])
                continue
            if bands and abs(cur[s] - tw) <= max(cfg.band_abs, cfg.band_rel * tw):
                continue
            want = int(tw * V // p[s])
            if want < shares[s]:
                sell(s, shares[s] - want, t, p[s])
        for s, tw in target.sort_values(ascending=False).items():  # then buys
            if not (p.get(s, np.nan) > 0):
                continue
            cw = cur.get(s, 0.0)
            if bands and s in shares and abs(cw - tw) <= max(cfg.band_abs, cfg.band_rel * tw):
                continue
            want = int(tw * V // p[s])
            have = shares.get(s, 0)
            if want > have:
                buy(s, want - have, t, p[s])

    for i, t in enumerate(days):
        p = px_all.loc[t]
        trade_now, bands = False, False
        while ti < len(reb) and reb[ti] <= t:
            cur_target = targets[reb[ti]]
            ti += 1
            if mode in ("rule", "equal") or (mode == "buyhold" and i == 0):
                trade_now = True
        if mode == "weekly" and cur_target is not None:
            wk = t.isocalendar()[:2]
            if wk != last_week:
                trade_now, last_week = True, wk
        if trade_now and cur_target is not None:
            tgt = cur_target[1] if mode == "equal" else cur_target[0]
            bands = mode == "rule" and bool(shares)
            rebalance(tgt[tgt > 0], t, p, bands)
        values[i] = (cash + sum(q * p[s] for s, q in shares.items() if p[s] == p[s])) / fxd.loc[t]
    fx_mean = float(fxd.mean())
    tr = pd.DataFrame(log, columns=["date", "symbol", "side", "shares", "price_inr", "cost_inr", "tax_inr"])
    return SimResult(name, pd.Series(values, index=days), costs / fx_mean, taxes / fx_mean, traded / fx_mean,
                     len(tr), tr)


# ── data ─────────────────────────────────────────────────────────────────────

BT_START = "2012-01-01"


def bt_universe() -> list[str]:
    """Today's Nifty 500 (Nifty 100 + Midcap 150 + Smallcap 250)."""
    from core.universe import index_lists

    idx = index_lists()
    syms = []
    for k in ("nifty100", "midcap150", "smallcap250"):
        df = idx.get(k)
        if df is not None and not df.empty:
            syms += df["Symbol"].str.strip().tolist()
    return sorted(set(syms))


def bt_data(benchmarks: list[str], progress: Callable[[float, str], None] | None = None,
            refresh: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Long daily history (from 2012) for the backtest universe + benchmarks. Cached; demo uses snapshot."""
    from core import state
    from core.config import cache_dir, demo_dir

    d = demo_dir() if state.demo_mode() else cache_dir()
    fc, fv = d / "bt_close.parquet", d / "bt_volume.parquet"
    if fc.exists() and (state.demo_mode() or not refresh):
        c, v = pd.read_parquet(fc), pd.read_parquet(fv)
        age = (pd.Timestamp.today() - c.index.max()).days
        if state.demo_mode() or age <= 7:
            return c, v
    from core.providers import yf as yfp

    syms = bt_universe() + benchmarks
    close, vol = yfp.download([yfp.to_yahoo(s) for s in syms], start=pd.Timestamp(BT_START).date(),
                              progress=progress)
    close.columns = [yfp.from_yahoo(x) for x in close.columns]
    vol.columns = [yfp.from_yahoo(x) for x in vol.columns]
    close.astype("float32").to_parquet(fc)
    vol.astype("float32").to_parquet(fv)
    return close, vol


# ── analytics ────────────────────────────────────────────────────────────────

def perf(v: pd.Series, rf: float) -> dict:
    from core import metrics as M

    r = v.pct_change().dropna()
    yrs = len(r) / TD
    cagr = (v.iloc[-1] / v.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    vol = r.std() * math.sqrt(TD)
    mdd = M.max_drawdown(v)
    return {"Final value (AED)": v.iloc[-1], "CAGR": cagr, "Volatility": vol,
            "Sharpe": (cagr - rf) / vol if vol else np.nan, "Max drawdown": mdd,
            "Calmar": cagr / abs(mdd) if mdd < 0 else np.nan}


def rolling_sharpe(v: pd.Series, rf: float, window: int = TD) -> pd.Series:
    r = v.pct_change()
    rfd = (1 + rf) ** (1 / TD) - 1
    return ((r - rfd).rolling(window).mean() / r.rolling(window).std() * math.sqrt(TD)).dropna()


def regimes(bench_inr: pd.Series, window: int = 200) -> pd.Series:
    """'Bull' when the benchmark is above its 200-day average, else 'Bear'."""
    ma = bench_inr.rolling(window).mean()
    return pd.Series(np.where(bench_inr >= ma, "Bull", "Bear"), index=bench_inr.index).where(ma.notna())


def regime_returns(v: pd.Series, reg: pd.Series) -> dict:
    r = v.pct_change().dropna()
    g = reg.reindex(r.index)
    out = {}
    for name in ("Bull", "Bear"):
        rr = r[g == name]
        out[name] = (1 + rr).prod() ** (TD / len(rr)) - 1 if len(rr) > 20 else np.nan
    return out
