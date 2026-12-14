"""Persist the investor's chosen plan (JSON) and the override log (SQLite, with the paper portfolio).

The plan is the hand-off between Build/Customise and the paper portfolio; overrides are part of the
portfolio history, so they live in data/portfolio.sqlite (table `overrides`).
"""
from __future__ import annotations

import json
from datetime import datetime

from core.config import ROOT

PLAN_FILE = ROOT / "data" / "plan.json"
LEGACY_LOG = ROOT / "data" / "overrides.json"


def save_plan(plan: dict) -> None:
    PLAN_FILE.write_text(json.dumps(plan, indent=2, default=str), encoding="utf-8")


def load_plan() -> dict | None:
    try:
        return json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _store():
    from core.portfolio_store import Store

    s = Store()
    if LEGACY_LOG.exists():                  # one-off migration of the old JSON log
        try:
            for e in json.loads(LEGACY_LOG.read_text(encoding="utf-8")):
                s.log_override(e["action"], e.get("symbol", ""), e.get("detail", ""), e.get("reason", ""),
                               e.get("theme_ok", True))
            LEGACY_LOG.unlink()
        except Exception:
            pass
    return s


def load_log() -> list[dict]:
    df = _store().overrides()
    if df.empty:
        return []
    df["theme_ok"] = df["theme_ok"].astype(bool)
    return df.drop(columns=["id"]).to_dict("records")


def log_override(action: str, symbol: str, detail: str, reason: str = "", theme_ok: bool = True) -> dict:
    """Append one investor override (timestamped) to the portfolio database."""
    _store().log_override(action, symbol, detail, reason.strip(), theme_ok)
    return {"time": datetime.now().isoformat(timespec="seconds"), "action": action, "symbol": symbol,
            "detail": detail, "reason": reason, "theme_ok": theme_ok}
