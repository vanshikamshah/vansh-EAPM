"""Monitoring & rebalancing engine (Section 13): monitor often, trade only when it's worth it.

At each check:
1. Re-score every holding with the checkpoint metrics (data up to the check date only).
2. Detect: checkpoint failures, theme / NRI-list breaches, weight drift outside the band
   (±25% relative or ±3 pp), portfolio volatility drift, correlation drift, stale thesis notes.
3. Build a candidate target: replace failing holdings with the best theme-eligible alternatives,
   re-optimise around locked stocks; otherwise keep the stored targets.
4. Price the trades: brokerage, STT, fees, GST, stamp, PIS, slippage + lot-level NRI TDS (long-term
   lots first). Short-term sales that would turn long-term within the flag window are deferred
   when the trade isn't urgent.
5. Expected benefit = Δ certainty-equivalent return × portfolio value × remaining horizon (capped):
   U(w) = wᵀμ − (λ/2)·wᵀΣw, cash earning the risk-free rate.
6. Propose trades only if benefit − total cost beats the threshold and turnover stays under the cap —
   except mandatory sales (stock added to the RBI NRI caution/ban list). Never sell locked stocks;
   never buy excluded or off-theme stocks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import numpy as np
import pandas as pd

from core import metrics as M
from core import optimise as O
from core import paper
from core import risk as R
from core.config import load_yaml
from core.costs_tax import trade_cost_inr
from core.portfolio_store import Store
from core.screening import (SEVERITY, ScreenSettings, check_distribution, check_return_risk, check_systematic,
                            worst)
from core.themes import business_check, themes


def mcfg() -> dict:
    from core.strategy import portfolio_cfg

    return portfolio_cfg()["monitoring"]


@dataclass
class CheckContext:
    as_of: date
    prices: pd.Series                  # INR prices on the check date
    fx: float                          # INR per AED on the check date
    close: pd.DataFrame                # adjusted closes up to the check date (holdings, candidates, benchmark)
    bench: str
    meta: pd.DataFrame                 # index symbol: name, industry, cap_bucket, nri_restricted
    profile: str
    theme: str
    horizon: str
    cons: O.Constraints
    method: str
    locked: list = field(default_factory=list)
    excluded: list = field(default_factory=list)
    rf: float = 0.056
    remaining_years: float = 3.0
    candidates: Callable[[], list[str]] | None = None    # ranked replacement candidates (lazy)
    notes_updated: dict = field(default_factory=dict)    # symbol → ISO date of thesis notes
    fundamentals: pd.DataFrame | None = None             # latest fundamentals (live checks only)


def _utility(w: pd.Series, mu: pd.Series, cov: pd.DataFrame, cash_w: float, rf: float, lam: float) -> float:
    w = w[w > 0]
    er = float(w @ mu.reindex(w.index).fillna(rf)) + cash_w * rf
    var = float(w @ cov.loc[w.index, w.index] @ w)
    return er - lam / 2 * var


def run_check(store: Store, ctx: CheckContext, kind: str = "manual") -> dict:
    """Run one monitoring check and record it. Returns the report (with check_id)."""
    cfg = mcfg()
    lam = cfg["risk_aversion"][ctx.profile]
    theme = themes()[ctx.theme]
    val = paper.valuation(store, ctx.prices, ctx.fx, ctx.as_of)
    H = val["holdings"]
    V_inr = val["total_aed"] * ctx.fx
    held = list(H.index)
    m = store.meta()
    targets = pd.Series(m.get("targets", {}), dtype=float)
    lb = ctx.close.loc[ctx.close.index > pd.Timestamp(ctx.as_of) - pd.DateOffset(years=cfg["lookback_years"])]
    bench_p = lb[ctx.bench].dropna() if ctx.bench in lb else lb.iloc[:, 0]
    s = ScreenSettings(profile=ctx.profile, theme=ctx.theme, horizon=ctx.horizon).resolved()
    alerts: list[tuple[str, str]] = []
    failing, mandatory = [], []

    # 1–2. re-score holdings
    for sym in held:
        meta = ctx.meta.loc[sym] if sym in ctx.meta.index else None
        if meta is not None and bool(meta.get("nri_restricted", False)):
            mandatory.append(sym)
            alerts.append(("reject", f"{sym} is now on the RBI NRI/FPI caution-ban list — must be sold."))
            continue
        if meta is not None and business_check(meta["name"], meta["industry"], meta["cap_bucket"], theme)[0] == "reject":
            alerts.append(("investigate", f"{sym} is outside your theme (kept because you added it as an override)."))
        p = lb[sym].dropna() if sym in lb else pd.Series(dtype=float)
        if len(p) < 120:
            continue
        mt = M.stock_metrics(p, bench_p, ctx.rf)
        flags = check_return_risk(mt, s) + check_distribution(mt, s) + check_systematic(mt, s)
        wd = worst(flags)
        if wd == "reject":
            why = next(r for d, r in flags if d == "reject")
            if sym in ctx.locked:
                alerts.append(("investigate", f"{sym} now fails a checkpoint ({why}) — kept because it's locked."))
            else:
                failing.append(sym)
                alerts.append(("reject", f"{sym} now fails a checkpoint: {why}."))
        elif wd == "reduce":
            alerts.append(("reduce", f"{sym}: " + next(r for d, r in flags if d == "reduce")))

    # weight drift
    cur_w = (H["value_aed"] / val["total_aed"]) if len(H) else pd.Series(dtype=float)
    tgt_now = targets.reindex(held).fillna(0)
    tgt_now = tgt_now / tgt_now.sum() if tgt_now.sum() > 0 else tgt_now
    band = np.maximum(cfg["band_abs"], cfg["band_rel"] * tgt_now)
    drift = (cur_w - tgt_now).abs()
    drifted = list(drift[drift > band].index)
    for sym in drifted:
        alerts.append(("investigate", f"{sym} weight {cur_w[sym]:.1%} vs target {tgt_now[sym]:.1%} — outside its band."))

    # portfolio risk & correlation drift
    rets = lb[[h for h in held if h in lb]].pct_change(fill_method=None).dropna(how="all").fillna(0)
    inp_cur = None
    risk_drift = corr_drift = False
    if rets.shape[1] >= 2:
        cov = rets.cov() * M.TRADING_DAYS
        w_now = cur_w.reindex(rets.columns).fillna(0)
        vol_now = math.sqrt(float(w_now @ cov @ w_now))
        avg_c = R.avg_pairwise(rets.corr())
        if m.get("target_vol") and vol_now > m["target_vol"] * (1 + cfg["risk_drift_rel"]):
            risk_drift = True
            alerts.append(("investigate", f"Portfolio volatility {vol_now:.1%} vs {m['target_vol']:.1%} at purchase."))
        if m.get("avg_corr") is not None and avg_c > m["avg_corr"] + cfg["corr_drift_abs"]:
            corr_drift = True
            alerts.append(("investigate", f"Average correlation rose to {avg_c:.2f} (was {m['avg_corr']:.2f})."))
        # beta, skewness and kurtosis drift (post-investment monitoring areas)
        rp = (rets @ w_now).tail(252)
        if len(rp) > 60:
            if m.get("base_beta") is not None and len(bench_p) > 60:
                b_now = M.beta(rp, bench_p.pct_change().dropna())
                if abs(b_now - m["base_beta"]) > cfg.get("beta_drift_abs", 0.2):
                    alerts.append(("investigate", f"Portfolio beta drifted to {b_now:.2f} (was {m['base_beta']:.2f})."))
            if m.get("base_skew") is not None and rp.skew() < m["base_skew"] - cfg.get("skew_drift_abs", 0.5):
                alerts.append(("investigate", f"Skewness fell to {rp.skew():.2f} (was {m['base_skew']:.2f}) — more "
                                              f"extreme down days."))
            if m.get("base_kurt") is not None and rp.kurt() > m["base_kurt"] + cfg.get("kurt_drift_abs", 3.0):
                alerts.append(("investigate", f"Tail risk rose: excess kurtosis {rp.kurt():.1f} (was "
                                              f"{m['base_kurt']:.1f})."))

    # market regime transition
    if len(bench_p) > 200:
        reg_now = "bull" if bench_p.iloc[-1] >= bench_p.rolling(200).mean().iloc[-1] else "bear"
        if m.get("last_regime") and reg_now != m["last_regime"]:
            alerts.append(("investigate", f"Market regime changed: the benchmark moved "
                                          f"{'above' if reg_now == 'bull' else 'below'} its 200-day average."))
        store.set_meta(last_regime=reg_now)

    # performance drift vs expectation (after 3 months)
    days_held = (pd.Timestamp(ctx.as_of) - pd.Timestamp(m.get("created", ctx.as_of))).days
    if m.get("expected_return") and days_held >= 90 and val["invested_aed"]:
        ann = (1 + val["total_return"]) ** (365.25 / days_held) - 1
        if ann < m["expected_return"] - 0.10:
            alerts.append(("investigate", f"Performance drift: {ann:.1%} a year so far vs {m['expected_return']:.1%} "
                                          f"expected."))

    # fundamental deterioration & valuation stretch (live checks, using the latest cached fundamentals)
    if ctx.fundamentals is not None and len(ctx.fundamentals):
        from core.screening import check_fundamentals

        for sym in held:
            if sym not in ctx.fundamentals.index:
                continue
            ind = ctx.meta.at[sym, "industry"] if sym in ctx.meta.index else ""
            fl = check_fundamentals(ctx.fundamentals.loc[sym].to_dict(), ind, s, None, None)
            for d_, r_ in fl:
                if d_ in ("reject", "reduce") or "stretched" in r_ or "Loss-making" in r_:
                    alerts.append(("investigate", f"{sym}: {r_}."))

    # thesis reminder
    stale = []
    for sym in held:
        d = ctx.notes_updated.get(sym)
        if not d or (pd.Timestamp(ctx.as_of) - pd.Timestamp(d)).days > cfg["notes_stale_days"]:
            stale.append(sym)

    # 3. candidate target
    remove = [x for x in failing + mandatory if x not in ctx.locked or x in mandatory]
    new_set = [h for h in held if h not in remove]
    added = []
    if remove and ctx.candidates:
        cands = [c for c in ctx.candidates() if c not in held and c not in ctx.excluded and c in ctx.close
                 and c in ctx.meta.index and not bool(ctx.meta.at[c, "nri_restricted"])
                 and business_check(ctx.meta.at[c, "name"], ctx.meta.at[c, "industry"],
                                    ctx.meta.at[c, "cap_bucket"], theme)[0] != "reject"]
        for sym in remove:
            sec = ctx.meta.at[sym, "industry"] if sym in ctx.meta.index else None
            pool = [c for c in cands if c not in added]
            pick = next((c for c in pool if ctx.meta.at[c, "industry"] == sec), pool[0] if pool else None)
            if pick:
                added.append(pick)
                alerts.append(("proceed", f"Replacement for {sym}: {pick} ({ctx.meta.at[pick, 'industry']})."))
        new_set += added
    reopt = bool(remove) or risk_drift or corr_drift
    universe = list(dict.fromkeys(held + added))
    px_u = lb[[u for u in universe if u in lb]].ffill()
    try:
        inp = O.build_inputs(px_u, bench_p, ctx.meta["industry"].reindex(px_u.columns),
                             ctx.meta["cap_bucket"].reindex(px_u.columns), pd.Series(np.nan, index=px_u.columns),
                             pd.Series(0.0, index=px_u.columns), ctx.rf)
    except Exception:
        inp = None
    if reopt and inp is not None and len(new_set) >= 2:
        fixed = {k: float(cur_w.get(k, 0)) for k in ctx.locked if k in new_set}
        try:
            target = O.reoptimise(ctx.method, inp, [x for x in new_set if x in inp.symbols], ctx.cons, ctx.profile, fixed)
        except Exception as e:
            alerts.append(("investigate", f"Couldn't re-optimise ({e}); keeping stored targets."))
            target = tgt_now
    else:
        target = tgt_now

    # 4. trades
    exempt_used = dict(m.get("ltcg_exempt_used", {}))
    smallcaps = set(m.get("smallcaps", []))
    trades, deferred = [], []
    for sym in sorted(set(held) | set(target.index)):
        tw = float(target.get(sym, 0.0))
        p = float(ctx.prices.get(sym, np.nan))
        if not p == p or p <= 0:
            continue
        have = int(H.at[sym, "shares"]) if sym in H.index else 0
        want = int(tw * V_inr // p)
        reason = None
        if sym in remove:
            want, reason = 0, ("NRI caution/ban list" if sym in mandatory else "Fails a checkpoint")
        elif sym in added:
            reason = "Replacement (theme-eligible, passes checkpoints)"
        elif sym in drifted or (reopt and abs(want - have) * p > 0.01 * V_inr):
            reason = "Weight outside band" if sym in drifted else "Re-optimised"
        if reason is None or want == have:
            continue
        if want < have and sym in ctx.locked and sym not in mandatory:
            continue                                         # never sell a locked stock
        qty = abs(want - have)
        sc = sym in smallcaps or (sym in ctx.meta.index and ctx.meta.at[sym, "cap_bucket"] == "Small")
        if want < have:
            sp = paper.plan_sale(store, sym, qty, p, ctx.as_of, sc, exempt_used)
            if sp.wait_saving_inr > 0 and sym not in remove:
                deferred.append(f"{sym}: waiting {sp.wait_days} days turns the gain long-term and saves about "
                                f"AED {sp.wait_saving_inr / ctx.fx:,.0f} in TDS — sale deferred.")
                continue
            fy = str(paper.indian_fy(ctx.as_of))
            exempt_used[fy] = float(exempt_used.get(fy, 0)) + max(sp.ltcg_inr, 0)
            trades.append({"side": "SELL", "symbol": sym, "shares": sp.qty, "price_inr": p, "value_inr": sp.value_inr,
                           "cost_inr": sp.cost_inr, "tax_inr": sp.tax_inr, "reason": reason,
                           "mandatory": sym in mandatory, "priority": 0 if sym in remove else 2})
        else:
            v = qty * p
            trades.append({"side": "BUY", "symbol": sym, "shares": qty, "price_inr": p, "value_inr": v,
                           "cost_inr": trade_cost_inr(v, "buy", sc).total, "tax_inr": 0.0, "reason": reason,
                           "mandatory": False, "priority": 1 if sym in added else 2})

    # turnover cap: keep mandatory/failing first, then largest
    cap = cfg["max_turnover"] * V_inr
    trades.sort(key=lambda t: (t["priority"], -t["value_inr"]))
    kept, tv = [], 0.0
    for t in trades:
        if t["mandatory"] or tv + t["value_inr"] <= cap:
            kept.append(t)
            tv += t["value_inr"]
    if len(kept) < len(trades):
        alerts.append(("investigate", f"{len(trades) - len(kept)} smaller trade(s) left out to keep turnover under "
                                      f"{cfg['max_turnover']:.0%}."))
    trades = kept

    # 5. benefit vs cost
    cost_inr = sum(t["cost_inr"] for t in trades)
    tax_inr = sum(t["tax_inr"] for t in trades)
    benefit_aed = 0.0
    if trades and inp is not None:
        post = {s_: int(H.at[s_, "shares"]) if s_ in H.index else 0 for s_ in set(held) | set(added)}
        cash_post = val["cash_inr"]
        for t in trades:
            post[t["symbol"]] += t["shares"] if t["side"] == "BUY" else -t["shares"]
            cash_post += (-1 if t["side"] == "BUY" else 1) * t["value_inr"] - t["cost_inr"] - t["tax_inr"]
        pv = pd.Series({k: q * float(ctx.prices.get(k, 0)) for k, q in post.items() if q > 0})
        tot_post = pv.sum() + cash_post
        w_cur = (H["value_aed"] * ctx.fx / V_inr) if len(H) else pd.Series(dtype=float)
        u0 = _utility(w_cur.reindex(inp.symbols).fillna(0), inp.mu, inp.cov, val["cash_inr"] / V_inr, ctx.rf, lam)
        u1 = _utility((pv / tot_post).reindex(inp.symbols).fillna(0), inp.mu, inp.cov, cash_post / tot_post, ctx.rf, lam)
        yrs = min(max(ctx.remaining_years, 0.25), cfg["benefit_horizon_cap_years"])
        benefit_aed = (u1 - u0) * val["total_aed"] * yrs
    total_cost_aed = (cost_inr + tax_inr) / ctx.fx
    net = benefit_aed - total_cost_aed
    threshold = max(cfg["min_net_benefit_aed"], cfg["min_net_benefit_pct"] * val["total_aed"])
    has_mandatory = any(t["mandatory"] for t in trades)
    n_considered = len(trades)
    if not trades:
        why = "nothing drifted or failed a checkpoint" if not (failing or drifted or risk_drift or corr_drift) \
            else "no trade could be justified after deferrals and limits"
        decision, text = "no_trade", f"Checked — no trade needed: {why}."
    elif has_mandatory or net > threshold:
        decision = "propose"
        text = (f"{len(trades)} trade(s) proposed: expected benefit AED {benefit_aed:,.0f} vs total cost AED "
                f"{total_cost_aed:,.0f} (incl. TDS AED {tax_inr / ctx.fx:,.0f}) → net AED {net:,.0f}."
                + (" Includes a mandatory NRI-limit sale." if has_mandatory else ""))
    else:
        decision = "no_trade"
        if benefit_aed <= 0:
            text = (f"Checked — no trade needed: rebalancing back to target wouldn't improve your expected "
                    f"risk-adjusted return, and would cost AED {total_cost_aed:,.0f} incl. TDS.")
        else:
            text = (f"Checked — no trade needed: costs outweigh the benefit (benefit AED {benefit_aed:,.0f} vs cost "
                    f"AED {total_cost_aed:,.0f} incl. TDS).")
        trades = []

    last = store.last_check()
    change = val["total_aed"] - last["value_aed"] if last and last.get("value_aed") else None
    report = {
        "as_of": str(ctx.as_of), "value_aed": val["total_aed"], "invested_aed": val["invested_aed"],
        "change_aed": change, "change_pct": change / last["value_aed"] if change is not None else None,
        "alerts": alerts, "deferred": deferred, "decision_text": text, "stale_notes": stale,
        "trades": [{k: v for k, v in t.items() if k != "priority"} for t in trades],
        "considered": n_considered,
        "benefit_aed": benefit_aed, "cost_aed": cost_inr / ctx.fx, "tax_aed": tax_inr / ctx.fx, "net_aed": net,
        "turnover": tv / V_inr if V_inr else 0.0, "fx": ctx.fx,
        "target": {k: float(v) for k, v in target.items() if v > 0} if decision == "propose" else None,
    }
    status = "pending" if decision == "propose" else "no_trade"
    report["check_id"] = store.add_check(ctx.as_of, kind, decision, status, val["total_aed"], report)
    return report


def apply_check(store: Store, check_id: int, prices: pd.Series, fx: float, d, auto: bool = False) -> int:
    """Execute a proposed check's trades on the paper portfolio (sells first, then buys within cash)."""
    ch = store.check(check_id)
    if not ch or ch["status"] != "pending":
        return 0
    rep = ch["report"]
    smallcaps = set(store.meta().get("smallcaps", []))
    n = 0
    for t in [t for t in rep["trades"] if t["side"] == "SELL"]:
        p = float(prices.get(t["symbol"], t["price_inr"]))
        paper.sell(store, t["symbol"], t["shares"], p, d, fx, t["symbol"] in smallcaps, t["reason"], check_id)
        n += 1
    for t in [t for t in rep["trades"] if t["side"] == "BUY"]:
        p = float(prices.get(t["symbol"], t["price_inr"]))
        qty = int(t["shares"])
        sc = t["symbol"] in smallcaps
        while qty > 0 and qty * p + trade_cost_inr(qty * p, "buy", sc).total > store.cash_inr():
            qty -= 1
        if qty > 0:
            paper.buy(store, t["symbol"], qty, p, d, fx, sc, t["reason"], check_id)
            n += 1
    if rep.get("target"):
        store.set_meta(targets=rep["target"])
    store.set_check_status(check_id, "auto-applied" if auto else "approved")
    return n


def is_due(store: Store, frequency: str, today: date | None = None) -> bool:
    days = mcfg()["check_every_days"].get(frequency)
    if not days or not store.exists():
        return False
    last = store.last_check()
    ref = pd.Timestamp(last["as_of"]) if last else pd.Timestamp(store.meta()["created"])
    return (pd.Timestamp(today or date.today()) - ref).days >= days
