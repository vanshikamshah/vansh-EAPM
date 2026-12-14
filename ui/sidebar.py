"""Sidebar: brand, data controls (demo toggle, broker connect), market status and FX."""
from __future__ import annotations

import streamlit as st

from core import state
from core.config import app_cfg, broker_secrets_present
from core.market_clock import is_market_open, market_status_text
from core.providers import angel
from core.providers.demo import snapshot_exists


def render() -> None:
    with st.sidebar.container(border=True):
        st.markdown("**Market data**")
        demo_default = state.demo_mode()
        demo = st.toggle("Demo data (offline)", value=demo_default,
                         help="Use the pre-built snapshot — works with no internet. "
                              "Ideal for the class presentation.",
                         disabled=not snapshot_exists())
        if demo != demo_default:
            state.set("demo_mode", demo)
            st.rerun()

        if not demo:
            if angel.is_connected():
                st.caption("🟢 " + angel.connection_text())
                if st.button("Disconnect broker", width="stretch"):
                    angel.logout()
                    st.rerun()
            else:
                s = angel.session()
                if s and s.get("expired"):
                    st.caption("🔑 Token expired — click Connect again")
                elif not broker_secrets_present():
                    st.caption("Broker keys not set — using delayed Yahoo prices. "
                               "See *Data & connections*.")
                if st.button("Connect to broker", type="primary", width="stretch",
                             disabled=not broker_secrets_present(),
                             help="Daily login to Angel One (read-only — no orders are ever placed)."):
                    with st.spinner("Logging in to Angel One…"):
                        ok, msg = angel.login()
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.cache_data.clear()
                        st.rerun()
        dot = "🟢" if is_market_open() else "⚪"
        st.caption(f"{dot} {market_status_text()}")
