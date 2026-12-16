"""Headline sentiment — a finance word list blended with VADER, plus red-flag detection.

How a headline is scored (−1 = very negative … +1 = very positive):

1. **VADER** (Hutto & Gilbert, 2014) — a rule-based model built for short texts. It understands
   intensifiers ("sharply"), negation ("not") and "but" clauses. Its general-English word list is
   extended with market verbs such as *soars*, *slumps*, *upgrade* and *misses*.
2. **Finance word list** in the spirit of Loughran & McDonald (2011): words that are negative *in
   finance* (liability, impairment, probe, default) but neutral in everyday English, and vice versa
   ("tax", "cost", "crude" are NOT negative here).
3. Score = 0.5 × VADER + 0.5 × word-list score. A label is given only beyond ±0.15 (otherwise neutral).

**Red flags** are serious events that a score average could hide: fraud, regulator action, default,
auditor or top-management exits, promoter pledges, plant shutdowns. They are matched by pattern and
reported separately; one recent red flag puts a 🟡 *investigate* flag on the stock.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

POS_LABEL, NEG_LABEL = 0.15, -0.15

# market verbs and finance words added to VADER's lexicon (VADER scale: −4 … +4)
FIN_LEX = {
    # positive
    "soar": 2.6, "soars": 2.6, "soared": 2.6, "surge": 2.4, "surges": 2.4, "surged": 2.4, "jump": 1.8,
    "jumps": 1.8, "jumped": 1.8, "rally": 2.0, "rallies": 2.0, "rallied": 2.0, "climb": 1.4, "climbs": 1.4,
    "gain": 1.5, "gains": 1.5, "rise": 1.2, "rises": 1.2, "rose": 1.2, "zooms": 2.2, "skyrockets": 2.8,
    "beats": 2.0, "beat": 1.6, "outperform": 2.0, "outperforms": 2.0, "upgrade": 2.2, "upgrades": 2.2,
    "upgraded": 2.2, "bullish": 2.4, "buy": 1.2, "accumulate": 1.0, "record": 1.2, "high": 0.6,
    "profit": 1.4, "profits": 1.4, "growth": 1.4, "expands": 1.4, "expansion": 1.2, "wins": 1.8,
    "bags": 1.6, "secures": 1.6, "order": 0.6, "orders": 0.6, "dividend": 1.2, "bonus": 1.4,
    "buyback": 1.6, "approval": 1.4, "approves": 1.2, "robust": 1.8, "strong": 1.6, "upside": 1.6,
    "recovery": 1.4, "rebound": 1.6, "rebounds": 1.6, "multibagger": 2.0, "inflows": 1.2,
    # negative
    "plunge": -2.6, "plunges": -2.6, "plunged": -2.6, "slump": -2.4, "slumps": -2.4, "slumped": -2.4,
    "crash": -2.8, "crashes": -2.8, "tank": -2.4, "tanks": -2.4, "tumble": -2.2, "tumbles": -2.2,
    "sink": -2.0, "sinks": -2.0, "slide": -1.8, "slides": -1.8, "fall": -1.4, "falls": -1.4, "fell": -1.4,
    "drop": -1.4, "drops": -1.4, "dropped": -1.4, "decline": -1.4, "declines": -1.4, "dip": -1.0,
    "dips": -1.0, "slips": -1.2, "slip": -1.2, "lower": -0.6, "misses": -2.0, "miss": -1.6,
    "downgrade": -2.2, "downgrades": -2.2, "downgraded": -2.2, "bearish": -2.4, "sell": -1.2,
    "underperform": -2.0, "loss": -1.8, "losses": -1.8, "weak": -1.6, "downside": -1.6, "probe": -2.2,
    "fraud": -3.2, "show-cause": -1.8, "dies": -1.8, "death": -1.8, "passes": -0.2, "bloodbath": -3.0, "scam": -3.2, "penalty": -2.0, "fine": -0.8, "fined": -2.0, "default": -2.8,
    "defaults": -2.8, "insolvency": -2.8, "bankruptcy": -3.0, "raid": -2.4, "raids": -2.4,
    "resigns": -1.8, "resignation": -1.8, "pledge": -1.2, "pledged": -1.4, "outflows": -1.4,
    "selloff": -2.2, "sell-off": -2.2, "volatile": -0.8, "concerns": -1.4, "warning": -1.8,
    "slowdown": -1.8, "headwinds": -1.6, "shutdown": -2.0, "strike": -1.4, "recall": -1.8,
}

# Loughran–McDonald-style word lists (finance meaning), stemmed by prefix
LM_POS = ("beat", "outperform", "upgrad", "record", "profit", "growth", "gain", "surg", "soar", "rall", "strong",
          "robust", "improv", "expan", "win", "secur", "approv", "dividend", "buyback", "bonus", "rebound",
          "recover", "boost", "bullish", "upside", "momentum", "accret", "exceed", "breakthrough", "inflow")
LM_NEG = ("loss", "declin", "fall", "fell", "drop", "plung", "slump", "crash", "tank", "tumbl", "sink", "slid",
          "miss", "downgrad", "weak", "probe", "fraud", "scam", "penalt", "fine", "default", "insolven",
          "bankrupt", "raid", "resign", "pledg", "impair", "writedown", "write-off", "litigat", "lawsuit",
          "investigat", "violat", "breach", "shortfall", "slowdown", "headwind", "warn", "concern", "bearish",
          "downside", "outflow", "selloff", "sell-off", "shutdown", "recall", "strike", "delay", "cut")
NEGATORS = {"not", "no", "never", "without", "fails", "failed", "despite"}

# (category, pattern) — case-insensitive, matched on title + summary
RED_FLAGS = [
    ("Fraud / governance", r"\b((alleged|accused of|charged with|probe into|allegations of|accounting|financial|"
                           r"corporate) fraud|fraud (case|charges?|allegations?|probe) (against|at|in)|siphon|"
                           r"forensic audit|accounting irregularit|financial irregularit|whistle-?blower|"
                           r"misappropriat|governance (lapse|concern|issue)|(\w+ )?scam (at|in|involving))"),
    ("Regulator action", r"\b(sebi (order|bans?|probe|penal|show[- ]cause|notice|action)|show[- ]cause|"
                         r"enforcement directorate|\bED\b (raid|probe|searches)|cbi (raid|probe|case)|"
                         r"income[- ]tax (raid|search)|gst evasion|tax evasion|banned from)"),
    ("Default / debt stress", r"\b(default(ed|s)? on|insolvency (proceeding|petition|resolution)|admitted (to|for) insolvency|"
                              r"nclt admits|cirp\b|bankrupt|rating downgrade|"
                              r"downgrade[sd]? by (icra|crisil|care|india ratings|moody|s&p|fitch)|"
                              r"debt restructur|missed (an? )?(interest|debt|loan|bond|coupon|ncd) (payment|repayment|obligation))"),
    ("Auditor or top-management exit", r"\b(auditor (resign|quit|exit)|(ceo|cfo|md|managing director|chairman|"
                                       r"independent director)s? (resign|quit|steps down|exit))"),
    ("Promoter pledge / selling", r"\b(pledge[sd]? (shares|stake|holding)|invok(e|ed|es|ing) pledge|pledged shares|"
                        r"promoters? (offload|dump)s?)"),
    ("Operations shutdown / accident", r"\b(plant (shut|closure|fire)|factory (fire|shut)|explosion|"
                                       r"production halt|usfda (warning letter|import alert)|product recall)"),
]
_RED = [(c, re.compile(p, re.I)) for c, p in RED_FLAGS]
_WORD = re.compile(r"[a-z][a-z\-']+")


@lru_cache(maxsize=1)
def _vader():
    try:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    except Exception:          # library missing → word list only
        return None
    a = SentimentIntensityAnalyzer()
    a.lexicon.update(FIN_LEX)
    return a


_SUFFIX = ("", "s", "es", "ed", "d", "e", "ing", "ped", "ping")


def _hit(word: str, stems: tuple[str, ...]) -> bool:
    """Stems of 5+ letters match as prefixes ("impair" → impairment); short stems only take simple
    endings, so "miss" does not match "mission" and "win" does not match "window"."""
    for s in stems:
        if len(s) >= 5:
            if word.startswith(s):
                return True
        elif any(word == s + x for x in _SUFFIX):
            return True
    return False


def lm_score(text: str) -> float:
    """Word-list score in −1…+1: (positive − negative) / √(number of words), squashed with tanh.
    A finance word right after a negator ("not", "fails") flips sign."""
    words = _WORD.findall((text or "").lower())
    if not words:
        return 0.0
    pos = neg = 0
    for i, w in enumerate(words):
        flip = i > 0 and words[i - 1] in NEGATORS
        if _hit(w, LM_POS):
            neg, pos = (neg + 1, pos) if flip else (neg, pos + 1)
        elif _hit(w, LM_NEG):
            pos, neg = (pos + 1, neg) if flip else (pos, neg + 1)
    return math.tanh(1.6 * (pos - neg) / math.sqrt(len(words)))


def score(text: str) -> float:
    """Blend of VADER (with the finance lexicon) and the finance word list, −1…+1."""
    t = (text or "").strip()
    if not t:
        return 0.0
    v = _vader()
    lm = lm_score(t)
    if v is None:
        return round(lm, 4)
    return round(0.5 * v.polarity_scores(t)["compound"] + 0.5 * lm, 4)


def label(s: float) -> str:
    return "Positive" if s >= POS_LABEL else "Negative" if s <= NEG_LABEL else "Neutral"


def red_flag(text: str) -> str | None:
    for cat, rx in _RED:
        if rx.search(text or ""):
            return cat
    return None


def engine() -> str:
    return "VADER + finance word list" if _vader() is not None else "Finance word list (VADER not installed)"
