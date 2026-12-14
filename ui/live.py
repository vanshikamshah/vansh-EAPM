"""Streamlit-cached access to market data, so pages stay fast and respect rate limits.

The cache keys include demo mode and broker-connection state, so toggling either
refreshes data immediately. The data-status badge is updated on every call (cache hits too).
"""
from __future__ import annotations

import streamlit as st

from core import data, fx, state
from core.providers import angel


@st.cache_data(ttl=55, show_spinner=False)
def _quotes(symbols: tuple[str, ...], demo: bool, connected: bool):
    q = data.get_quotes(list(symbols))
    return q, state.data_status()


def quotes(symbols: list[str]):
    q, status = _quotes(tuple(sorted(set(symbols))), state.demo_mode(), angel.is_connected())
    if status:
        state.set("data_status", status)
    return q


@st.cache_data(ttl=3600, show_spinner=False)
def _history(symbols: tuple[str, ...], years: float, demo: bool):
    h = data.get_history(list(symbols), years=years)
    return h, state.data_status()


def history(symbols: list[str], years: float = 5):
    h, status = _history(tuple(sorted(set(symbols))), years, state.demo_mode())
    cur = state.data_status()
    if status and not (cur and cur["kind"] == "live"):  # don't downgrade a live badge
        state.set("data_status", status)
    return h


def fx_rate():
    return fx.live_rate()


@st.cache_data(ttl=3600, show_spinner=False)
def _fx_history(start, demo: bool):
    return fx.history(start)


def fx_history(start):
    return _fx_history(start, state.demo_mode())
