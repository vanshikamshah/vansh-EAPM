"""Records which steps of the 17-stage journey are complete, with their headline results.

Stored in session state AND data/journey.json, so the Decision & Checklist page still knows what
was done after the app restarts.
"""
from __future__ import annotations

import json
from datetime import datetime

from core import state
from core.config import ROOT

FILE = ROOT / "data" / "journey.json"


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def record(key: str, value: dict) -> None:
    """Save a step's summary (e.g. 'stress', 'backtest', 'risk')."""
    d = _load()
    d[key] = dict(value, _at=datetime.now().isoformat(timespec="minutes"), _demo=state.demo_mode())
    FILE.write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
    state.set(f"journey_{key}", d[key])


def get(key: str) -> dict | None:
    v = state.get(f"journey_{key}")
    return v if v is not None else _load().get(key)


def all_steps() -> dict:
    return _load()


def clear() -> None:
    if FILE.exists():
        FILE.unlink()
