"""Per-user state that works both inside Streamlit (st.session_state) and in plain scripts.

Also records which data source last answered, for the status badge on every page.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

_SCRIPT_STATE: dict[str, Any] = {}


def _in_streamlit() -> bool:
    try:
        from streamlit.runtime import exists

        return exists()
    except Exception:
        return False


def store() -> Any:
    """Dict-like state: st.session_state in the app, a module dict in scripts/tests."""
    if _in_streamlit():
        import streamlit as st

        return st.session_state
    return _SCRIPT_STATE


def get(key: str, default: Any = None) -> Any:
    s = store()
    return s[key] if key in s else default


def set(key: str, value: Any) -> None:  # noqa: A001 - simple API
    store()[key] = value


# ── data status for the badge ────────────────────────────────────────────────
# kind: "live" (broker), "delayed" (yfinance), "demo" (snapshot)
LABELS = {"live": "Live", "delayed": "Delayed (yfinance)", "demo": "Demo data"}


def record_source(kind: str, detail: str = "", at: datetime | None = None) -> None:
    from core.market_clock import now_ist

    set("data_status", {"kind": kind, "label": LABELS.get(kind, kind), "detail": detail,
                        "updated": at or now_ist()})


def data_status() -> dict | None:
    return get("data_status")


def demo_mode() -> bool:
    """Demo (offline snapshot) mode. Default comes from config/app.yaml, or the DEMO_MODE secret
    (set DEMO_MODE = "true" in Streamlit Cloud secrets so the deployed app opens in demo mode)."""
    from core.config import app_cfg, get_secret

    default = app_cfg()["app"]["demo_mode_default"] or str(get_secret("DEMO_MODE") or "").lower() in ("1", "true", "yes")
    return bool(get("demo_mode", default))
