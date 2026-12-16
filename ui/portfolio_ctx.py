"""Shared 'current portfolio' context for Customise and Risk & Validation.

Loads the saved plan, the funnel result it came from, and optimiser inputs (μ, Σ, returns, betas)
for every candidate stock: the shortlist plus anything the investor added by hand.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core import optimise as O
from core import state
from core.config import app_cfg
from core import strategy as STR
from core.profile import default_constraints  # noqa: F401
from core.themes import themes
from ui import live
from ui import screening_ui as sui


@st.cache_data(ttl=3600, show_spinner=False)
def _inputs(symbols: tuple, bench: str, meta: pd.DataFrame, rf: float, demo: bool, as_of: str):
    from core.data import get_history

    h = get_history(list(symbols) + [bench])
    have = [s for s in symbols if s in h.close.columns]
    inp = O.build_inputs(h.close[have], h.close[bench], meta["industry"], meta["cap_bucket"],
                         meta["market_cap"], meta["composite"], rf)
    medvol = h.volume.reindex(columns=have).tail(126).median()
    return inp, medvol


def _meta(symbols: list[str], res) -> pd.DataFrame:
    uni = res.universe.set_index("symbol")
    m = pd.DataFrame(index=pd.Index(symbols, name="symbol"))
    m["industry"] = uni["industry"].reindex(symbols)
    m["cap_bucket"] = uni["cap_bucket"].reindex(symbols)
    m["name"] = uni["name"].reindex(symbols)
    mc = res.fundamentals["market_cap"] if "market_cap" in res.fundamentals else pd.Series(dtype=float)
    m["market_cap"] = pd.to_numeric(mc.reindex(symbols), errors="coerce")
    comp = res.metrics["composite"] if "composite" in res.metrics else pd.Series(dtype=float)
    m["composite"] = pd.to_numeric(comp.reindex(symbols), errors="coerce").fillna(0)
    return m


def load(extra: list[str] | None = None) -> dict | None:
    """Returns a dict with plan, funnel result, inputs, meta, constraints, profile; or None if no plan."""
    plan = state.get("portfolio_plan")
    if not plan:
        return None
    prof = state.get("investor_profile") or {}
    risk = plan.get("risk_profile") or prof.get("risk_profile", "Moderate")
    res = sui.latest()
    if res is None:
        s = sui.current_settings()
        res = sui.cached(s, "all") or sui.run(s, "all")
        state.set("funnel_result", res)
    holdings = list(plan["weights"])
    symbols = list(dict.fromkeys(res.shortlist["symbol"].tolist() + holdings + list(extra or [])))
    meta = _meta(symbols, res)
    rf = app_cfg()["risk_free"]["rate"]
    bench = plan.get("benchmark") or res.benchmark
    inp, medvol = _inputs(tuple(symbols), bench, meta, rf, state.demo_mode(), res.as_of)
    cons = O.Constraints.from_dict(STR.constraints(risk, prof.get("constraints")))
    fx = live.fx_history(date.today() - timedelta(days=int(365.25 * 6)))
    return {"plan": plan, "res": res, "inp": inp, "meta": meta, "medvol": medvol, "cons": cons,
            "risk": risk, "theme_key": plan.get("theme", res.settings.theme),
            "theme": themes()[plan.get("theme", res.settings.theme)], "rf": rf, "bench": bench, "fx": fx,
            "amount": float(plan.get("amount_aed") or prof.get("amount_aed") or 100000.0)}


def current_weights(ctx: dict) -> pd.Series:
    """Customised weights if the investor has changed anything, else the plan's."""
    c = state.get("custom")
    w = c["weights"] if c else ctx["plan"]["weights"]
    return pd.Series(w, dtype=float)


def need_plan() -> None:
    st.info("Build a portfolio first — then you can customise it and validate its risk here.", icon="🧱")
    if st.button("Go to Build Portfolio →", type="primary"):
        st.switch_page("pages/build.py")
