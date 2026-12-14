"""Shared screening state for pages: current settings and the latest funnel result."""
from __future__ import annotations

import streamlit as st

from core import state
from core.screening import FunnelResult, ScreenSettings

_RESULTS: dict[tuple, FunnelResult] = {}   # process-wide memo (results are not user-specific)

PROFILES = ["Conservative", "Moderate", "Aggressive"]
HORIZONS = {"<1": "Under 1 year", "1-3": "1–3 years", "3-5": "3–5 years", "5+": "5+ years"}


def current_settings() -> ScreenSettings:
    """Settings from the investor profile (Phase 3) if present, else the page's own choices."""
    p = state.get("investor_profile") or {}
    s = state.get("screen_settings")
    if s:
        return s
    return ScreenSettings(profile=p.get("risk_profile", "Moderate"), theme=p.get("theme", "all_market"),
                          horizon=p.get("horizon", "3-5"),
                          exclude_symbols=tuple(p.get("exclude_symbols", ())),
                          exclude_industries=tuple(p.get("exclude_industries", ())))


def key(s: ScreenSettings, scope: str) -> tuple:
    from core.data import cache_info

    return (s.profile, s.theme, s.horizon, s.exclude_symbols, s.exclude_industries, scope,
            state.demo_mode(), str(cache_info().get("last")))


def cached(s: ScreenSettings, scope: str) -> FunnelResult | None:
    return _RESULTS.get(key(s, scope))


def run(s: ScreenSettings, scope: str) -> FunnelResult:
    from core import pipeline

    bar = st.progress(0.0, text="Starting the scan…")

    def prog(f: float, msg: str) -> None:
        bar.progress(min(max(f, 0.0), 1.0), text=msg)

    res = pipeline.run(s, scope, prog)
    bar.empty()
    _RESULTS[key(s, scope)] = res
    return res


def latest() -> FunnelResult | None:
    return state.get("funnel_result")
