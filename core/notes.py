"""Qualitative notes per stock — checkpoints 32 (competitive position) and 33 (future catalysts).

Stored locally in data/notes.json so the group can write and keep them.
"""
from __future__ import annotations

import json
from datetime import datetime

from core.config import ROOT

_FILE = ROOT / "data" / "notes.json"


def _load() -> dict:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def get(symbol: str) -> dict:
    return _load().get(symbol, {"competitive_position": "", "catalysts": "", "updated": None})


def save(symbol: str, competitive_position: str, catalysts: str) -> None:
    d = _load()
    d[symbol] = {"competitive_position": competitive_position.strip(), "catalysts": catalysts.strip(),
                 "updated": datetime.now().isoformat(timespec="minutes")}
    _FILE.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


def has_notes(symbol: str) -> bool:
    n = get(symbol)
    return bool(n.get("competitive_position") or n.get("catalysts"))
