"""News & sentiment: headline scoring, red flags, the 0–100 news score and its tilt in the funnel (offline)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import news as N  # noqa: E402
from core import sentiment as S  # noqa: E402
from core.screening import ScreenSettings, run_funnel  # noqa: E402
from tests.test_screening import fake_fund, market  # noqa: E402,F401

NOW = pd.Timestamp("2026-12-16 12:00", tz="UTC")


def test_headline_tone():
    assert S.label(S.score("Reliance shares soar 5% after strong Q3 profit beat")) == "Positive"
    assert S.label(S.score("Infosys slumps as revenue guidance cut")) == "Negative"
    assert S.label(S.score("HDFC Bank Q3 results today: what to expect")) == "Neutral"
    assert -1 <= S.score("Crash! Fraud! Default! Plunge!") <= 1


def test_word_list_is_finance_aware():
    assert S.lm_score("mission statement window") == 0          # "miss", "win" are not prefixes of these
    assert S.lm_score("company reports impairment and writedown") < 0
    assert S.lm_score("not a loss") > 0                         # negation flips


def test_red_flags():
    assert S.red_flag("SEBI bans promoters of ABC Ltd") == "Regulator action"
    assert S.red_flag("Auditor resigns from XYZ citing concerns") == "Auditor or top-management exit"
    assert S.red_flag("Company defaulted on NCD interest payment") == "Default / debt stress"
    assert S.red_flag("Members report missed payments after the switch to TCS") is None
    assert S.red_flag("Customers fear card fraud after app glitch") is None   # not corporate fraud
    assert S.red_flag("Q3 profit rises 12%") is None


def _df(tones, ages):
    return pd.DataFrame({"title": [f"h{i}" for i in range(len(tones))], "sentiment": tones,
                         "label": [S.label(t) for t in tones],
                         "published": [NOW - pd.Timedelta(days=a) for a in ages], "red_flag": None,
                         "source": "x", "url": "", "provider": "t"})


def test_news_score_recency_and_shrinkage():
    empty = N.summarise(pd.DataFrame(columns=N.COLS), now=NOW)
    assert empty["news_score"] == 50 and empty["n"] == 0
    few = N.summarise(_df([0.8], [0]), now=NOW)
    many = N.summarise(_df([0.8] * 20, [0] * 20), now=NOW)
    assert 50 < few["news_score"] < many["news_score"]          # 1 article is weak evidence
    assert np.isclose(few["score"], 0.8 * 1 / 6)                # shrink n/(n+5)
    # a fresh positive story outweighs an old negative one
    mixed = N.summarise(_df([0.6, -0.6], [0, 20]), now=NOW)
    assert mixed["raw"] > 0
    old = N.summarise(_df([0.9], [45]), now=NOW)                # outside the 30-day window
    assert old["n"] == 0


def test_funnel_news_tilt_and_red_flag(market):
    uni, close, vol, bench = market
    s = ScreenSettings(profile="Moderate", shortlist_size=5, max_per_industry=3)
    base = run_funnel(uni, close, vol, bench, s, fake_fund)
    top = base.shortlist["symbol"].iloc[0]

    def news_fn(symbols, names):
        return pd.DataFrame({"news_score": [0.0 if x == top else 50.0 for x in symbols],
                             "news_n": 20, "news_label": "Neutral",
                             "news_red": ["Regulator action" if x == top else "" for x in symbols],
                             "news_red_title": "SEBI bans promoters"}, index=pd.Index(symbols, name="symbol"))

    res = run_funnel(uni, close, vol, bench, s, fake_fund, news_fn=news_fn)
    c0 = base.metrics["composite"][top]
    c1 = res.metrics["composite"][top]
    assert np.isclose(c1, 0.9 * c0 + 0.1 * 0 - 3)               # 10% tilt to a 0 news score, −3 red flag
    lg = res.log[(res.log["symbol"] == top) & (res.log["stage"] == 9)]
    assert lg["reason"].str.contains("News red flag").any()
    assert "news_score" in res.shortlist.columns
    assert res.shortlist["composite"].is_monotonic_decreasing
