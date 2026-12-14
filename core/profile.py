"""Investor profile (brief Phase A): questionnaire → risk score → risk profile, plus IPS fields.

The profile is stored in session state and saved to data/profile.json so it survives restarts.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime

from core.config import ROOT, load_yaml
from core.themes import themes

PROFILE_FILE = ROOT / "data" / "profile.json"

COUNTRIES = ["United Arab Emirates", "Saudi Arabia", "Qatar", "Kuwait", "Oman", "Bahrain"]
OBJECTIVES = {
    "growth": ("Growth", "Grow my money over time; I can accept ups and downs."),
    "income": ("Income", "Regular dividends matter more than fast growth."),
    "preservation": ("Capital preservation", "Protecting what I have comes first."),
    "balanced": ("Balanced", "A mix of growth and stability."),
}
HORIZONS = {"<1": "Under 1 year", "1-3": "1–3 years", "3-5": "3–5 years", "5+": "5+ years"}
FREQUENCIES = ["Manual", "Weekly", "Monthly", "Quarterly"]

# (key, question, [(answer, points)]) — points 0..4; total rescaled to 0–100
QUESTIONS = [
    ("fall", "If your portfolio fell 20% in a month, what would you do?",
     [("Sell everything to stop the losses", 0), ("Sell some to reduce risk", 1),
      ("Hold and wait", 3), ("Buy more while prices are low", 4)]),
    ("income", "How stable is your income in the Gulf?",
     [("Uncertain / contract may end soon", 0), ("Somewhat stable", 2), ("Very stable, long-term role", 4)]),
    ("dependants", "How many people depend on your income?",
     [("Three or more", 0), ("One or two", 2), ("None", 4)]),
    ("experience", "How much experience do you have with shares?",
     [("None", 0), ("Some — mutual funds or a few shares", 2), ("Several years of direct investing", 4)]),
    ("liquidity", "Could you need this money at short notice?",
     [("Very likely", 0), ("Possibly, for part of it", 2), ("Unlikely — it's long-term money", 4)]),
    ("loss", "What is the largest one-year fall you could live with?",
     [("Under 10%", 0), ("10–20%", 1), ("20–35%", 3), ("More than 35%", 4)]),
    ("share", "What share of your total savings is this investment?",
     [("More than half", 0), ("A quarter to a half", 2), ("Less than a quarter", 4)]),
    ("goal", "Which statement fits you best?",
     [("I want to avoid losses, even if returns are low", 0),
      ("I want steady returns with modest risk", 2),
      ("I want high long-term returns and accept big swings", 4)]),
]
LOSS_TOLERANCE = {"Under 10%": 0.10, "10–20%": 0.20, "20–35%": 0.35, "More than 35%": 0.50}

# benchmark suggestions by theme (falls back to the theme's own benchmark)
_BENCH_NAME = None


def score_answers(answers: dict[str, str]) -> int:
    """Risk score 0–100 = (points earned / max points) × 100."""
    earned, maximum = 0, 0
    for key, _, opts in QUESTIONS:
        pts = dict(opts)
        maximum += max(pts.values())
        earned += pts.get(answers.get(key, ""), 0)
    return round(100 * earned / maximum) if maximum else 0


def profile_from_score(score: int) -> str:
    for name, (lo, hi) in load_yaml("portfolio")["risk_bands"].items():
        if lo <= score < hi:
            return name
    return "Moderate"


def default_constraints(risk_profile: str) -> dict:
    d = load_yaml("portfolio")["defaults"]
    return {"min_stocks": d["min_stocks"], "max_stocks": d["max_stocks"], "max_weight": d["max_weight"],
            "min_weight": d["min_weight"], "max_sector_weight": d["max_sector_weight"],
            "max_smallcap": d["max_smallcap"][risk_profile]}


def suggested_benchmark(theme_key: str) -> str:
    return themes()[theme_key].get("benchmark", "^NSEI")


@dataclass
class InvestorProfile:
    name: str = ""
    country: str = "United Arab Emirates"
    account_type: str = "NRE"                 # NRE (repatriable) / NRO (non-repatriable)
    amount_aed: float = 100000.0
    monthly_topup_aed: float = 0.0
    goal_currency: str = "AED"                # currency the goal is measured in → default display currency
    objective: str = "growth"
    horizon: str = "3-5"
    answers: dict = field(default_factory=dict)
    risk_score: int = 50
    computed_profile: str = "Moderate"
    risk_profile: str = "Moderate"            # may differ from computed if overridden
    override_reason: str = ""
    liquidity_aed: float = 0.0
    liquidity_when: str = "Not expected"
    theme: str = "core_large_cap"
    constraints: dict = field(default_factory=lambda: default_constraints("Moderate"))
    exclude_symbols: list = field(default_factory=list)
    exclude_industries: list = field(default_factory=list)
    benchmark: str = "^NSEI"
    monitoring: str = "Weekly"
    approval_mode: str = "propose"            # "propose" (I approve) / "auto" (paper only)
    created: str = field(default_factory=lambda: datetime.now().isoformat(timespec="minutes"))

    @property
    def overridden(self) -> bool:
        return self.risk_profile != self.computed_profile

    @property
    def loss_tolerance(self) -> float | None:
        return LOSS_TOLERANCE.get(self.answers.get("loss", ""))

    def to_state(self) -> dict:
        """Flat dict used by other pages (screen settings etc.)."""
        d = asdict(self)
        d["exclude_symbols"] = tuple(self.exclude_symbols)
        d["exclude_industries"] = tuple(self.exclude_industries)
        return d


def save(p: InvestorProfile) -> None:
    PROFILE_FILE.write_text(json.dumps(asdict(p), indent=2, ensure_ascii=False), encoding="utf-8")


def load() -> InvestorProfile | None:
    try:
        d = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
        known = {k: v for k, v in d.items() if k in InvestorProfile.__dataclass_fields__}
        return InvestorProfile(**known)
    except Exception:
        return None
