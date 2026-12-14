"""Theme guardrails (Stage 4 business rules, Stage 8 factor / Shariah financial rules).

Theme definitions live in config/themes.yaml. Each check returns (decision, reason) pairs.
"""
from __future__ import annotations

import math

from core.config import load_yaml

ALL = "all_market"


def themes() -> dict:
    t = dict(load_yaml("themes")["themes"])
    t[ALL] = {"label": "Whole market (no theme)", "blurb": "Every eligible NSE stock.",
              "cap_buckets": ["Large", "Mid", "Small"], "benchmark": "^CRSLDX", "prefer": []}
    return t


def theme_labels() -> dict[str, str]:
    return {k: v["label"] for k, v in themes().items()}


def business_check(name: str, industry: str, cap_bucket: str, theme: dict) -> tuple[str, str]:
    """Stage 4: sector/industry, cap bucket and keyword rules."""
    if cap_bucket not in theme.get("cap_buckets", ["Large", "Mid", "Small"]):
        return "reject", f"{cap_bucket}-cap — theme allows {', '.join(theme['cap_buckets'])} only"
    inc = theme.get("industries_include")
    text = f"{name} {industry}".lower()
    if inc:
        if industry == "Unclassified":
            return "reject", "Industry not classified by NSE — can't confirm theme fit"
        if industry not in inc:
            kw = theme.get("keywords_any")
            if not (kw and any(k in text for k in kw)):
                return "reject", f"{industry} is outside the theme"
    kw_any = theme.get("keywords_any")
    if kw_any and industry in theme.get("keywords_required_for", []) \
            and not any(k in f" {name.lower()}" for k in kw_any):  # company name only
        return "reject", f"{industry} stock without a link to the theme (name/industry keywords)"
    if industry in theme.get("industries_exclude", []):
        return "reject", f"{industry} excluded by theme rules"
    for k in theme.get("keywords_exclude", []):
        if k in text:
            return "reject", f"Business activity not permitted by theme ('{k}')"
    return "proceed", "Fits the theme"


def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def factor_checks(f: dict, theme: dict, industry_median_pe: float | None, industry_median_pb: float | None
                  ) -> list[tuple[str, str]]:
    """Stage 8 theme factor rules and Shariah financial screens on a fundamentals row."""
    out = []
    rules = theme.get("factor_rules", {})
    checks = {
        "min_roe": ("roe", lambda v, t: v >= t, "ROE {v:.0%} below theme minimum {t:.0%}"),
        "max_debt_to_equity": ("debt_to_equity", lambda v, t: v <= t, "Debt/equity {v:.2f}× above theme limit {t:.2f}×"),
        "min_cash_conversion": ("cash_conversion", lambda v, t: v >= t, "Cash conversion {v:.2f}× below {t:.2f}×"),
        "min_dividend_yield": ("dividend_yield", lambda v, t: v >= t, "Dividend yield {v:.1%} below {t:.1%}"),
        "max_payout_ratio": ("payout_ratio", lambda v, t: v <= t, "Payout {v:.0%} looks unsustainable (> {t:.0%})"),
        "min_revenue_growth": ("revenue_growth", lambda v, t: v >= t, "Revenue growth {v:.0%} below {t:.0%}"),
        "min_earnings_growth": ("earnings_growth", lambda v, t: v >= t, "Earnings growth {v:.0%} below {t:.0%}"),
    }
    for rule, t in rules.items():
        if rule in checks:
            key, ok, msg = checks[rule]
            v = f.get(key)
            if _nan(v):
                out.append(("investigate", f"Theme rule '{rule}' can't be checked — data missing"))
            elif not ok(v, t):
                out.append(("reject", msg.format(v=v, t=t)))
        elif rule == "max_pe_vs_sector" and not _nan(f.get("pe")) and industry_median_pe:
            if f["pe"] <= 0 or f["pe"] > t * industry_median_pe:
                out.append(("reject", f"P/E {f['pe']:.1f} not below sector median {industry_median_pe:.1f}"))
        elif rule == "max_pb_vs_sector" and not _nan(f.get("pb")) and industry_median_pb:
            if f["pb"] > t * industry_median_pb:
                out.append(("reject", f"P/B {f['pb']:.1f} not below sector median {industry_median_pb:.1f}"))
    fs = theme.get("financial_screens")
    if fs:
        mcap = f.get("market_cap")
        if _nan(mcap) or not mcap:
            out.append(("investigate", "Shariah ratios can't be checked — market cap missing"))
        else:
            for key, lim, name in [("total_debt", fs["max_debt_to_mcap"], "Debt"),
                                   ("cash_and_investments", fs["max_cash_and_interest_securities_to_mcap"],
                                    "Cash + interest-bearing securities"),
                                   ("receivables", fs["max_receivables_to_mcap"], "Receivables")]:
                v = f.get(key)
                if _nan(v):
                    out.append(("investigate", f"Shariah screen: {name.lower()} data missing"))
                elif v / mcap >= lim:
                    out.append(("reject", f"Shariah screen: {name} / market cap {v / mcap:.0%} ≥ {lim:.0%}"))
    return out
