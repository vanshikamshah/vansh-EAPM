"""Phase 7 tests: brief mapping completeness, macro signals, journey store."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import macro as MA  # noqa: E402
from core import methodology as MD  # noqa: E402


def test_every_checkpoint_1_to_106_is_mapped_once():
    nums = [c[0] for c in MD.CHECKPOINTS]
    assert nums == list(range(1, 107))
    assert all(c[4] in ("✅", "◐", "➖") for c in MD.CHECKPOINTS)
    assert [s[0] for s in MD.STAGES] == list(range(1, 18))
    md = MD.to_markdown()
    assert "| 106 |" in md and "| 17 |" in md


def test_macro_regime_and_verdict():
    idx = pd.bdate_range("2023-01-02", periods=400)
    up = pd.Series(np.linspace(100, 160, 400), index=idx)
    reg = MA.regime(up)
    assert reg["above_ma"] and reg["ret_12m"] > 0
    dec, label, _ = MA.verdict(reg, {"level": 11.0, "pctile": 0.2, "median": 13.0}, 0.01)
    assert label == "Supportive"
    down = pd.Series(np.linspace(160, 100, 400), index=idx)
    dec, label, _ = MA.verdict(MA.regime(down), {"level": 25.0, "pctile": 0.95, "median": 13.0}, 0.08)
    assert label == "Cautious"


def test_journey_roundtrip(tmp_path, monkeypatch):
    from core import journey

    monkeypatch.setattr(journey, "FILE", tmp_path / "j.json")
    journey.record("stress", {"worst_pct": -0.3})
    assert journey.all_steps()["stress"]["worst_pct"] == -0.3
