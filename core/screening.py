"""Screening funnel (brief Phases B–F): full NSE → shortlist of ~40, with traffic lights.

Every check returns a decision — proceed 🟢 / investigate 🟡 / reduce 🟠 / reject 🔴 — plus a
one-line reason. A stock leaves the funnel at the first stage where any check says reject;
🟡/🟠 flags travel with it and lower its composite score.

Threshold bands (config/thresholds.yaml): beyond the 'reject' level → reject; between the
'investigate' and 'reject' levels → investigate (better half) or reduce (worse half).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from core import metrics as M
from core.config import app_cfg, load_yaml
from core.metric_info import fmt, label
from core.themes import business_check, factor_checks, themes

STAGES = [
    (0, "Full NSE equity list", "—"),
    (1, "Data quality", "—"),
    (2, "Liquidity", "82"),
    (3, "NRI eligibility", "NRI rules"),
    (4, "Theme rules", "Phase A"),
    (5, "Return & risk", "1–14"),
    (6, "Distribution", "8–9"),
    (7, "Systematic risk", "15–23"),
    (8, "Fundamentals & valuation", "24–31"),
    (9, "Risk-adjusted ranking", "45–52"),
    (10, "Shortlist", "—"),
]
SEVERITY = {"proceed": 0, "investigate": 1, "reduce": 2, "reject": 3}
Flag = tuple[str, str]  # (decision, reason)


def worst(flags: list[Flag]) -> str:
    return max((f[0] for f in flags), key=SEVERITY.get, default="proceed")


def _nan(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


@dataclass
class ScreenSettings:
    profile: str = "Moderate"                 # Conservative / Moderate / Aggressive
    theme: str = "all_market"
    horizon: str = "3-5"                      # "<1", "1-3", "3-5", "5+"
    shortlist_size: int | None = None
    max_per_industry: int | None = None
    exclude_symbols: tuple[str, ...] = ()
    exclude_industries: tuple[str, ...] = ()
    rf: float | None = None

    def resolved(self) -> "ScreenSettings":
        th = load_yaml("thresholds")
        return ScreenSettings(self.profile, self.theme, self.horizon,
                              self.shortlist_size or th["shortlist"]["size"],
                              self.max_per_industry or th["shortlist"]["max_per_industry"],
                              tuple(self.exclude_symbols), tuple(self.exclude_industries),
                              app_cfg()["risk_free"]["rate"] if self.rf is None else self.rf)


# ── generic threshold rating ─────────────────────────────────────────────────

def rate(key: str, value: float, rule: dict, scale: float = 1.0) -> Flag | None:
    """Rate a value against {reject, investigate} bands. Direction is inferred:
    if reject < investigate, low values are bad (e.g. drawdown); otherwise high values are bad."""
    if _nan(value):
        return None
    rej, inv = rule["reject"] * scale, rule["investigate"] * scale
    lab, shown = label(key), fmt(key, value)
    low_bad = rej < inv
    beyond_rej = value <= rej if low_bad else value >= rej
    beyond_inv = value <= inv if low_bad else value >= inv
    if beyond_rej:
        return "reject", f"{lab} {shown} is past the limit of {fmt(key, rej)}"
    if beyond_inv:
        mid = (rej + inv) / 2
        worse_half = value <= mid if low_bad else value >= mid
        return ("reduce" if worse_half else "investigate"), f"{lab} {shown} is close to the limit ({fmt(key, rej)})"
    return "proceed", f"{lab} {shown} is within limits"


def _profile_rules(s: ScreenSettings) -> tuple[dict, float]:
    th = load_yaml("thresholds")
    return th["profiles"][s.profile], th["horizon_adjust"].get(s.horizon, 1.0)


# ── stage checks (reusable for single-stock scorecards) ──────────────────────

def check_return_risk(m: dict, s: ScreenSettings) -> list[Flag]:
    """Stage 5 (checkpoints 1–14)."""
    rules, h = _profile_rules(s)
    flags = [rate("max_drawdown", m["max_drawdown"], rules["max_drawdown"], h),
             rate("volatility", m["volatility"], rules["volatility"], h),
             rate("var_95_daily", m["var_95_daily"], rules["var_95_daily"]),
             rate("pct_positive_months", m["pct_positive_months"], rules["pct_positive_months"])]
    if not _nan(m.get("cagr")) and m["cagr"] < 0:
        flags.append(("investigate", f"Negative CAGR ({fmt('cagr', m['cagr'])}) over the period"))
    if _nan(m.get("recovery_days")) and m.get("max_drawdown", 0) < -0.3:
        flags.append(("investigate", "Still below its pre-crash peak (drawdown not yet recovered)"))
    return [f for f in flags if f]


def check_distribution(m: dict, s: ScreenSettings) -> list[Flag]:
    """Stage 6 (checkpoints 8–9): skewness, excess kurtosis, fat left tail."""
    rules, _ = _profile_rules(s)
    flags = [rate("skewness", m["skewness"], rules["skewness"]),
             rate("excess_kurtosis", m["excess_kurtosis"], rules["excess_kurtosis"])]
    if not _nan(m["skewness"]) and m["skewness"] < rules["skewness"]["investigate"] and \
            m["excess_kurtosis"] > rules["excess_kurtosis"]["investigate"]:
        flags.append(("reduce", "Fat left tail: negative skew AND frequent extreme days"))
    return [f for f in flags if f]


def check_systematic(m: dict, s: ScreenSettings) -> list[Flag]:
    """Stage 7 (checkpoints 15–23): beta, capture, alpha, R²."""
    rules, _ = _profile_rules(s)
    ff = load_yaml("thresholds")["fundamental_flags"]
    flags = [rate("beta", m["beta"], rules["beta"])]
    if not _nan(m["downside_capture"]) and m["downside_capture"] > ff["max_downside_capture"]:
        flags.append(("investigate", f"Falls harder than the market (downside capture "
                                     f"{fmt('downside_capture', m['downside_capture'])})"))
    if not _nan(m["alpha"]) and m["alpha"] < -0.10:
        flags.append(("investigate", f"Strongly negative alpha ({fmt('alpha', m['alpha'])}/yr)"))
    if not _nan(m["r_squared"]) and m["r_squared"] < 0.1:
        flags.append(("proceed", "Mostly stock-specific risk (low R²) — diversifies well"))
    return [f for f in flags if f]


def check_fundamentals(f: dict, industry: str, s: ScreenSettings, med_pe: float | None,
                       med_pb: float | None) -> list[Flag]:
    """Stage 8 (checkpoints 24–31): balance sheet, cash quality, valuation, theme factor rules."""
    if f is None or not isinstance(f, dict) or (f.get("error") and _nan(f.get("roe"))
                                                and _nan(f.get("market_cap"))):
        return [("investigate", "Fundamentals unavailable from Yahoo — review manually")]
    rules, _ = _profile_rules(s)
    th = load_yaml("thresholds")
    ff = th["fundamental_flags"]
    flags: list[Flag | None] = []
    mcap = f.get("market_cap")
    if not _nan(mcap) and mcap < th["liquidity"]["min_market_cap_inr"]:
        flags.append(("reject", f"Market cap {fmt('market_cap', mcap)} below the "
                                f"{fmt('market_cap', th['liquidity']['min_market_cap_inr'])} minimum"))
    financial = industry == "Financial Services"
    if not financial:
        flags.append(rate("debt_to_equity", f.get("debt_to_equity"), rules["debt_to_equity"]))
        flags.append(rate("interest_coverage", f.get("interest_coverage"), rules["interest_coverage"]))
        cr = f.get("current_ratio")
        if not _nan(cr) and cr < ff["min_current_ratio"]:
            flags.append(("investigate", f"Current ratio {fmt('current_ratio', cr)} — possible liquidity squeeze"))
        cc = f.get("cash_conversion")
        if not _nan(cc) and cc < ff["min_cash_conversion"]:
            flags.append(("investigate", f"Profits not turning into cash (cash conversion {fmt('cash_conversion', cc)})"))
        if not _nan(f.get("operating_cf")) and f["operating_cf"] < 0:
            flags.append(("investigate", "Negative operating cash flow"))
    pe = f.get("pe")
    if not _nan(f.get("net_income")) and f["net_income"] < 0:
        flags.append(("investigate", "Loss-making in the latest year"))
    elif not _nan(pe) and med_pe and pe > ff["pe_stretch_vs_industry"] * med_pe:
        flags.append(("investigate", f"Valuation stretched: P/E {pe:.0f} vs industry median {med_pe:.0f}"))
    flags += factor_checks(f, themes()[s.theme], med_pe, med_pb)
    flags = [x for x in flags if x]
    return flags or [("proceed", "Fundamentals look sound")]


# ── factor tilts & composite ─────────────────────────────────────────────────

def _pct(s: pd.Series, higher_better: bool = True) -> pd.Series:
    r = s.rank(pct=True, ascending=higher_better)
    return r.fillna(0.5)


def factor_scores(m: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    """Characteristic-based factor tilts (checkpoint 23) as cross-sectional percentiles 0–1."""
    f = f.reindex(m.index)
    num = ["pe", "pb", "market_cap", "fcf_yield", "roe", "roic", "cash_conversion", "debt_to_equity",
           "revenue_growth", "earnings_growth", "dividend_yield"]
    f = f.reindex(columns=num).apply(pd.to_numeric, errors="coerce")
    ey = 1 / f["pe"].where(f["pe"] > 0)
    by = 1 / f["pb"].where(f["pb"] > 0)
    out = pd.DataFrame(index=m.index)
    out["size"] = _pct(np.log(f["market_cap"].where(f["market_cap"] > 0)))
    out["value"] = pd.concat([_pct(ey), _pct(by), _pct(f["fcf_yield"])], axis=1).mean(axis=1)
    out["momentum"] = _pct(m["momentum_12_1"])
    out["quality"] = pd.concat([_pct(f["roe"]), _pct(f["roic"]), _pct(f["cash_conversion"]),
                                _pct(f["debt_to_equity"], higher_better=False)], axis=1).mean(axis=1)
    out["low_vol"] = _pct(m["volatility"], higher_better=False)
    out["growth"] = pd.concat([_pct(f["revenue_growth"]), _pct(f["earnings_growth"])], axis=1).mean(axis=1)
    out["dividend"] = _pct(f["dividend_yield"])
    return out


RISK_ADJ = ["sharpe", "sortino", "treynor", "calmar", "information_ratio", "alpha", "omega"]


def composite(m: pd.DataFrame, factors: pd.DataFrame, prefer: list[str], n_inv: pd.Series,
              n_red: pd.Series) -> pd.Series:
    w = load_yaml("thresholds")["composite"]
    base = pd.concat([_pct(m[c]) for c in RISK_ADJ], axis=1).mean(axis=1)
    tilt = factors[prefer].mean(axis=1) if prefer else base
    score = 100 * (w["risk_adjusted_weight"] * base + w["theme_tilt_weight"] * tilt)
    score -= w["penalty_investigate"] * n_inv.reindex(m.index).fillna(0)
    score -= w["penalty_reduce"] * n_red.reindex(m.index).fillna(0)
    return score.clip(0, 100)


# ── the funnel ───────────────────────────────────────────────────────────────

@dataclass
class FunnelResult:
    settings: ScreenSettings
    benchmark: str
    stages: list[dict]
    log: pd.DataFrame                       # symbol, stage, decision, reason
    metrics: pd.DataFrame                   # price metrics + factors + composite (stage-5 entrants)
    fundamentals: pd.DataFrame
    shortlist: pd.DataFrame
    universe: pd.DataFrame
    as_of: str = ""
    notes: list[str] = field(default_factory=list)

    def drops(self, stage: int) -> pd.DataFrame:
        lg = self.log[(self.log["stage"] == stage)]
        return lg[lg["decision"] == "reject"]

    def stock_log(self, symbol: str) -> pd.DataFrame:
        return self.log[self.log["symbol"] == symbol]


def run_funnel(universe: pd.DataFrame, close: pd.DataFrame, volume: pd.DataFrame,
               bench_close: pd.DataFrame, settings: ScreenSettings,
               fundamentals_fn: Callable[..., pd.DataFrame],
               progress: Callable[[float, str], None] | None = None,
               news_fn: Callable[[list[str], dict], pd.DataFrame] | None = None) -> FunnelResult:
    """``news_fn(symbols, {symbol: name})`` → DataFrame indexed by symbol with ``news_score`` (0–100),
    ``news_n``, ``news_label``, ``news_red`` and ``news_red_title`` (see core.news.funnel_scores)."""
    s = settings.resolved()
    th = load_yaml("thresholds")
    cfg = app_cfg()
    theme = themes()[s.theme]
    bsym = theme.get("benchmark", cfg["benchmark_default"])
    if bsym not in bench_close.columns or bench_close[bsym].dropna().empty:
        bsym = cfg["benchmark_default"]
    bench = bench_close[bsym].dropna()
    prog = progress or (lambda f, m: None)
    log: list[dict] = []
    stages: list[dict] = []

    def record(stage: int, sym: str, flags: list[Flag]) -> str:
        for d, r in flags:
            log.append({"symbol": sym, "stage": stage, "decision": d, "reason": r})
        return worst(flags)

    def run_stage(stage: int, syms: list[str], fn) -> list[str]:
        keep, flagged = [], 0
        for sym in syms:
            dec = record(stage, sym, fn(sym))
            if dec != "reject":
                keep.append(sym)
                flagged += dec in ("investigate", "reduce")
        stages.append({"stage": stage, "name": STAGES[stage][1], "checkpoints": STAGES[stage][2],
                       "entered": len(syms), "passed": len(keep), "rejected": len(syms) - len(keep),
                       "flagged": flagged})
        return keep

    uni = universe.set_index("symbol")
    syms0 = uni.index.tolist()
    stages.append({"stage": 0, "name": STAGES[0][1], "checkpoints": "—", "entered": len(syms0),
                   "passed": len(syms0), "rejected": 0, "flagged": 0})

    # Stage 1 — data quality
    prog(0.05, "Stage 1 · data quality")
    min_n = int(cfg["data"]["min_history_years"] * M.TRADING_DAYS * 0.97)
    dq = th["data_quality"]
    last_idx = len(close.index) - 1

    def s1(sym):
        if sym not in close.columns:
            return [("reject", "No price history available")]
        col = close[sym]
        fv, lv = col.first_valid_index(), col.last_valid_index()
        if fv is None:
            return [("reject", "No price history available")]
        obs = col.loc[fv:lv]
        n = int(obs.notna().sum())
        if n < min_n:
            return [("reject", f"Only {n / M.TRADING_DAYS:.1f} years of prices (need "
                               f"{cfg['data']['min_history_years']})")]
        miss = obs.isna().astype(int)
        gap = int(miss.groupby((miss == 0).cumsum()).sum().max()) if miss.any() else 0
        if gap > dq["max_gap_trading_days"]:
            return [("reject", f"Gap of {gap} trading days in the price history")]
        jump = float(obs.pct_change(fill_method=None).abs().max())
        if jump > 1.5:
            return [("reject", f"Price data looks corrupt (a {jump:.0%} one-day move — impossible under "
                               f"exchange circuit limits)")]
        stale = last_idx - close.index.get_loc(lv)
        if stale > dq["max_stale_trading_days"]:
            return [("reject", f"No trades for {stale} sessions (suspended or illiquid?)")]
        return [("proceed", f"{n / M.TRADING_DAYS:.1f} years of clean daily prices")]

    syms = run_stage(1, syms0, s1)

    # Stage 2 — liquidity (checkpoint 82)
    prog(0.12, "Stage 2 · liquidity")
    tv = (close[syms] * volume.reindex(columns=syms)).tail(126).median()
    min_tv = th["liquidity"]["min_median_traded_value_inr"]

    def s2(sym):
        v = tv.get(sym, float("nan"))
        if _nan(v):
            return [("reject", "No volume data to judge liquidity")]
        if v < min_tv:
            return [("reject", f"Median traded value {fmt('median_traded_value', v)}/day below "
                               f"{fmt('median_traded_value', min_tv)}")]
        if v < 2 * min_tv:
            return [("investigate", f"Thinly traded ({fmt('median_traded_value', v)}/day) — watch impact cost")]
        return [("proceed", f"Liquid: {fmt('median_traded_value', v)} traded per day")]

    syms = run_stage(2, syms, s2)

    # Stage 3 — NRI eligibility
    def s3(sym):
        if bool(uni.at[sym, "nri_restricted"]):
            return [("reject", "On the RBI foreign/NRI investment caution-ban list")]
        return [("proceed", "Open to NRI investment under PIS")]

    syms = run_stage(3, syms, s3)

    # Stage 4 — theme rules + investor exclusions
    def s4(sym):
        if sym in s.exclude_symbols:
            return [("reject", "Excluded by you")]
        ind = uni.at[sym, "industry"]
        if ind in s.exclude_industries:
            return [("reject", f"{ind} excluded by you")]
        return [business_check(uni.at[sym, "name"], ind, uni.at[sym, "cap_bucket"], theme)]

    syms = run_stage(4, syms, s4)

    # Stages 5–7 — price-based metrics
    prog(0.2, f"Stages 5–7 · computing metrics for {len(syms)} stocks")
    rows = {}
    for i, sym in enumerate(syms):
        try:
            rows[sym] = M.stock_metrics(close[sym], bench, s.rf)
        except Exception:
            rows[sym] = None
        if i % 50 == 0:
            prog(0.2 + 0.35 * i / max(len(syms), 1), f"Metrics {i} of {len(syms)}")
    met = pd.DataFrame({k: v for k, v in rows.items() if v}).T
    met["median_traded_value"] = tv.reindex(met.index)

    syms = run_stage(5, syms, lambda x: check_return_risk(rows[x], s) if rows.get(x)
                     else [("reject", "Metrics could not be computed")])
    syms = run_stage(6, syms, lambda x: check_distribution(rows[x], s))
    syms = run_stage(7, syms, lambda x: check_systematic(rows[x], s))

    # Stage 8 — fundamentals (fetched only now, for survivors)
    prog(0.6, f"Stage 8 · fundamentals for {len(syms)} stocks")
    fund = fundamentals_fn(syms, progress=lambda f_, m_: prog(0.6 + 0.3 * f_, m_))
    fund = fund.reindex(syms)
    for c in fund.columns:
        if c not in ("yahoo_sector", "yahoo_industry", "error", "fetched_at"):
            fund[c] = pd.to_numeric(fund[c], errors="coerce")
    ind = uni.loc[syms, "industry"]
    pe_ok = fund["pe"].where(fund["pe"] > 0)
    med_pe = pe_ok.groupby(ind).median()
    med_pb = fund["pb"].groupby(ind).median()
    all_pe, all_pb = pe_ok.median(), fund["pb"].median()

    def s8(sym):
        i = uni.at[sym, "industry"]
        row = fund.loc[sym].to_dict() if sym in fund.index else None
        mp = med_pe.get(i, all_pe) if i != "Unclassified" else all_pe
        mb = med_pb.get(i, all_pb) if i != "Unclassified" else all_pb
        return check_fundamentals(row, i, s, None if _nan(mp) else mp, None if _nan(mb) else mb)

    syms = run_stage(8, syms, s8)

    # Stage 9 — risk-adjusted ranking & composite
    prog(0.92, "Stage 9 · ranking")
    lg = pd.DataFrame(log)
    n_inv = lg[lg["decision"] == "investigate"].groupby("symbol").size()
    n_red = lg[lg["decision"] == "reduce"].groupby("symbol").size()
    m9 = met.loc[syms].astype(float)
    fac = factor_scores(m9, fund)
    comp = composite(m9, fac, theme.get("prefer", []), n_inv, n_red) if len(m9) else pd.Series(dtype=float)
    # news sentiment: a small tilt for the leading candidates + red flags (core/news.py)
    news, ncfg = pd.DataFrame(), th.get("news", {}) or {}
    if news_fn is not None and ncfg.get("enabled", True) and len(comp):
        prog(0.94, "Stage 9 · reading the latest news")
        k = int(s.shortlist_size * ncfg.get("candidates_multiple", 2))
        cands = comp.sort_values(ascending=False).index[:k].tolist()
        try:
            news = news_fn(cands, uni.loc[cands, "name"].to_dict())
        except Exception:
            news = pd.DataFrame()
    if len(news):
        wn = float(ncfg.get("weight", 0.10))
        comp = (1 - wn) * comp + wn * news["news_score"].reindex(comp.index).fillna(50.0)
        for sym, r in news[news["news_red"].astype(str) != ""].iterrows():
            log.append({"symbol": sym, "stage": 9, "decision": "investigate",
                        "reason": f"News red flag: {r['news_red']} — \u201c{str(r['news_red_title'])[:90]}\u201d"})
            comp[sym] -= th["composite"]["penalty_investigate"]
        comp = comp.clip(0, 100)
        met = met.join(news[["news_score", "news_n", "news_label", "news_red"]])
    met = met.join(fac.add_prefix("f_")).join(comp.rename("composite"))
    rank = comp.rank(ascending=False)
    syms = run_stage(9, syms, lambda x: [("proceed", f"Composite score {comp[x]:.0f}/100 "
                                                     f"(rank {int(rank[x])} of {len(comp)})")])

    # Stage 10 — shortlist with sector diversity
    chosen, per_ind = [], {}
    for sym in comp.sort_values(ascending=False).index:
        i = uni.at[sym, "industry"]
        if len(chosen) < s.shortlist_size and per_ind.get(i, 0) < s.max_per_industry:
            chosen.append(sym)
            per_ind[i] = per_ind.get(i, 0) + 1
    chosen_set = set(chosen)

    def s10(sym):
        if sym in chosen_set:
            return [("proceed", f"Shortlisted (#{chosen.index(sym) + 1})")]
        i = uni.at[sym, "industry"]
        if per_ind.get(i, 0) >= s.max_per_industry and rank[sym] <= s.shortlist_size * 2:
            return [("reject", f"Industry cap reached ({s.max_per_industry} {i} stocks already in)")]
        return [("reject", f"Outside the top {s.shortlist_size} by composite score")]

    run_stage(10, syms, s10)
    log_df = pd.DataFrame(log)

    # final decision per shortlisted stock = worst flag it carried
    worst_flag = log_df[log_df["decision"] != "reject"].groupby("symbol")["decision"].agg(
        lambda d: max(d, key=SEVERITY.get))
    reasons = log_df[log_df["decision"].isin(["investigate", "reduce"])].groupby("symbol")["reason"].agg(
        lambda r: " · ".join(r))
    sl = uni.loc[chosen, ["name", "industry", "cap_bucket"]].copy()
    sl["composite"] = comp.reindex(chosen)
    sl["decision"] = worst_flag.reindex(chosen).fillna("proceed")
    sl["flags"] = reasons.reindex(chosen).fillna("")
    for c in ["cagr", "volatility", "max_drawdown", "beta", "sharpe", "sortino"]:
        sl[c] = met.loc[chosen, c].astype(float)
    for c in ["market_cap", "roe", "pe"]:
        sl[c] = fund.reindex(chosen)[c]
    for c in ["news_score", "news_n", "news_label"]:
        sl[c] = met[c].reindex(chosen) if c in met.columns else None
    prog(1.0, "Done")
    return FunnelResult(s, bsym, stages, log_df, met, fund, sl.reset_index(), universe,
                        as_of=str(close.index.max().date()))
