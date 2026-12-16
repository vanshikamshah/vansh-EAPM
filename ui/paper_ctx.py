"""Glue between the paper portfolio (SQLite) and the pages: live prices, check context, report card."""
from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core import notes, state
from core import optimise as O
from core import rebalance as RB
from core.config import app_cfg, load_yaml
from core.portfolio_store import Store
from core import strategy as STR
from core.profile import default_constraints  # noqa: F401
from ui import live
from ui.components import aed, chip


def store() -> Store:
    return Store()


def settings(st_: Store) -> dict:
    m = st_.meta()
    prof = state.get("investor_profile") or {}
    risk = m.get("risk_profile") or prof.get("risk_profile", "Moderate")
    return {"risk": risk, "theme": m.get("theme") or prof.get("theme", "all_market"),
            "horizon": prof.get("horizon", "3-5"), "method": m.get("method") or O.recommended(risk),
            "bench": m.get("benchmark", "^NSEI"), "frequency": m.get("frequency") or prof.get("monitoring", "Weekly"),
            "approval": m.get("approval_mode") or prof.get("approval_mode", "propose"),
            "cons": O.Constraints.from_dict(STR.constraints(risk, prof.get("constraints"))),
            "locked": m.get("locked", []), "excluded": m.get("excluded", [])}


def prices_now(symbols: list[str]) -> pd.Series:
    q = live.quotes(symbols)
    return pd.Series({s: q[s].ltp for s in symbols if s in q})


def _notes_dates() -> dict:
    import json

    try:
        d = json.loads(notes._FILE.read_text(encoding="utf-8"))
        return {k: v.get("updated") for k, v in d.items() if v.get("updated")}
    except Exception:
        return {}


def check_context(st_: Store) -> RB.CheckContext:
    """Everything a live check needs: today's prices & FX, history, universe, the investor's rules."""
    from core.universe import build_universe
    from ui import screening_ui as sui

    s = settings(st_)
    held = list(st_.positions().index)
    uni = build_universe().set_index("symbol")
    res = sui.latest()
    shortlist = list(res.shortlist["symbol"]) if res is not None else []
    syms = list(dict.fromkeys(held + shortlist))
    h = live.history(syms + [s["bench"]], years=4)
    prices = prices_now(held + shortlist)
    fx = live.fx_rate().inr_per_aed
    meta = uni.reindex(h.close.columns.intersection(uni.index))[["name", "industry", "cap_bucket", "nri_restricted"]]
    horizon_years = load_yaml("scenarios")["monte_carlo"]["horizon_years"].get(s["horizon"], 5)
    created = pd.Timestamp(st_.meta().get("created", date.today()))
    return RB.CheckContext(as_of=date.today(), prices=prices, fx=fx, close=h.close, bench=s["bench"], meta=meta,
                           profile=s["risk"], theme=s["theme"], horizon=s["horizon"], cons=s["cons"], method=s["method"],
                           locked=s["locked"], excluded=s["excluded"], rf=app_cfg()["risk_free"]["rate"],
                           remaining_years=max(horizon_years - (pd.Timestamp.today() - created).days / 365.25, 0.25),
                           candidates=lambda: shortlist, notes_updated=_notes_dates(),
                           fundamentals=_fundamentals(held))


def _fundamentals(held: list[str]):
    from core.fundamentals import get_fundamentals

    try:
        return get_fundamentals(held)          # cached daily; demo mode reads the snapshot
    except Exception:
        return None


def run_live_check(st_: Store, kind: str = "manual") -> dict:
    ctx = check_context(st_)
    rep = RB.run_check(st_, ctx, kind)
    if rep["trades"] and settings(st_)["approval"] == "auto":
        RB.apply_check(st_, rep["check_id"], ctx.prices, ctx.fx, date.today(), auto=True)
        rep["auto_applied"] = True
    return rep


def start_portfolio(plan: dict) -> pd.DataFrame:
    """Fund the paper portfolio from the saved plan at today's prices and AED/INR rate."""
    from core import paper
    from core.simulate import baseline
    from core.universe import build_universe

    prof = state.get("investor_profile") or {}
    w = pd.Series(plan["weights"], dtype=float)
    px = prices_now(list(w.index))
    w = w[w.index.isin(px.index)]
    fx = live.fx_rate().inr_per_aed
    uni = build_universe().set_index("symbol")
    smalls = {s for s in w.index if s in uni.index and uni.at[s, "cap_bucket"] == "Small"}
    st_ = store()
    table = paper.fund(st_, date.today(), float(plan.get("amount_aed") or prof.get("amount_aed") or 100000), fx,
                       w / w.sum(), px, smalls,
                       {"benchmark": plan.get("benchmark", "^NSEI"), "method": plan.get("method"),
                        "risk_profile": plan.get("risk_profile"), "theme": plan.get("theme"),
                        "frequency": prof.get("monitoring", "Weekly"), "approval_mode": prof.get("approval_mode", "propose"),
                        "locked": plan.get("locked", []), "excluded": plan.get("excluded", []),
                        "bench_start": float(prices_now([plan.get("benchmark", "^NSEI")]).iloc[0])
                        if plan.get("benchmark") else None, "fx_start": fx})
    bench = plan.get("benchmark", "^NSEI")
    h = live.history(list(w.index) + [bench], years=3)
    st_.set_meta(**baseline(h.close, w, h.close[bench] if bench in h.close else None),
                 expected_return=plan.get("exp_return"))
    return table


def auto_check_if_due() -> None:
    """Called once per session from app.py: runs the scheduled check if one is due."""
    if state.get("_auto_check_done") or state.demo_mode():
        return
    state.set("_auto_check_done", True)
    try:
        st_ = store()
        if st_.exists() and RB.is_due(st_, settings(st_)["frequency"]):
            with st.spinner("Your scheduled portfolio check is due — running it now…"):
                rep = run_live_check(st_, "scheduled")
            state.set("auto_check_report", rep)
    except Exception as e:  # never block the app
        state.set("auto_check_error", str(e))


def render_report(rep: dict, title: str = "This week's report") -> None:
    """The plain-English check card — amounts in the display currency at the CHECK DATE's exchange rate."""
    from core import currency as C

    fx = rep.get("fx") or C.live_fx()
    L = lambda s: C.localise(s, fx)                         # noqa: E731
    dec = "proceed" if not rep["trades"] else ("reduce" if any(t.get("mandatory") for t in rep["trades"]) else "investigate")
    chg = rep.get("change_aed")
    chg_txt = "" if chg is None else (f' · {"▲" if chg >= 0 else "▼"} {aed(abs(chg), 0, fx=fx)} '
                                      f'({rep["change_pct"]:+.1%}) since the last check')
    al = "".join(f'<div style="margin:.25rem 0">{chip(d)} {html.escape(L(m))}</div>' for d, m in rep["alerts"]) \
        or '<div style="color:#5B6478">No alerts — every holding still passes its checkpoints and sits inside its band.</div>'
    de = "".join(f'<div style="margin:.25rem 0">⏳ {html.escape(L(x))}</div>' for x in rep.get("deferred", []))
    st.markdown(
        f'<div class="card kpi" style="margin:.6rem 0"><div class="eyebrow">{title} · {rep["as_of"]}</div>'
        f'<div style="font-size:1.05rem;font-weight:700;margin:.2rem 0 .5rem">{chip(dec, "Trade proposed" if rep["trades"] else "No trade")} '
        f'{html.escape(L(rep["decision_text"]))}</div>'
        f'<div style="color:#5B6478;font-size:.9rem">Portfolio value {aed(rep["value_aed"], 0, fx=fx)}{chg_txt}</div>'
        f'<div style="margin-top:.7rem"><b>What we found</b>{al}{de}</div></div>', unsafe_allow_html=True)
    if rep["trades"]:
        t = pd.DataFrame(rep["trades"])
        div = 1.0 if C.is_inr() else fx
        t["price_v"] = t["price_inr"] / div
        t["value_v"] = t["value_inr"] / div
        t["cost_v"] = t["cost_inr"] / div
        t["tds_v"] = t["tax_inr"] / div
        cc, mf = C.code(), C.col_fmt(0)
        st.dataframe(t[["side", "symbol", "shares", "price_v", "value_v", "cost_v", "tds_v", "reason"]],
                     hide_index=True, width="stretch", column_config={
                         "side": "Side", "symbol": "Stock", "shares": st.column_config.NumberColumn("Shares", format="%d"),
                         "price_v": st.column_config.NumberColumn(f"Price ({cc})", format=C.col_fmt(2)),
                         "value_v": st.column_config.NumberColumn(f"Value ({cc})", format=mf),
                         "cost_v": st.column_config.NumberColumn(f"Costs ({cc})", format=mf),
                         "tds_v": st.column_config.NumberColumn(f"TDS ({cc})", format=mf),
                         "reason": st.column_config.TextColumn("Why", width="large")})
        st.caption(f"Expected benefit {aed(rep['benefit_aed'], 0, fx=fx)} − costs {aed(rep['cost_aed'], 0, fx=fx)} − TDS "
                   f"{aed(rep['tax_aed'], 0, fx=fx)} = net {aed(rep['net_aed'], 0, fx=fx)} · turnover {rep['turnover']:.1%}")
    if rep.get("stale_notes"):
        st.caption("📝 Investment-thesis check: review your notes (checkpoints 32–33) for "
                   + ", ".join(rep["stale_notes"][:8]) + ("…" if len(rep["stale_notes"]) > 8 else "")
                   + " on the Stock Scorecards page.")
