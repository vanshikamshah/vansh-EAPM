"""The three downloadable PDF reports.

- research(...)        Equity research report on one stock (from the Stock Scorecards page).
- portfolio_report()   Analyst-style portfolio report: characteristics, history, risk, stress, news, macro, actions.
- client_report()      Plain-English report for the investor: the plan on a page, outcomes, costs, next steps.

Every amount follows the global currency view (AED or INR), with the same rules as the screens: one currency per
report; historical amounts at their own dates' rates; INR reports note that they exclude currency movement.
Each report opens with a contents page and "key takeaways" generated from the numbers, so the conclusions are
always consistent with the tables that follow.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

import numpy as np
import pandas as pd

from core import currency as C
from core import journey, state
from core import report_pdf as R
from core.config import app_cfg, load_yaml

PCT = lambda v, d=1: "—" if v is None or v != v else f"{v:.{d}%}"  # noqa: E731
SPCT = lambda v, d=1: "—" if v is None or v != v else f"{v:+.{d}%}"  # noqa: E731
NUM = lambda v, d=2: "—" if v is None or v != v else f"{v:,.{d}f}"  # noqa: E731

SECTOR_SHORT = {
    "Automobile and Auto Components": "Auto & components", "Fast Moving Consumer Goods": "FMCG",
    "Oil Gas & Consumable Fuels": "Oil, gas & fuels", "Information Technology": "IT",
    "Media Entertainment & Publication": "Media", "Telecommunication": "Telecom", "Financial Services": "Financials",
    "Construction Materials": "Building materials", "Consumer Durables": "Consumer durables",
    "Consumer Services": "Consumer services", "Metals & Mining": "Metals & mining", "Capital Goods": "Capital goods",
    "Unclassified": "Unclassified",
}
GLOSSARY = [
    ("Volatility", "How much returns swing in a typical year (standard deviation). 15% means a normal year lands "
                   "within about ±15% of the average."),
    ("Sharpe ratio", "Return above the risk-free rate per unit of volatility. Above 0.5 is good for shares."),
    ("Beta", "How much the portfolio tends to move when the market moves 1%. Below 1 = calmer than the market."),
    ("Maximum drawdown", "The largest fall from a peak to a later low."),
    ("Value at risk (VaR)", "A loss that should be exceeded only on 1 day in 20 (95%) or 1 in 100 (99%)."),
    ("Diversification ratio", "How much holding the stocks together lowers risk versus holding each alone."),
    ("Monte Carlo", "Thousands of simulated futures built from past monthly returns, to show a range of outcomes."),
    ("TDS", "Tax deducted at source: Indian tax taken from an NRI's sale proceeds when a profit is made."),
    ("News score", "0–100 summary of recent headlines (50 = neutral or no news); tilts the ranking by up to 10%."),
]


def _ccy_note() -> str:
    return ("Amounts in Indian rupees (₹) — this view excludes currency movement" if C.is_inr()
            else "Amounts in UAE dirhams (AED) — historical amounts at the rate on their own dates")


def _ccy_word() -> str:
    return "rupees" if C.is_inr() else "dirhams"


def _m(aed: float | None, d: int = 0, inr: float | None = None, fx: float | None = None) -> str:
    try:
        return C.money(aed, d, inr=inr, fx=fx)
    except Exception:
        return "—"


def _disp(aed: float, fx: float) -> float:
    """AED amount → number in the display currency."""
    return aed * fx if C.is_inr() else aed


def _fmt_disp(v: float, d: int = 0) -> str:
    """A number already in the display currency → text."""
    if v is None or v != v:
        return "—"
    sign = "-" if v < 0 else ""
    return f"{sign}{C.prefix()}{abs(v):,.{d}f}"


def _px(inr_price: float, fx: float | None = None) -> str:
    try:
        return C.share_price_plain(inr_price, fx)[0]
    except Exception:
        return f"₹{inr_price:,.2f}"


def _col(c) -> str:
    """Column label: dates as 'Sep 2025', Screener's 'Mar 2025' kept, 'TTM' kept."""
    try:
        if hasattr(c, "strftime"):
            return c.strftime("%b %Y")
        if isinstance(c, str) and c[:4].isdigit() and "-" in c:
            return pd.Timestamp(c).strftime("%b %Y")
    except Exception:
        pass
    return str(c)


def _short(name: str) -> str:
    n = re.sub(r"\s+(limited|ltd\.?)$", "", str(name or "").strip(), flags=re.I)
    return n.replace(" And ", " & ").replace(" and ", " & ")


def _sec(s) -> str:
    s = str(s or "Other")
    return SECTOR_SHORT.get(s, s)


def _name() -> str:
    prof = state.get("investor_profile") or {}
    return prof.get("name") or "Investor"


def _disp_returns(r_inr: pd.Series, fx: pd.Series) -> pd.Series:
    from core import risk as RK

    return r_inr.dropna() if C.is_inr() else RK.to_aed_returns(r_inr.dropna(), fx)


def _stats(r: pd.Series, rf: float) -> dict:
    from core import metrics as M

    r = r.dropna()
    px = (1 + r).cumprod()
    mo = (1 + r).resample("ME").prod() - 1
    cg, vol = M.cagr(px), M.volatility(r)
    dd = M.downside_deviation(r, M.rf_daily(rf))
    return {"cagr": cg, "vol": vol, "sharpe": (cg - rf) / vol if vol else np.nan,
            "sortino": (cg - rf) / dd if dd else np.nan, "maxdd": M.max_drawdown(px),
            "best": float(mo.max()) if len(mo) else np.nan, "worst": float(mo.min()) if len(mo) else np.nan,
            "pos": float((mo > 0).mean()) if len(mo) else np.nan, "var95": M.var_historical(r, .95)}


def _calendar(r: pd.Series) -> pd.Series:
    r = r.dropna()
    y = (1 + r).groupby(r.index.year).prod() - 1
    out = {}
    for yr, v in y.items():
        days = r[r.index.year == yr]
        lab = str(yr)
        if days.index.min() > pd.Timestamp(f"{yr}-01-15"):
            lab += " (part)"
        elif days.index.max() < pd.Timestamp(f"{yr}-12-15"):
            lab += " (to date)"
        out[lab] = v
    return pd.Series(out)


# ── shared chart builders ────────────────────────────────────────────────────

def _date_axis(ax, fmt: str = "%Y", n: int = 6):
    import matplotlib.dates as mdates

    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=n))
    ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))


def _growth_fig(lines: dict[str, pd.Series], title: str, h: float = 2.5):
    fig, ax = R.fig(7.0, h)
    styles = [dict(color=R.HEX["NAVY"], lw=1.4), dict(color=R.HEX["MUTED"], lw=1.1, ls="--"),
              dict(color=R.HEX["GOLD"], lw=1.1)]
    for (lab, s), st_ in zip(lines.items(), styles):
        s = s.dropna()
        if len(s) > 2:
            ax.plot(s.index, s / s.iloc[0] * 100, label=lab, **st_)
    ax.set_title(title)
    ax.legend(loc="upper left", ncol=len(lines))
    return fig


def _dd_fig(lines: dict[str, pd.Series], title: str, h: float = 1.9):
    fig, ax = R.fig(7.0, h)
    cols = [R.HEX["BURGUNDY"], R.HEX["MUTED"]]
    for (lab, px), c in zip(lines.items(), cols):
        px = px.dropna()
        if len(px) < 3:
            continue
        dd = px / px.cummax() - 1
        if c == cols[0]:
            ax.fill_between(dd.index, dd, 0, color=c, alpha=.22, lw=0)
        ax.plot(dd.index, dd, color=c, lw=.9, label=lab)
    R.pct_axis(ax)
    ax.set_title(title)
    ax.legend(loc="lower left", ncol=2)
    return fig


def _hist_fig(r: pd.Series, title: str):
    fig, ax = R.fig(3.4, 2.1)
    mo = ((1 + r.dropna()).resample("ME").prod() - 1)
    ax.hist(mo, bins=24, color=R.HEX["NAVY"], alpha=.85, edgecolor="white", linewidth=.5)
    ax.axvline(0, color=R.HEX["SOFT"], lw=.8)
    ax.axvline(mo.mean(), color=R.HEX["GOLD"], lw=1.2, ls="--", label=f"average {mo.mean():+.1%}")
    R.pct_axis(ax, "x")
    ax.set_ylim(0, ax.get_ylim()[1] * 1.18)
    ax.set_title(title)
    ax.legend(loc="upper right")
    return fig


def _cal_table(r: R.Report, series: dict[str, pd.Series]) -> None:
    cal = pd.DataFrame({k: _calendar(v) for k, v in series.items()})
    if cal.empty:
        return
    keys = list(series)
    rows, cols = [], {}
    for i, (yr, x) in enumerate(cal.iterrows()):
        row = [yr] + [PCT(x[k]) for k in keys]
        if len(keys) == 2:
            diff = x[keys[0]] - x[keys[1]]
            row.append(SPCT(diff))
            if diff == diff:
                cols[(i, 3)] = R.GREEN if diff >= 0 else R.RED
        rows.append(row)
    hdr = ["Year"] + keys + (["Difference"] if len(keys) == 2 else [])
    r.sub("Calendar-year returns", keep=14 + 5.6 * (len(rows) + 1))
    r.table(hdr, rows, [1.4] + [1] * (len(hdr) - 1), size=7.2, colors=cols, neg_red=True)


# ═════════════════════════════════════════════════════════════════════════════
# 1. RESEARCH REPORT
# ═════════════════════════════════════════════════════════════════════════════

def _peers(sym: str, industry: str, f_self: dict, n: int = 6) -> pd.DataFrame:
    """Up to n same-industry companies (largest first) with the stock itself, plus 1-year price return."""
    from core.fundamentals import get_fundamentals
    from core.universe import build_universe
    from ui import live

    if not industry or industry == "Unclassified":
        return pd.DataFrame()
    u = build_universe()
    same = u[(u["industry"] == industry) & (u["symbol"] != sym)]
    same = same.assign(_o=same["cap_bucket"].map({"Large": 0, "Mid": 1, "Small": 2}).fillna(3)).sort_values("_o")
    cand = same["symbol"].head(14).tolist()
    if not cand:
        return pd.DataFrame()
    fu = get_fundamentals(cand + [sym])
    fu = fu.join(u.set_index("symbol")[["name"]], how="left")
    top = fu.drop(index=sym, errors="ignore").sort_values("market_cap", ascending=False).head(n)
    out = pd.concat([fu.loc[[sym]] if sym in fu.index else pd.DataFrame(), top])
    try:
        h = live.history(list(out.index), years=2)
        c = h.close
        out["ret_1y"] = [float(c[s].dropna().iloc[-1] / c[s].dropna().asof(c.index.max() - pd.Timedelta(days=365)) - 1)
                         if s in c and c[s].notna().sum() > 260 else np.nan for s in out.index]
    except Exception:
        out["ret_1y"] = np.nan
    return out


def _research_takeaways(sym, name, m, f, sc, p, b, bname, med_pe, news_s, tech, iv) -> list[str]:
    out = []
    last = float(p.iloc[-1])
    t1 = p.index.max() - pd.Timedelta(days=365)
    if p.index.min() <= t1:
        r1 = last / float(p.asof(t1)) - 1
        b1 = float(b.iloc[-1]) / float(b.asof(t1)) - 1 if b.index.min() <= t1 else np.nan
        out.append(f"**Performance:** {SPCT(r1)} over the last year versus {SPCT(b1)} for the {bname}; "
                   f"{PCT(m.get('cagr'))} a year over {m.get('years', 0):.0f} years (in rupees).")
    pe = f.get("pe")
    if pe and pe == pe and med_pe:
        prem = pe / med_pe - 1
        out.append(f"**Valuation:** P/E of {pe:.1f} is {abs(prem):.0%} {'above' if prem > 0 else 'below'} the industry "
                   f"median ({med_pe:.1f})" + (f"; a simple DCF suggests a {iv['margin_of_safety']:+.0%} margin of "
                                               f"safety." if iv and not iv.get('unreliable') else "."))
    g = sc.get("growth") or {}
    sg = (g.get("Compounded Sales Growth") or {}).get("5 Years")
    pg = (g.get("Compounded Profit Growth") or {}).get("5 Years")
    q = [f"ROE {PCT(f.get('roe'))}"]
    if f.get("debt_to_equity") == f.get("debt_to_equity") and f.get("debt_to_equity") is not None:
        q.append(f"debt-to-equity {f['debt_to_equity']:.2f}")
    if sg is not None and pg is not None:
        q.append(f"5-year sales growth {sg:.0f}% and profit growth {pg:.0f}% a year")
    out.append("**Quality and growth:** " + ", ".join(q) + ".")
    out.append(f"**Risk:** volatility {PCT(m.get('volatility'))} a year, beta {NUM(m.get('beta'))} and a worst fall "
               f"of {PCT(m.get('max_drawdown'))}.")
    if news_s and news_s.get("n"):
        rf_ = news_s["red_flags"]
        out.append(f"**News:** score {news_s['news_score']:.0f}/100 ({news_s['label'].lower()}) from {news_s['n']} "
                   f"articles in 30 days" + (f"; {len(rf_)} red-flag headline(s) to read." if rf_ else "; no red flags."))
    if tech:
        out.append(f"**Trend:** technical summary {tech['all']['label'].lower()}; price is "
                   f"{'above' if last > float(p.rolling(200).mean().iloc[-1]) else 'below'} its 200-day average.")
    return out


def research(sym: str, row: dict, m: dict, f: dict, sections: list[tuple[str, list]], overall: str, top_reason: str,
             p: pd.Series, b: pd.Series, bname: str, profile: str, theme_label: str, composite: float | None = None,
             iv: dict | None = None, med_pe: float | None = None, fx: float | None = None) -> bytes:
    from core import news as N
    from core import technicals as T
    from core import valuation as V
    from ui import fundamentals_ui as FU

    fx = fx or C.live_fx()
    sc = {}
    try:
        sc = FU.data(sym) or {}
    except Exception:
        pass
    name = sc.get("name") or row.get("name", sym)
    sname = _short(name)
    last = float(p.iloc[-1])
    lab = R.DECISION.get(overall, (R.SOFT, overall))[1]
    pe = f.get("pe")
    news_df, news_s = None, None
    try:
        news_df = N.stock_news(sym, name, deep=False)
        news_s = N.summarise(news_df)
    except Exception:
        pass
    tech = None
    try:
        odf = T.get_ohlc(sym, "1D")
        tech = T.signals(odf if not odf.empty else T.from_close(p))
    except Exception:
        pass

    r = R.Report(f"{sname} — research report", "Equity research report", _ccy_note())
    r.cover(sname, f"Equity research · {_sec(row.get('industry', ''))} · {row.get('cap_bucket', '')}-cap · NSE: {sym}\n"
                   f"Assessed for a {profile.lower()} investor, theme “{theme_label}”, against the {bname}.",
            _name(), [("Last price", _px(last, fx)), ("Verdict", lab),
                      ("Composite score", f"{composite:.0f}/100" if composite is not None and composite == composite
                       else "—"), ("News score", f"{news_s['news_score']:.0f}/100" if news_s else "—")])
    r.contents(f"An independent, rules-based assessment of **{name}** for a {profile.lower()} Gulf NRI investor. "
               "Every figure comes from the same calculations as the app's Stock Scorecards page.")

    # ── 01 summary ──
    r.section("Investment summary", "01 · At a glance", new_page=True)
    r.callout(f"Checkpoint verdict: {lab}", top_reason, color=R.DECISION.get(overall, (R.GOLD,))[0])
    r.takeaways("Key takeaways", _research_takeaways(sym, sname, m, f, sc, p, b, bname, med_pe, news_s, tech, iv))
    rat = sc.get("ratios") or {}

    def rv(k, i=0):
        try:
            return rat[k]["values"][i]
        except Exception:
            return None
    mc = rv("Market Cap")
    hi, lo = rv("High / Low", 0), rv("High / Low", 1)
    r.kpis([("Market cap", C.big(mc * 1e7, fx) if mc else C.big(f.get("market_cap") or np.nan, fx), "Screener / Yahoo"),
            ("52-week range", f"{_px(lo, fx)}–{re.sub(r'^[^0-9]+', '', _px(hi, fx))}" if hi and lo else "—",
             "low – high"),
            ("P/E", NUM(pe, 1), f"industry median {NUM(med_pe, 1)}" if med_pe else "price ÷ earnings"),
            ("P/B", NUM(f.get("pb"), 2), "price ÷ book value"),
            ("ROE", PCT(f.get("roe")), "return on equity"),
            ("ROCE", f"{rv('ROCE'):.1f}%" if rv("ROCE") else "—", "return on capital employed"),
            ("Dividend yield", PCT(f.get("dividend_yield"), 2), "trailing"),
            ("Profit margin", PCT(f.get("profit_margin")), "net, latest year"),
            ("CAGR (in ₹)", PCT(m.get("cagr")), f"over {m.get('years', 0):.1f} years"),
            ("Volatility", PCT(m.get("volatility")), "a year"),
            ("Max drawdown", PCT(m.get("max_drawdown")), "worst fall"),
            ("Beta", NUM(m.get("beta")), f"vs {bname}")])
    if sc.get("about"):
        r.sub("About the company")
        r.para(sc["about"][:1400], size=8.6)
    if sc.get("pros") or sc.get("cons"):
        r.sub("Strengths")
        r.bullets(sc.get("pros") or ["None listed."], color=R.GREEN)
        r.sub("Watch-outs")
        r.bullets(sc.get("cons") or ["None listed."], color=R.RED)
        r.note("Strengths and watch-outs are machine-generated by Screener.in.")

    # ── 02 price ──
    r.section("Price performance", "02 · Market", "Share prices are in rupees, the currency the stock trades in, so "
              "this section is the same in either currency view.", new_page=True)
    pp = p.loc[p.index >= p.index.max() - pd.Timedelta(days=5 * 365)]
    fig, ax = R.fig(7.0, 2.6)
    ax.plot(pp.index, pp, color=R.HEX["NAVY"], lw=1.3, label=sym)
    ax.plot(pp.index, p.rolling(50).mean().loc[pp.index], color=R.HEX["GOLD"], lw=1, label="50-day average")
    ax.plot(pp.index, p.rolling(200).mean().loc[pp.index], color=R.HEX["BURGUNDY"], lw=1, label="200-day average")
    ax.set_title(f"{sym} share price (₹), 5 years")
    ax.legend(loc="upper left", ncol=3)
    r.chart(fig)
    bb = b.reindex(pp.index).ffill().dropna()
    if len(bb) > 20:
        r.chart(_growth_fig({sym: pp, bname: bb}, "Growth of 100 versus the benchmark", h=2.2))
        r.chart(_dd_fig({sym: pp, bname: bb}, "Drawdown: distance below the previous peak"),
                caption="Shaded: how far the share was below its last high on each day. Deep, long troughs are the "
                        "periods an investor has to sit through.")
    rows = []
    for lab_, days in (("1 month", 30), ("3 months", 91), ("6 months", 182), ("1 year", 365), ("3 years", 1095),
                       ("5 years", 1826)):
        t0 = p.index.max() - pd.Timedelta(days=days)
        if p.index.min() > t0:
            continue
        sr = last / float(p.asof(t0)) - 1
        br = float(b.iloc[-1]) / float(b.asof(t0)) - 1 if b.index.min() <= t0 else np.nan
        yrs = days / 365.25
        ann = (lambda x: (1 + x) ** (1 / yrs) - 1) if yrs > 1 else (lambda x: x)
        rows.append([lab_ + (" (a year)" if yrs > 1 else ""), PCT(ann(sr)), PCT(ann(br)), SPCT(ann(sr) - ann(br))])
    cols = {(i, 3): (R.GREEN if x[3].startswith("+") else R.RED) for i, x in enumerate(rows) if x[3] != "—"}
    r.sub("Returns by period", keep=14 + 5.8 * (len(rows) + 1))
    r.table(["Period", sym, bname, "Difference"], rows, [2, 1.3, 1.3, 1.3], colors=cols)
    _cal_table(r, {sym: p.pct_change().loc[pp.index], bname: b.pct_change().reindex(pp.index)})

    # ── 03 financials ──
    tabs = sc.get("tables") or {}
    pl = tabs.get("profit-loss")
    if isinstance(pl, pd.DataFrame) and len(pl):
        r.section("Financial statements", "03 · Fundamentals",
                  f"From Screener.in ({sc.get('basis', 'consolidated')} figures). " +
                  ("Rupee crore." if C.is_inr() else "AED million, each year at its own year's exchange rate."),
                  keep=110)
        conv, unit = FU.convert(pl, "profit-loss")
        sales = FU._row(conv, "Sales", "Revenue")
        prof_ = FU._row(conv, "Net Profit")
        opm = FU._row(pl, "OPM %", "Financing Margin %")
        if sales is not None and prof_ is not None:
            cols_ = [c for c in conv.columns if c != "TTM"][-10:]
            fig, ax = R.fig(7.0, 2.5)
            x = np.arange(len(cols_))
            ax.bar(x - .2, sales[cols_].astype(float), .4, color=R.HEX["NAVY"], label="Sales")
            ax.bar(x + .2, prof_[cols_].astype(float), .4, color=R.HEX["GOLD"], label="Net profit")
            ax.set_xticks(x, [_col(c).replace("Mar ", "FY") for c in cols_])
            ax.set_title(f"Sales and net profit ({unit.split(',')[0]})")
            h1, l1 = ax.get_legend_handles_labels()
            if opm is not None:
                ax2 = ax.twinx()
                ax2.plot(x, opm[cols_].astype(float), color=R.HEX["EMERALD"], marker="o", ms=3, lw=1.2,
                         label="Operating margin %")
                ax2.set_ylim(0, max(1, float(opm[cols_].astype(float).max()) * 1.6))
                ax2.grid(False)
                ax2.spines["right"].set_visible(True)
                ax2.set_ylabel("OPM %")
                h2, l2 = ax2.get_legend_handles_labels()
                h1, l1 = h1 + h2, l1 + l2
            ax.legend(h1, l1, loc="upper left", ncol=3)
            r.chart(fig)

        def fin_table(df, table, keep, title, n=6):
            if not isinstance(df, pd.DataFrame) or df.empty:
                return
            cv, _ = FU.convert(df, table)
            ks = [k for k in keep if k in cv.index]
            if not ks:
                return
            cs = list(cv.columns[-n:])
            r.sub(title)
            r.table(["", *[_col(c) for c in cs]],
                    [[k.replace("EPS in Rs", "EPS (" + ("₹" if C.is_inr() else "AED") + ")"),
                      *[NUM(v, 2 if "EPS" in k else 1 if "%" in k else 0) for v in cv.loc[k, cs]]] for k in ks],
                    [2.3] + [1] * len(cs), size=7.1, neg_red=True)

        fin_table(pl, "profit-loss", ("Sales", "Revenue", "Expenses", "Operating Profit", "Financing Profit", "OPM %",
                                      "Other Income", "Interest", "Depreciation", "Profit before tax", "Net Profit",
                                      "EPS in Rs", "Dividend Payout %"), "Profit and loss")
        fin_table(tabs.get("balance-sheet"), "balance-sheet", ("Equity Capital", "Reserves", "Borrowings",
                                                               "Other Liabilities", "Total Liabilities", "Fixed Assets",
                                                               "CWIP", "Investments", "Other Assets", "Total Assets"),
                  "Balance sheet")
        fin_table(tabs.get("cash-flow"), "cash-flow", ("Cash from Operating Activity", "Cash from Investing Activity",
                                                       "Cash from Financing Activity", "Net Cash Flow",
                                                       "Free Cash Flow"), "Cash flow")
        fin_table(tabs.get("ratios"), "ratios", ("ROCE %", "Debtor Days", "Inventory Days", "Days Payable",
                                                 "Cash Conversion Cycle", "Working Capital Days"),
                  "Efficiency ratios (days, %)")
        fin_table(tabs.get("quarters"), "quarters", ("Sales", "Revenue", "Operating Profit", "OPM %", "Net Profit",
                                                     "EPS in Rs"), "Recent quarters")
        g = sc.get("growth") or {}
        if g:
            r.sub("Compounded growth (Screener)")
            rows = []
            for k, d in g.items():
                vals = [d.get("10 Years"), d.get("5 Years"), d.get("3 Years"),
                        d.get("TTM", d.get("1 Year", d.get("Last Year")))]
                rows.append([k, *[("—" if v is None else f"{v:.0f}%") for v in vals]])
            r.table(["", "10 years", "5 years", "3 years", "Latest"], rows, [2.4, 1, 1, 1, 1], size=7.3, neg_red=True)
        shp = tabs.get("shareholding")
        if isinstance(shp, pd.DataFrame) and len(shp):
            cs = list(shp.columns[-5:])
            ks = [k for k in shp.index if not str(k).startswith("No.")]
            r.sub("Shareholding pattern (% of shares)")
            r.table(["", *[_col(c) for c in cs]], [[k, *[NUM(shp.at[k, c], 1) for c in cs]] for k in ks],
                    [2.3] + [1] * len(cs), size=7.1)
            if "Promoters" in shp.index and len(cs) > 1:
                ch = float(shp.at["Promoters", cs[-1]]) - float(shp.at["Promoters", cs[0]])
                if abs(ch) >= .5:
                    r.note(f"Promoter holding {'rose' if ch > 0 else 'fell'} {abs(ch):.1f} points over these quarters"
                           + (" — worth understanding why." if ch < 0 else "."))

    # ── 04 peers ──
    try:
        pe_df = _peers(sym, row.get("industry", ""), f)
    except Exception:
        pe_df = pd.DataFrame()
    if len(pe_df) > 1:
        r.section("Peer comparison", "04 · Against its industry",
                  f"The largest listed companies in {_sec(row.get('industry'))}. The highlighted row is {sname}; the "
                  "last row is the median of the peers.", new_page=True)
        rows = []
        for s_, x in pe_df.iterrows():
            rows.append([s_, _short(x.get("name", s_)), C.big(x.get("market_cap") or np.nan, fx),
                         NUM(x.get("pe"), 1), NUM(x.get("pb"), 1), PCT(x.get("roe")),
                         NUM(x.get("debt_to_equity"), 2), PCT(x.get("revenue_growth")), PCT(x.get("ret_1y"))])
        peers_only = pe_df.drop(index=sym, errors="ignore")
        med = peers_only[["pe", "pb", "roe", "debt_to_equity", "revenue_growth", "ret_1y"]].median(numeric_only=True)
        rows.append(["", "Peer median", "", NUM(med.get("pe"), 1), NUM(med.get("pb"), 1), PCT(med.get("roe")),
                     NUM(med.get("debt_to_equity"), 2), PCT(med.get("revenue_growth")), PCT(med.get("ret_1y"))])
        r.table(["Stock", "Company", "Market cap", "P/E", "P/B", "ROE", "Debt / equity", "Revenue growth", "1-year return"],
                rows, [1.1, 2.2, 1.1, .7, .7, .8, .9, 1, 1], align=["L", "L", "R", "R", "R", "R", "R", "R", "R"],
                size=7, highlight_rows={0} if pe_df.index[0] == sym else set(), total_last=True, neg_red=True)
        try:
            x = peers_only.dropna(subset=["pe", "roe"])
            x = x[(x["pe"] > 0) & (x["pe"] < 150)]
            if len(x) >= 2 and pe and pe == pe and f.get("roe") == f.get("roe"):
                fig, ax = R.fig(7.0, 2.4)
                ax.scatter(x["roe"], x["pe"], s=28, color=R.HEX["MUTED"], zorder=3)
                for s_, xx in x.iterrows():
                    ax.annotate(s_, (xx["roe"], xx["pe"]), fontsize=6, xytext=(3, 3), textcoords="offset points",
                                color=R.HEX["SOFT"])
                ax.scatter([f["roe"]], [pe], s=60, color=R.HEX["GOLD"], edgecolor=R.HEX["NAVY"], zorder=4)
                ax.annotate(sym, (f["roe"], pe), fontsize=7, fontweight="bold", xytext=(4, 4), textcoords="offset points")
                R.pct_axis(ax, "x")
                ax.set_xlabel("Return on equity")
                ax.set_ylabel("P/E")
                ax.set_title("Quality versus price: higher ROE usually earns a higher P/E")
                r.chart(fig, caption="Stocks below-right of their peers offer more quality for the price; above-left "
                                     "means paying more for less.")
        except Exception:
            pass

    # ── 05 valuation ──
    r.section("Valuation", "05 · Is the price reasonable?", new_page=len(pe_df) <= 1)
    rows = [("Price / earnings", f"{NUM(pe, 1)}" + (f"  (industry median {NUM(med_pe, 1)})" if med_pe else "")),
            ("Price / book", NUM(f.get("pb"), 2)), ("EV / EBITDA", NUM(f.get("ev_ebitda"), 1)),
            ("Free-cash-flow yield", PCT(f.get("fcf_yield"), 2)), ("Dividend yield", PCT(f.get("dividend_yield"), 2)),
            ("Revenue growth (latest year)", PCT(f.get("revenue_growth"))),
            ("Earnings growth (latest year)", PCT(f.get("earnings_growth")))]
    if iv:
        rows += [("Intrinsic value (simple DCF)", f"{_px(iv['value_per_share'], fx)} per share"),
                 ("Margin of safety", f"{iv['margin_of_safety']:+.0%} versus the current price"),
                 ("DCF assumptions", f"FCF yield {iv['fcf_yield']:.1%}, growth {iv['growth']:.0%} for 5 years then "
                                     f"{iv['terminal_growth']:.0%}, discounted at {iv['discount']:.1%} (CAPM)")]
    r.kv(rows)
    if iv and f.get("free_cf") and f.get("market_cap"):
        try:
            shares = f["market_cap"] / last
            gs = [iv["growth"] + d for d in (-.04, -.02, 0, .02, .04)]
            rs = [iv["discount"] + d for d in (-.02, -.01, 0, .01, .02)]
            rows, cols = [], {}
            for i, rr in enumerate(rs):
                row_ = [f"{rr:.1%}"]
                for j, gg in enumerate(gs):
                    try:
                        v = V.dcf_value(f["free_cf"], max(gg, 0), rr, iv["terminal_growth"]) / shares
                        row_.append(_px(v, fx))
                        cols[(i, j + 1)] = R.GREEN if v > last else R.RED
                    except Exception:
                        row_.append("—")
                rows.append(row_)
            r.sub("DCF sensitivity: value per share")
            r.table(["Discount rate ↓ / growth →", *[f"{max(g_, 0):.0%}" for g_ in gs]], rows, [1.6] + [1] * 5,
                    size=7.2, colors=cols)
            r.note(f"Green = above today's price ({_px(last, fx)}), red = below. The centre cell is the base case. "
                   "Small changes in assumptions move the answer a lot, which is why the DCF is a sanity check, not a "
                   "price target.")
        except Exception:
            pass
    if iv and iv.get("unreliable"):
        r.para("Free cash flow looks unusual this year, so treat the DCF as a rough sanity check only.", size=7.8,
               color=R.AMBER)

    # ── 06 checkpoints ──
    r.section("Checkpoint scorecard", "06 · The app's screening rules",
              f"Every checkpoint applied to this stock for a {profile.lower()} investor. The overall verdict is the "
              "most severe light.")
    counts = {k: sum(1 for _, fl in sections for d, _ in fl if d == k) for k in R.DECISION}
    r.kpis([(R.DECISION[k][1], str(v), "checks") for k, v in counts.items()], cols=4)
    for title, fl in sections:
        if fl:
            r.sub(title)
            r.flags(fl)

    # ── 07 risk ──
    r.section("Risk profile", "07 · How it behaves", new_page=True)
    keys = [("Annual volatility", "volatility", PCT), ("Downside deviation", "downside_deviation", PCT),
            ("Daily VaR 95%", "var_95_daily", PCT), ("Daily expected shortfall 95%", "es_95_daily", PCT),
            ("Skewness", "skewness", NUM), ("Excess kurtosis", "excess_kurtosis", NUM),
            ("Beta", "beta", NUM), ("Jensen's alpha", "alpha", PCT), ("R² vs benchmark", "r_squared", PCT),
            ("Upside / downside capture", None, None), ("Sharpe ratio", "sharpe", NUM), ("Sortino ratio", "sortino", NUM),
            ("Calmar ratio", "calmar", NUM), ("Positive months", "pct_positive_months", PCT),
            ("Momentum (12-1 months)", "momentum_12_1", PCT), ("Max drawdown", "max_drawdown", PCT)]
    rows = []
    for lab_, k, fmt in keys:
        if k is None:
            rows.append([lab_, f"{NUM(m.get('upside_capture'))} / {NUM(m.get('downside_capture'))}"])
        else:
            rows.append([lab_, fmt(m.get(k))])
    half = (len(rows) + 1) // 2
    merged = [a + (rows[half + i] if half + i < len(rows) else ["", ""]) for i, a in enumerate(rows[:half])]
    r.table(["Measure", "Value", "Measure", "Value"], merged, [2.2, 1, 2.2, 1], align=["L", "R", "L", "R"])
    rr_ = p.pct_change().dropna()
    fig2, ax = R.fig(3.4, 2.1)
    beta_roll = rr_.rolling(252).cov(b.pct_change().reindex(rr_.index)) / b.pct_change().reindex(rr_.index).rolling(252).var()
    beta_roll = beta_roll.loc[pp.index].dropna()
    ax.plot(beta_roll.index, beta_roll, color=R.HEX["NAVY"], lw=1.1)
    ax.axhline(1, color=R.HEX["MUTED"], lw=.8, ls="--")
    _date_axis(ax, "%b %Y", 4)
    ax.set_title("Rolling 1-year beta")
    r.charts_row([_hist_fig(rr_.loc[pp.index], "Monthly returns (5 years)"), fig2],
                 ["How often each size of monthly gain or loss happened.",
                  "Above 1 = the stock amplified market moves in that year."])

    # ── 08 news ──
    if news_df is not None:
        r.section("News and sentiment", "08 · What the headlines say",
                  "Headlines from Google News and Yahoo Finance over 30 days, scored from −1 to +1 by the app's "
                  "sentiment engine (VADER + finance word list). 50 = neutral.")
        if news_s and news_s["n"]:
            r.kpis([("News score", f"{news_s['news_score']:.0f}/100", news_s["label"]),
                    ("Articles", str(news_s["n"]), f"{news_s['n7']} in the last 7 days"),
                    ("Tone mix", f"{news_s['pos']} · {news_s['neu']} · {news_s['neg']}", "positive · neutral · negative"),
                    ("Effect on score", f"{N.cfg()['weight'] * (news_s['news_score'] - 50):+.1f} pts",
                     "10% × (score − 50)")])
            dly = N.daily(news_df)
            if len(dly) > 2:
                fig, ax = R.fig(7.0, 1.9)
                ax.bar(dly.index, dly["sentiment"], color=[R.HEX["GREEN"] if v >= 0 else R.HEX["RED"]
                                                           for v in dly["sentiment"]], width=.8)
                ax.set_ylim(-1, 1)
                ax.axhline(0, color=R.HEX["SOFT"], lw=.6)
                _date_axis(ax, "%d %b", 8)
                ax.set_title("Average headline tone by day")
                r.chart(fig)
            if news_s["red_flags"]:
                r.sub("Red flags")
                r.flags([("investigate", f"{cat}: “{t}” ({src}, {pd.Timestamp(ts):%d %b})")
                         for cat, t, ts, _, src in news_s["red_flags"][:6]])
            r.sub("Latest headlines")
            hd = news_df.head(10)
            cols = {(i, 1): (R.GREEN if x.label == "Positive" else R.RED if x.label == "Negative" else R.SOFT)
                    for i, x in enumerate(hd.itertuples())}
            r.table(["Date", "Tone", "Headline", "Source"],
                    [[f"{pd.Timestamp(x.published):%d %b}", f"{x.sentiment:+.2f}",
                      x.title if len(x.title) <= 130 else x.title[:127].rsplit(" ", 1)[0] + "…", str(x.source)[:22]]
                     for x in hd.itertuples()], [.7, .6, 5, 1.4], align=["L", "R", "L", "L"], size=6.9, colors=cols)
        else:
            r.para("No headlines about this company in the last 30 days: the news score stays at a neutral 50.")

    # ── 09 macro ──
    try:
        from core import macro_factors as MF
        from ui import macro_ui as MU

        out = MU.sensitivity([sym])
        if out is not None and sym in out[0].index:
            betas, tstats, r2 = out
            r.section("Macro sensitivity", "09 · Rupee, oil, rates and gold",
                      "Monthly regression over 5 years: how the stock has moved beyond the market when each factor "
                      f"moved (R² {float(r2.get(sym, np.nan)):.0%}).")
            r.bullets(MF.explain(sym, betas.loc[sym], tstats.loc[sym]))
    except Exception:
        pass

    # ── 10 technical ──
    if tech:
        r.section("Technical snapshot", "10 · Daily chart signals", "TradingView-style votes on the latest daily bar. "
                  "Educational only; the app does not pick stocks on these signals.")
        sg = tech
        r.kpis([("Summary", sg["all"]["label"], f"buy {sg['all']['buy']} · neutral {sg['all']['neutral']} · "
                                                f"sell {sg['all']['sell']}"),
                ("Moving averages", sg["ma_score"]["label"], f"buy {sg['ma_score']['buy']} · sell {sg['ma_score']['sell']}"),
                ("Oscillators", sg["osc_score"]["label"], f"buy {sg['osc_score']['buy']} · sell {sg['osc_score']['sell']}")],
               cols=3)
        try:
            lv = [("Last price", _px(last, fx)), ("50-day average", _px(float(p.rolling(50).mean().iloc[-1]), fx)),
                  ("200-day average", _px(float(p.rolling(200).mean().iloc[-1]), fx)),
                  ]
            if hi and lo:
                lv.append(("Distance from 52-week high", PCT(last / hi - 1)))
            r.kv(lv)
        except Exception:
            pass
        r.bullets(sg["notes"])

    r.disclaimer([f"Fundamentals: Screener.in ({sc.get('url', 'screener.in')}), fetched {str(sc.get('fetched_at', ''))[:16].replace('T', ' ')}; "
                  "Yahoo Finance where Screener was unavailable.",
                  "Prices: Yahoo Finance (adjusted for splits and dividends). Benchmark: " + bname + ".",
                  "News: Google News and Yahoo Finance headlines (links at the publisher); sentiment is automated "
                  "and can misread context."])
    return r.output_bytes()


# ═════════════════════════════════════════════════════════════════════════════
# shared portfolio data
# ═════════════════════════════════════════════════════════════════════════════

def _portfolio_data() -> dict | None:
    """Plan + inputs + history + stress + news + optional paper-portfolio valuation, computed once."""
    from core import risk as RK
    from ui import live
    from ui import portfolio_ctx as PCX

    ctx = PCX.load()
    if ctx is None:
        return None
    plan, inp, meta = ctx["plan"], ctx["inp"], ctx["meta"]
    w = PCX.current_weights(ctx)
    w = w[w > 0]
    syms = [s for s in w.index if s in inp.returns.columns]
    w = w.reindex(syms).fillna(0)
    w = w / w.sum()
    cov = inp.cov.loc[syms, syms]
    fx = ctx["fx"]
    summ = RK.summary(w, inp.mu, inp.cov, inp.returns, inp.beta, inp.bench_returns, ctx["rf"], fx)
    pr = summ["returns_inr"] if C.is_inr() else summ["returns_aed"]
    br = _disp_returns(inp.bench_returns, fx).reindex(pr.index)
    d = {"ctx": ctx, "plan": plan, "w": w, "cov": cov, "rets": inp.returns[syms], "pr": pr, "br": br, "meta": meta,
         "inp": inp, "summ": summ, "fx_now": C.live_fx(),
         "bname": app_cfg()["benchmarks"].get(ctx["bench"], ctx["bench"])}
    d["mu"] = summ["exp_return"]
    d["vol"] = summ["volatility"]
    d["beta"] = summ["beta_weighted"]
    d["rc"] = summ["risk_contrib"]
    d["dr"] = summ["diversification_ratio"]
    d["enb"] = summ["enb"]
    d["corr"] = RK.corr_from_cov(cov)
    d["avgc"] = RK.avg_pairwise(d["corr"])
    d["names"] = {s: str(meta.at[s, "name"]) if s in meta.index and "name" in meta.columns else s for s in syms}
    d["sectors"] = meta["industry"].reindex(w.index).fillna("Unclassified") if "industry" in meta.columns else \
        pd.Series("Unclassified", index=w.index)
    d["caps"] = meta["cap_bucket"].reindex(w.index).fillna("Small") if "cap_bucket" in meta.columns else \
        pd.Series("Small", index=w.index)
    d["hist"] = _stats(pr, ctx["rf"])
    d["bhist"] = _stats(br.dropna(), ctx["rf"])
    try:
        fund = ctx["res"].fundamentals.reindex(syms)
    except Exception:
        fund = pd.DataFrame(index=syms)
    d["fund"] = fund
    # value of the portfolio in AED (paper value if started, else the plan's investment)
    d["value_aed"] = float(plan.get("invested_aed") or ctx["amount"])
    try:
        from core import paper
        from ui import paper_ctx as P

        st_ = P.store()
        if st_.exists():
            held = list(st_.positions().index)
            px = P.prices_now(held)
            d["paper"] = paper.valuation(st_, px, d["fx_now"])
            d["value_aed"] = float(d["paper"]["total_aed"])
            try:
                held_all = list(dict.fromkeys(st_.trades()["symbol"].tolist()))
                h = live.history(held_all, years=2)
                fxh = live.fx_history(date.today() - timedelta(days=800))
                vh = paper.value_history(st_, h.close, fxh)
                if C.is_inr():
                    vh = vh * fxh.reindex(fxh.index.union(vh.index)).ffill().reindex(vh.index)
                d["paper_hist"] = vh
            except Exception:
                pass
    except Exception:
        pass
    d["value_disp"] = (d["paper"]["inr"]["total"] if C.is_inr() and d.get("paper") else _disp(d["value_aed"], d["fx_now"]))
    try:
        from ui import macro_ui as MU

        d["sens"] = MU.sensitivity(list(syms))
    except Exception:
        d["sens"] = None
    try:
        from core import news as N

        d["news"] = N.funnel_scores(list(syms), d["names"])
    except Exception:
        d["news"] = None
    d["replays"], d["shocks"] = _stress_runs(d)
    d["mc"] = _mc(d)
    return d


def _stress_runs(d: dict):
    from core import stress as S

    reps, shocks = [], []
    try:
        for key in S.cfg()["historical"]:
            try:
                reps.append(S.historical_replay(key, d["w"], d["sectors"], d["ctx"]["bench"]))
            except Exception:
                pass
    except Exception:
        pass
    try:
        de = pd.to_numeric(d["ctx"]["res"].fundamentals.get("debt_to_equity", pd.Series(dtype=float)), errors="coerce")
        shocks = S.all_shocks(d["w"], d["inp"].beta, d["sectors"], d["caps"], d["cov"], de)
    except Exception:
        pass
    return reps, shocks


def _mc(d: dict):
    from core import stress as S

    prof = state.get("investor_profile") or {}
    try:
        years = int(S.cfg()["monte_carlo"]["horizon_years"].get(prof.get("horizon", "3-5"), 5))
        topup_aed = float(prof.get("monthly_topup_aed") or 0.0)
        r = d["pr"]
        vol = float(r.std() * math.sqrt(252))
        monthly = (1 + r).resample("ME").prod() - 1
        base = d["value_disp"]
        topup = _disp(topup_aed, d["fx_now"])
        mc = S.monte_carlo(base, years, d["mu"], vol, monthly, topup, None, "bootstrap")
        invested = base + topup * years * 12
        safe = base * (1 + d["ctx"]["rf"]) ** years + topup * years * 12
        return {"mc": mc, "years": years, "invested": invested, "p_beat_rf": float((mc.final >= safe).mean()),
                "topup": topup}
    except Exception:
        return None


def _holdings_rows(d: dict, wide: bool = True) -> tuple[list[list], dict]:
    plan, w = d["plan"], d["w"]
    hold = {h["symbol"]: h for h in plan.get("holdings", [])}
    pv = d.get("paper")
    rc, news, inp = d["rc"], d.get("news"), d["inp"]
    rows, colors = [], {}
    for i, s in enumerate(w.sort_values(ascending=False).index):
        name = _short(d["names"].get(s, s))
        if pv is not None and len(pv["holdings"]) and s in pv["holdings"].index:
            hh = pv["holdings"].loc[s]
            shares = int(hh["shares"])
            val = _m(hh["value_aed"], 0, inr=hh["value_inr"] if C.is_inr() else None)
        else:
            h = hold.get(s, {})
            shares = h.get("shares", "—")
            val = _m(h.get("value_aed"), 0) if h else "—"
        if wide:     # analytics view
            ns = news.at[s, "news_score"] if news is not None and s in news.index else np.nan
            row = [s, name, PCT(w[s]), PCT(inp.mu.get(s)), PCT(float(math.sqrt(d["cov"].at[s, s]))),
                   NUM(inp.beta.get(s)), PCT(rc.at[s, "pct_risk"]), NUM(inp.score.get(s) or np.nan, 0), NUM(ns, 0)]
            if rc.at[s, "pct_risk"] > 1.5 * w[s] and w[s] > .03:
                colors[(i, 6)] = R.RED
            if ns == ns:
                colors[(i, 8)] = R.GREEN if ns >= 55 else R.RED if ns <= 45 else R.SOFT
        else:
            row = [s, name, _sec(d["sectors"].get(s)), str(d["caps"].get(s, "")), PCT(w[s]), str(shares), val]
        rows.append(row)
    return rows, colors


def _alloc_figs(d: dict):
    w = d["w"]
    sec = w.groupby(d["sectors"].map(_sec)).sum().sort_values(ascending=False)
    if len(sec) > 9:
        sec = pd.concat([sec.iloc[:8], pd.Series({"Other": sec.iloc[8:].sum()})])
    capw = w.groupby(d["caps"]).sum().reindex(["Large", "Mid", "Small"]).fillna(0)
    return R.donut([str(x) for x in sec.index], list(sec.values), "By sector", w=3.4, h=2.3), \
        R.hbar(list(capw.index), list(capw.values), "By company size", w=3.4, h=1.6)


def _corr_fig(corr: pd.DataFrame):
    import matplotlib.colors as mc
    import matplotlib.pyplot as plt

    from ui.theme import CORR_RANGE, CORR_SCALE

    n = len(corr)
    cmap = mc.LinearSegmentedColormap.from_list("studio", [(float(p), c) for p, c in CORR_SCALE])
    c = corr.copy().astype(float)
    np.fill_diagonal(c.values, np.nan)
    side = min(6.6, .22 * n + 1.5)
    fig, ax = plt.subplots(figsize=(side + .8, side))
    im = ax.imshow(c.values, cmap=cmap, vmin=CORR_RANGE[0], vmax=CORR_RANGE[1])
    ax.set_xticks(range(n), corr.columns, rotation=90, fontsize=5.4)
    ax.set_yticks(range(n), corr.index, fontsize=5.4)
    ax.grid(False)
    if n <= 26:
        for i in range(n):
            for j in range(n):
                if i != j:
                    v = c.values[i, j]
                    ax.text(j, i, f"{v:.2f}".replace("0.", "."), ha="center", va="center", fontsize=4,
                            color="white" if v > .45 else R.HEX["INK"])
    cb = fig.colorbar(im, ax=ax, fraction=.035, pad=.02)
    cb.ax.tick_params(labelsize=5.6)
    ax.set_title("Correlation of daily returns (5 years)")
    return fig


def _mc_fig(m: dict):
    mc = m["mc"]
    b = mc.bands.copy()
    x = np.arange(len(b)) / 12
    fig, ax = R.fig(7.0, 2.5)
    ax.fill_between(x, b["p5"], b["p95"], color=R.HEX["NAVY"], alpha=.10, lw=0, label="5–95% of outcomes")
    ax.fill_between(x, b["p25"], b["p75"], color=R.HEX["NAVY"], alpha=.20, lw=0, label="25–75%")
    ax.plot(x, b["p50"], color=R.HEX["NAVY"], lw=1.5, label="Median")
    inv = b["p50"].iloc[0] + m["topup"] * np.arange(len(b))
    ax.plot(x, inv, color=R.HEX["GOLD"], lw=1.1, ls="--", label="Money put in")
    R.money_axis(ax, C.prefix())
    ax.set_xlabel("Years from today")
    ax.set_title(f"{len(mc.final):,} simulated futures over {m['years']} years ({_ccy_word()})")
    ax.legend(loc="upper left", ncol=4)
    return fig


def _mc_table(r: R.Report, m: dict) -> None:
    mc = m["mc"]
    rows = []
    for yr in sorted({1, 3, min(5, m["years"]), m["years"]}):
        i = min(yr * 12, len(mc.bands) - 1)
        b = mc.bands.iloc[i]
        inv = mc.bands["p50"].iloc[0] + m["topup"] * i
        rows.append([f"After {yr} year{'s' if yr > 1 else ''}", _fmt_disp(inv), _fmt_disp(b["p5"]), _fmt_disp(b["p25"]),
                     _fmt_disp(b["p50"]), _fmt_disp(b["p75"]), _fmt_disp(b["p95"])])
    r.table(["Horizon", "Put in", "Bad (5%)", "Below par (25%)", "Middle (50%)", "Good (75%)", "Very good (95%)"],
            rows, [1.3, 1, 1, 1.1, 1.1, 1, 1.1], size=7.1, colors={(i, 4): R.NAVY for i in range(len(rows))})


def _replay_rows(d: dict) -> tuple[list[list], dict]:
    INR = C.is_inr()
    rows, cols = [], {}
    for i, rp in enumerate(d["replays"]):
        port = rp.port_inr if INR else rp.port_aed
        loss = port * d["value_disp"]
        row = [rp.label, f"{pd.Timestamp(rp.start):%b %Y} – {pd.Timestamp(rp.end):%b %Y}", SPCT(rp.port_inr),
               SPCT(rp.fx_change), SPCT(rp.port_aed), SPCT(rp.bench_aed), _fmt_disp(loss)]
        rows.append(row)
        cols[(i, 6 if INR else 4)] = R.RED if port < 0 else R.GREEN
    return rows, cols


def _actions(d: dict) -> list[str]:
    out = []
    w, rc = d["w"], d["rc"]
    for s in w.index:
        if rc.at[s, "pct_risk"] > 1.5 * w[s] and w[s] > .03:
            out.append(f"**Review {s}:** {w[s]:.1%} of the money but {rc.at[s, 'pct_risk']:.1%} of the risk. Trimming it "
                       "would lower volatility the most per unit traded.")
    news = d.get("news")
    if news is not None:
        for s, x in news[news["news_red"].astype(str) != ""].iterrows():
            out.append(f"**Read the news on {s}:** {x['news_red']} — “{str(x['news_red_title'])[:90]}”.")
        neg = news[(news["news_score"] <= 42) & (news["news_n"] >= 5)]
        for s, x in neg.iterrows():
            out.append(f"**Negative coverage on {s}:** news score {x['news_score']:.0f}/100 from {int(x['news_n'])} "
                       "articles. Check whether the story has changed.")
    lim = (state.get("investor_profile") or {}).get("constraints") or {}
    secw = w.groupby(d["sectors"]).sum()
    cap = float(lim.get("max_sector_weight", .30))
    for s, v in secw.items():
        if v >= .9 * cap:
            out.append(f"**Sector near its limit:** {_sec(s)} is {v:.0%} of the portfolio (limit {cap:.0%}). New money "
                       "should go elsewhere.")
    if not journey.get("stress"):
        out.append("**Run the Stress Tests page** so the decision checklist records your answer to the worst case.")
    if not journey.get("backtest"):
        out.append("**Run the Backtest** to see how the method would have done after costs and NRI tax.")
    return out or ["No action needed: weights, risk, news and limits are all within their bands."]


# ═════════════════════════════════════════════════════════════════════════════
# 2. PORTFOLIO REPORT
# ═════════════════════════════════════════════════════════════════════════════

def _portfolio_takeaways(d: dict) -> list[str]:
    w, rc, h, bh = d["w"], d["rc"], d["hist"], d["bhist"]
    ctx = d["ctx"]
    out = [f"**Return and risk:** expected {PCT(d['mu'])} a year with {PCT(d['vol'])} volatility (Sharpe "
           f"{NUM((d['mu'] - ctx['rf']) / d['vol'] if d['vol'] else np.nan)}). Over the past 5 years these weights "
           f"returned {PCT(h['cagr'])} a year in {_ccy_word()} against {PCT(bh['cagr'])} for the {d['bname']} "
           f"(in-sample, so flattering)."]
    top5 = float(w.sort_values(ascending=False).head(5).sum())
    secw = w.groupby(d["sectors"]).sum().sort_values(ascending=False)
    out.append(f"**Concentration:** {len(w)} holdings; the top 5 are {top5:.0%} of the money. Largest sector: "
               f"{_sec(secw.index[0])} at {secw.iloc[0]:.0%}. The stocks behave like about {d['enb']:.1f} "
               f"independent bets.")
    top = rc["pct_risk"].idxmax()
    out.append(f"**Biggest risk source:** {top}, with {w[top]:.1%} of the money but {rc.at[top, 'pct_risk']:.1%} "
               f"of the risk. Diversification ratio {d['dr']:.2f}: holding them together cuts risk by about "
               f"{1 - 1 / d['dr']:.0%}.")
    f = d["fund"]
    try:
        pe = f["pe"].where(f["pe"] > 0)
        wpe = 1 / float((w.reindex(pe.dropna().index) / pe.dropna()).sum() / w.reindex(pe.dropna().index).sum())
        roe = float((f["roe"] * w).sum() / w.reindex(f["roe"].dropna().index).sum())
        out.append(f"**Quality and price:** weighted P/E {wpe:.1f} (harmonic) and weighted ROE {roe:.1%}.")
    except Exception:
        pass
    if d["replays"]:
        worst = min(d["replays"], key=lambda x: x.port_inr if C.is_inr() else x.port_aed)
        v = worst.port_inr if C.is_inr() else worst.port_aed
        out.append(f"**Worst case seen:** a replay of {worst.label} would have cost {PCT(v)} "
                   f"({_fmt_disp(v * d['value_disp'])}) versus {PCT(worst.bench_aed)} for the benchmark in AED.")
    if d.get("mc"):
        m = d["mc"]
        out.append(f"**Range of outcomes:** in {m['years']} years the middle outcome is "
                   f"{_fmt_disp(float(m['mc'].bands['p50'].iloc[-1]))}; {m['mc'].prob_loss:.0%} chance of ending below "
                   f"the money put in.")
    news = d.get("news")
    if news is not None and len(news):
        wn = float((news["news_score"] * w.reindex(news.index)).sum() / w.reindex(news.index).sum())
        red = news[news["news_red"].astype(str) != ""]
        out.append(f"**News:** weighted news score {wn:.0f}/100" + (f"; red flags on {', '.join(red.index)}." if len(red)
                                                                   else "; no red flags."))
    return out


def portfolio_report() -> bytes | None:
    from core import macro_factors as MF
    from core import risk as RK
    from core import strategy as STR

    d = _portfolio_data()
    if d is None:
        return None
    plan, ctx, w = d["plan"], d["ctx"], d["w"]
    pv = d.get("paper")
    INR = C.is_inr()
    theme = ctx["theme"]["label"]
    r = R.Report("Portfolio report", "Portfolio report", _ccy_note())
    r.cover("Portfolio report", f"{theme} · {ctx['risk']} risk profile · built with "
                                f"{plan.get('method_label', '')} · benchmark {d['bname']}", _name(),
            [("Value", _fmt_disp(d["value_disp"])), ("Holdings", str(len(w))), ("Expected return", PCT(d["mu"])),
             ("Volatility", PCT(d["vol"]))])
    r.contents(f"A full analysis of the **{len(w)}-stock {theme}** portfolio: what it owns, how it has behaved, where "
               "its risk comes from, how it holds up under stress, what the news says, and what to do next.")

    # 01 executive summary
    r.section("Executive summary", "01 · The portfolio today", new_page=True)
    r.takeaways("Key takeaways", _portfolio_takeaways(d))
    r.kpis([("Expected return", PCT(d["mu"]), "a year, model estimate"), ("Volatility", PCT(d["vol"]), "a year"),
            ("Sharpe ratio", NUM((d["mu"] - ctx["rf"]) / d["vol"] if d["vol"] else np.nan), f"at {ctx['rf']:.1%} risk-free"),
            ("Beta", NUM(d["beta"]), f"vs {d['bname']}"),
            ("Diversification ratio", NUM(d["dr"]), "higher = more diversified"),
            ("Independent bets", NUM(d["enb"], 1), f"from {len(w)} holdings"),
            ("Average correlation", NUM(d["avgc"]), "between pairs"),
            ("Largest position", PCT(float(w.max())), str(w.idxmax()))])
    r.sub("Allocation at a glance")
    r.charts_row(list(_alloc_figs(d)))
    if pv:
        I = pv["inr"]
        r.sub("Paper portfolio performance")
        r.kpis([("Value now", _m(pv["total_aed"], 0, inr=I["total"] if INR else None), "holdings + cash"),
                ("Invested", _m(pv["invested_aed"], 0, inr=I["invested"] if INR else None), "money put in"),
                ("Profit / loss", _m(pv["total_pnl"], 0, inr=I["pnl"] if INR else None),
                 PCT(I["return"] if INR else pv["total_return"])),
                ("Costs + tax paid", _m(pv["costs_aed"] + pv["taxes_aed"], 0, inr=(I["costs"] + I["taxes"]) if INR else None),
                 "charges, spread, TDS")])
        if not INR:
            r.callout("Where the dirham profit came from",
                      f"Share prices: **{_m(pv['price_effect'], 0)}**  ·  Rupee vs dirham: **{_m(pv['fx_effect'], 0)}**"
                      f"  ·  Realised (after tax): **{_m(pv['realised_net'], 0)}**.")
        else:
            r.note("The INR view excludes currency movement; switch to AED for the price vs currency split.")
        vh = d.get("paper_hist")
        hh = pv["holdings"]
        figs = []
        if vh is not None and len(vh) > 2:
            fig, ax = R.fig(3.4, 2.1)
            ax.plot(vh.index, vh, color=R.HEX["NAVY"], lw=1.3)
            ax.fill_between(vh.index, vh, vh.min() * .98, color=R.HEX["NAVY"], alpha=.07)
            R.money_axis(ax, C.prefix())
            ax.tick_params(axis="x", rotation=30)
            ax.set_title("Paper portfolio value")
            figs.append(fig)
        if len(hh):
            col = "unrealised_inr" if INR else "unrealised"
            top = hh[col].sort_values(key=abs, ascending=False).head(8).sort_values(ascending=False)
            fig, ax = R.fig(3.4, 2.1)
            ax.barh(top.index[::-1], top.values[::-1], color=[R.HEX["GREEN"] if v >= 0 else R.HEX["RED"]
                                                               for v in top.values[::-1]], height=.6)
            R.money_axis(ax, C.prefix(), "x")
            ax.grid(axis="y", visible=False)
            ax.set_title("Biggest gains and losses")
            figs.append(fig)
        if figs:
            r.charts_row(figs)

    # 02 holdings
    r.section("Holdings and characteristics", "02 · What you own", new_page=True)
    rows, colors = _holdings_rows(d, wide=False)
    r.table(["Stock", "Company", "Sector", "Cap", "Weight", "Shares", f"Value ({C.code()})"], rows,
            [1.3, 2.6, 1.8, .7, .8, .7, 1.2], align=["L", "L", "L", "L", "R", "R", "R"], size=7, colors=colors)
    rows, colors = _holdings_rows(d, wide=True)
    r.sub("What each holding brings")
    r.table(["Stock", "Company", "Weight", "Expected return", "Volatility", "Beta", "Share of risk", "Screen score",
             "News score"], rows, [1.3, 2.6, .8, 1, .9, .7, .9, .9, .9],
            align=["L", "L", "R", "R", "R", "R", "R", "R", "R"], size=7, colors=colors)
    r.note("Expected return = model estimate (shrunk history blended with CAPM). Share of risk in red = more than 1.5× "
           "the money share. Screen score = the funnel's composite (0–100). News score: green ≥ 55, red ≤ 45.")
    f = d["fund"]
    try:
        pe = f["pe"].where(f["pe"] > 0).dropna()
        wpe = 1 / float((w.reindex(pe.index) / pe).sum() / w.reindex(pe.index).sum())
        wavg = lambda c: float((f[c] * w).sum() / w.reindex(f[c].dropna().index).sum())  # noqa: E731
        sw = w.sort_values(ascending=False)
        r.sub("Portfolio characteristics")
        r.table(["Measure", "Value", "Measure", "Value"],
                [["Weighted P/E (harmonic)", NUM(wpe, 1), "Top 5 holdings", PCT(float(sw.head(5).sum()))],
                 ["Weighted P/B", NUM(wavg("pb"), 2), "Top 10 holdings", PCT(float(sw.head(10).sum()))],
                 ["Weighted ROE", PCT(wavg("roe")), "Effective number of stocks (1/HHI)", NUM(d["summ"]["effective_n"], 1)],
                 ["Weighted dividend yield", PCT(wavg("dividend_yield"), 2), "Sectors", str(d["sectors"].nunique())],
                 ["Weighted revenue growth", PCT(wavg("revenue_growth")), "Large / mid / small cap",
                  " / ".join(PCT(float(w[d["caps"] == c].sum()), 0) for c in ("Large", "Mid", "Small"))],
                 ["Weighted debt / equity", NUM(wavg("debt_to_equity"), 2), "Median market cap",
                  C.big(float(f["market_cap"].median()), d["fx_now"])]],
                [2.2, 1, 2.4, 1.2], align=["L", "R", "L", "R"], size=7.3)
    except Exception:
        pass

    # 03 history
    r.section("Historical behaviour", "03 · How these weights would have done",
              f"Today's weights applied to the last 5 years of prices, in {_ccy_word()}. This is in-sample (the stocks "
              "were chosen knowing their past), so it flatters; the walk-forward backtest in section 05 is the honest "
              "test.", new_page=True)
    pv_ = (1 + d["pr"].dropna()).cumprod()
    bv_ = (1 + d["br"].dropna()).cumprod()
    r.chart(_growth_fig({"These weights": pv_, d["bname"]: bv_}, f"Growth of 100 in {_ccy_word()}", h=2.2))
    r.chart(_dd_fig({"Portfolio": pv_, d["bname"]: bv_}, "Drawdown from the previous peak", h=1.6))
    h, bh = d["hist"], d["bhist"]
    rows = [["Return a year (CAGR)", PCT(h["cagr"]), PCT(bh["cagr"])], ["Volatility", PCT(h["vol"]), PCT(bh["vol"])],
            ["Sharpe ratio", NUM(h["sharpe"]), NUM(bh["sharpe"])], ["Sortino ratio", NUM(h["sortino"]), NUM(bh["sortino"])],
            ["Maximum drawdown", PCT(h["maxdd"]), PCT(bh["maxdd"])], ["Best month", PCT(h["best"]), PCT(bh["best"])],
            ["Worst month", PCT(h["worst"]), PCT(bh["worst"])], ["Positive months", PCT(h["pos"], 0), PCT(bh["pos"], 0)],
            ["Daily VaR 95%", PCT(h["var95"], 2), PCT(bh["var95"], 2)],
            ["Beta (regression)", NUM(d["summ"]["beta_regression"]), "1.00"],
            ["Jensen's alpha", PCT(d["summ"]["alpha"]), "—"]]
    r.sub("Statistics: portfolio versus benchmark")
    r.table(["Measure", "Portfolio", d["bname"]], rows, [2.4, 1, 1], size=7.4)
    _cal_table(r, {"Portfolio": d["pr"], d["bname"]: d["br"]})

    # 04 risk
    r.section("Where the risk comes from", "04 · Risk decomposition",
              "Risk contribution = each stock's share of total portfolio volatility (weight × its covariance with the "
              "portfolio). A stock whose risk share is far above its money share deserves a look.", new_page=True)
    rc = d["rc"]
    top = rc["pct_risk"].sort_values(ascending=False).head(12)
    fig, ax = R.fig(7.0, 2.4)
    x = np.arange(len(top))
    ax.bar(x - .2, w.reindex(top.index), .4, color=R.HEX["GOLD"], label="Share of money")
    ax.bar(x + .2, top.values, .4, color=R.HEX["NAVY"], label="Share of risk")
    ax.set_xticks(x, top.index, rotation=40, ha="right")
    R.pct_axis(ax)
    ax.legend(loc="upper right")
    ax.set_title("Money versus risk: the 12 biggest risk contributors")
    r.chart(fig)
    sw = pd.DataFrame({"w": w, "risk": rc["pct_risk"], "sec": d["sectors"].map(_sec)}).groupby("sec").sum() \
        .sort_values("risk", ascending=False)
    r.sub("Risk by sector")
    r.table(["Sector", "Share of money", "Share of risk", "Risk ÷ money"],
            [[s_, PCT(x_["w"]), PCT(x_["risk"]), NUM(x_["risk"] / x_["w"] if x_["w"] else np.nan)]
             for s_, x_ in sw.iterrows()], [2.4, 1, 1, 1], size=7.2,
            colors={(i, 3): R.RED for i, (_, x_) in enumerate(sw.iterrows()) if x_["w"] and x_["risk"] / x_["w"] > 1.25})
    try:
        vt = RK.var_table(d["pr"].dropna(), d["value_disp"])
        vrows = [[x_["Method"], x_["Confidence"], PCT(x_["VaR %"], 2), _fmt_disp(abs(x_["VaR AED"])),
                  PCT(x_["ES %"], 2), _fmt_disp(abs(x_["ES AED"]))] for _, x_ in vt.iterrows()]
        r.sub("One-day value at risk")
        r.table(["Method", "Confidence", "VaR %", "VaR", "Expected shortfall %", "Expected shortfall"], vrows,
                [1.8, .9, .8, 1, 1.3, 1.2], align=["L", "L", "R", "R", "R", "R"], size=7.2)
        r.note(f"On a portfolio worth {_fmt_disp(d['value_disp'])}. Expected shortfall = the average loss on the days "
               "worse than the VaR.")
    except Exception:
        pass
    risk_j = journey.get("risk")
    if risk_j and risk_j.get("findings"):
        r.sub("Risk findings")
        r.flags([tuple(x_) for x_ in risk_j["findings"]])
    r.chart(_corr_fig(d["corr"]), width=r.W * .92,
            caption="Navy = moves opposite, cream = unrelated, red = moves together. Values printed for up to 26 stocks.")
    c = d["corr"].where(~np.eye(len(d["corr"]), dtype=bool)).stack()
    c = c[c.index.get_level_values(0) < c.index.get_level_values(1)].sort_values()
    if len(c) > 4:
        r.sub("Most and least related pairs")
        hi_, lo_ = c.tail(5)[::-1], c.head(5)
        r.table(["Moves most together", "Correlation", "Moves least together", "Correlation"],
                [[f"{a[0]} · {a[1]}", NUM(av), f"{b_[0]} · {b_[1]}", NUM(bv)]
                 for (a, av), (b_, bv) in zip(hi_.items(), lo_.items())], [2, .8, 2, .8], align=["L", "R", "L", "R"],
                size=7.2)

    # 05 stress
    r.section("Stress tests and backtest", "05 · When markets turn",
              "Historical replays apply each crisis's actual moves to today's holdings (sector proxies where a stock "
              "was not listed). Hypothetical shocks apply sector and beta-based moves.", new_page=True)
    if d["replays"]:
        rows, cols = _replay_rows(d)
        r.sub("Historical crises replayed")
        r.table(["Scenario", "Period", "Portfolio in ₹", "Rupee vs AED", "Portfolio in AED", "Benchmark in AED",
                 f"Gain / loss ({C.code()})"], rows, [2, 1.6, .9, .9, .9, .9, 1.1], size=6.9, colors=cols, neg_red=True,
                align=["L", "L", "R", "R", "R", "R", "R"])
    if d["shocks"]:
        r.sub("Hypothetical shocks")
        rows = [[s_.label, s_.kind, SPCT(s_.port_inr), SPCT(s_.fx_change), SPCT(s_.port_aed),
                 _fmt_disp((s_.port_inr if INR else s_.port_aed) * d["value_disp"])] for s_ in d["shocks"]]
        r.table(["Shock", "Type", "Portfolio in ₹", "Rupee vs AED", "Portfolio in AED", f"Gain / loss ({C.code()})"],
                rows, [2.6, 1.1, .9, .9, .9, 1.1], size=6.9, neg_red=True, align=["L", "L", "R", "R", "R", "R"])
    if d.get("mc"):
        r.sub("Monte Carlo: the range of possible futures", keep=105)
        r.chart(_mc_fig(d["mc"]))
        _mc_table(r, d["mc"])
        m = d["mc"]
        r.note(f"{m['mc'].prob_loss:.0%} chance of ending below the money put in; {m['p_beat_rf']:.0%} chance of beating "
               f"the {ctx['rf']:.1%} risk-free rate. Bootstrap of historical months, re-centred on the expected return.")
    b_ = journey.get("backtest")
    if b_:
        r.sub("Walk-forward backtest (the honest test)")
        r.kpis([("Return a year", PCT(b_.get("cagr")), f"benchmark {PCT(b_.get('bench_cagr'))}"),
                ("Sharpe ratio", NUM(b_.get("sharpe")), f"benchmark {NUM(b_.get('bench_sharpe'))}"),
                ("Worst fall", PCT(b_.get("max_dd")), "peak to trough"),
                ("Period", f"{float(b_.get('years') or 0):.1f} years", "after all costs and NRI tax")])
        r.note("Re-runs the whole method from scratch at each rebalance using only information available then. Uses "
               "today's Nifty 500 list, which flatters results (survivorship bias).")

    # 06 news
    news = d.get("news")
    if news is not None and len(news):
        r.section("News and sentiment", "06 · What the headlines say",
                  "Each holding's news score (0–100, 50 = neutral) from the last 30 days of headlines, with red-flag "
                  "events. The score tilts the funnel's ranking by up to 10%.", new_page=True)
        nn = news.join(pd.Series(w, name="w")).sort_values("news_score", ascending=False)
        wn = float((nn["news_score"] * nn["w"]).sum() / nn["w"].sum())
        r.kpis([("Weighted news score", f"{wn:.0f}/100", "by portfolio weight"),
                ("Positive stories", str(int((nn["news_label"] == "Positive").sum())), "holdings"),
                ("Negative stories", str(int((nn["news_label"] == "Negative").sum())), "holdings"),
                ("Red flags", str(int((nn["news_red"].astype(str) != "").sum())), "holdings to review")])
        cols = {}
        rows = []
        for i, (s_, x_) in enumerate(nn.iterrows()):
            rows.append([s_, _short(d["names"].get(s_, s_))[:30], PCT(x_["w"]), NUM(x_["news_score"], 0),
                         x_["news_label"], str(int(x_["news_n"])), x_["news_red"] or "—"])
            cols[(i, 3)] = R.GREEN if x_["news_score"] >= 55 else R.RED if x_["news_score"] <= 45 else R.SOFT
        r.table(["Stock", "Company", "Weight", "Score", "Mood", "Articles", "Red flags"], rows,
                [1.2, 2.4, .7, .6, 1, .7, 2.2], align=["L", "L", "R", "R", "L", "R", "L"], size=6.9, colors=cols)

    # 07 macro
    sens = d.get("sens")
    if sens is not None:
        betas, tstats, _ = sens
        imp = MF.standard_impacts(betas)
        ww = d["w"].reindex(imp.index).fillna(0)
        port = (imp.mul(ww, axis=0)).sum()
        r.section("Macro sensitivity", "07 · Rupee, oil, rates and gold",
                  "Estimated effect of a standard shock on each holding, beyond the market (monthly regression, "
                  "5 years). Bold colours = statistically meaningful (|t| ≥ 1.2); grey = weak link, treat as noise.",
                  new_page=True)
        labels = {t: MF.FACTORS[t][3] for t in imp.columns}
        rows, cols = [], {}
        for i, s_ in enumerate(imp.index):
            row_ = [s_]
            for j, t in enumerate(imp.columns):
                v = imp.at[s_, t]
                weak = abs(tstats.at[s_, t]) < 1.2 if t in tstats.columns else True
                row_.append(SPCT(v))
                cols[(i, j + 1)] = R.MUTED if weak else (R.GREEN if v > 0 else R.RED)
            rows.append(row_)
        rows.append(["Portfolio", *[SPCT(port[t]) for t in imp.columns]])
        cols.update({(len(rows) - 1, j + 1): R.NAVY for j in range(len(imp.columns))})
        r.table(["Stock", *[labels[t][:1].upper() + labels[t][1:] for t in imp.columns]], rows,
                [1.2] + [1] * len(imp.columns), size=6.9, colors=cols, total_last=True)
        biggest = port.abs().idxmax()
        r.note(f"The portfolio is most exposed to **{labels[biggest]}**: about {SPCT(port[biggest])} beyond the market.")

    # 08 strategy + actions
    r.section("Strategy, rules and next steps", "08 · Keeping it on track", new_page=True)
    rows = [[x_["Element"], x_["Default for you"], x_["In force now"] + (" ✎" if x_["Changed"] else "")]
            for x_ in STR.summary(ctx["risk"], (state.get("investor_profile") or {}).get("constraints"))]
    r.sub("Strategy in force")
    r.table(["Element", "Default for your profile", "In force"], rows, [2.4, 1.6, 1.6], align=["L", "L", "L"], size=7.2)
    r.takeaways("Suggested actions", _actions(d), color=R.BURGUNDY)

    r.disclaimer(["Expected returns blend shrunk history with CAPM; risk uses Ledoit–Wolf covariance of 5 years of "
                  "daily returns. Both are estimates.",
                  "Stress replays and Monte Carlo are recomputed for this report; the backtest comes from its last run "
                  f"({str((journey.get('backtest') or {}).get('_at', 'not run'))[:10]}).",
                  "News scores come from automated headline sentiment and can misread context."])
    return r.output_bytes()


# ═════════════════════════════════════════════════════════════════════════════
# 3. CLIENT REPORT
# ═════════════════════════════════════════════════════════════════════════════

def _why(d: dict, s: str) -> str:
    f = d["fund"].loc[s] if s in d["fund"].index else {}
    bits = []
    try:
        if f.get("roe") == f.get("roe") and f.get("roe") is not None and f["roe"] >= .15:
            bits.append(f"high return on equity ({f['roe']:.0%})")
        if f.get("revenue_growth") == f.get("revenue_growth") and f.get("revenue_growth") is not None \
                and f["revenue_growth"] >= .12:
            bits.append(f"sales growing {f['revenue_growth']:.0%}")
        if f.get("debt_to_equity") == f.get("debt_to_equity") and f.get("debt_to_equity") is not None \
                and f["debt_to_equity"] < .3:
            bits.append("little debt")
    except Exception:
        pass
    beta = d["inp"].beta.get(s)
    if beta is not None and beta == beta and beta < .8:
        bits.append("calmer than the market")
    sc = d["inp"].score.get(s) if hasattr(d["inp"], "score") else None
    if sc is not None and sc == sc and sc >= 75:
        bits.append(f"top screening score ({sc:.0f}/100)")
    if not bits:
        bits.append("adds diversification")
    return "; ".join(bits[:3]).capitalize()


def _costs_example(d: dict) -> list[list]:
    from core import costs_tax as CT

    fx = d["fx_now"]
    amt_aed = d["value_aed"]
    per = amt_aed * fx * d["w"]
    buy = sum(CT.trade_cost_inr(v, "buy", d["caps"].get(s) == "Small").total for s, v in per.items())
    sell = sum(CT.trade_cost_inr(v, "sell", d["caps"].get(s) == "Small").total for s, v in per.items())
    spread = amt_aed * CT.fx_spread() * fx
    tot = buy + sell + spread
    to = lambda inr: _fmt_disp(inr if C.is_inr() else inr / fx)  # noqa: E731
    base = amt_aed * fx
    return [["Converting dirhams to rupees (bank spread)", to(spread), PCT(spread / base, 2)],
            ["Buying all holdings (brokerage, STT, fees, stamp duty, GST, slippage)", to(buy), PCT(buy / base, 2)],
            ["Selling everything later (same charges)", to(sell), PCT(sell / base, 2)],
            ["Total round trip", to(tot), PCT(tot / base, 2)]]


def client_report() -> bytes | None:
    from core import costs_tax as CT
    from core.profile import HORIZONS, OBJECTIVES
    from core.themes import themes

    prof = state.get("investor_profile") or {}
    d = _portfolio_data()
    if d is None:
        return None
    plan, ctx, w = d["plan"], d["ctx"], d["w"]
    pv = d.get("paper")
    INR = C.is_inr()
    name = prof.get("name") or "Investor"
    first = name.split()[0]
    goal_ccy = prof.get("goal_currency", "AED")
    hz = HORIZONS.get(prof.get("horizon", "3-5"), "")
    r = R.Report(f"Client report — {name}", "Client report", _ccy_note())
    r.cover("Your investment plan", f"{ctx['theme']['label']} · {ctx['risk']} risk profile · {hz} horizon", name,
            [("Amount", _fmt_disp(d["value_disp"])), ("Risk profile", ctx["risk"]), ("Holdings", str(len(w))),
             ("Expected return", PCT(d["mu"]))])
    r.contents("Your plan in plain English: what you asked for, what we recommend and why, the range of outcomes to "
               "expect, what it costs, and how we will look after it.")

    r.section(f"Dear {first},", "A note before you read", new_page=True)
    r.para(f"This report sets out the Indian equity portfolio we built for you from your answers: what you asked for, "
           f"what we recommend and why, how it might behave in good and bad years, what it costs, and how we will keep "
           f"it on track. Your goal is measured in **{goal_ccy}**. " +
           ("Figures are shown in dirhams, so they include the effect of the rupee's moves." if not INR else
            "Figures are shown in rupees, which leaves out the rupee's movement against the dirham.") +
           " Everything here is a paper (simulated) portfolio — no real money has moved.")

    # 01 plan on a page
    r.section("Your plan on one page", "01 · The short version")
    m = d.get("mc")
    pts = [f"**What you own:** {len(w)} Indian companies chosen for the {ctx['theme']['label']} theme, spread across "
           f"{d['sectors'].nunique()} sectors; no single stock is more than {PCT(float(w.max()), 0)} of the money.",
           f"**What to expect:** about **{PCT(d['mu'])} a year** on average, but a normal year could land anywhere "
           f"between {PCT(d['mu'] - d['vol'])} and {PCT(d['mu'] + d['vol'])}."]
    if m:
        b = m["mc"].bands.iloc[-1]
        pts.append(f"**In {m['years']} years:** you would put in {_fmt_disp(m['invested'])}; the middle outcome is "
                   f"**{_fmt_disp(b['p50'])}**, a bad case {_fmt_disp(b['p5'])} and a good case {_fmt_disp(b['p95'])}. "
                   f"Chance of ending below what you put in: **{m['mc'].prob_loss:.0%}**.")
    if d["replays"]:
        worst = min(d["replays"], key=lambda x: x.port_inr if INR else x.port_aed)
        v = worst.port_inr if INR else worst.port_aed
        pts.append(f"**The worst case we tested:** if {worst.label} happened again, the portfolio could fall about "
                   f"**{PCT(abs(v), 0)}** ({_fmt_disp(v * d['value_disp'])}) before recovering.")
    pts.append(f"**Costs:** about {_costs_example(d)[-1][2]} of the amount for a full buy-and-sell round trip, plus "
               "tax on profits deducted when you sell.")
    r.takeaways("Your plan in five points", pts)
    k = [("Amount", _fmt_disp(d["value_disp"]), "invested"), ("Expected return", PCT(d["mu"]), "a year, estimate"),
         ("Typical swing", f"±{PCT(d['vol'])}", "in a normal year")]
    if m:
        k.append(("Chance of a loss", PCT(m["mc"].prob_loss, 0), f"after {m['years']} years"))
    r.kpis(k)

    # 02 profile
    r.section("What you told us", "02 · Your profile")
    obj = OBJECTIVES.get(prof.get("objective", "growth"), ("Growth", ""))
    rows = [("Country of residence", prof.get("country", "—")), ("Account type", prof.get("account_type", "NRE") +
             (" (repatriable)" if prof.get("account_type", "NRE") == "NRE" else " (non-repatriable)")),
            ("Amount to invest", _m(prof.get("amount_aed", ctx["amount"]), 0)),
            ("Monthly top-up", _m(prof.get("monthly_topup_aed") or 0, 0)),
            ("Goal currency", goal_ccy), ("Objective", f"{obj[0]} — {obj[1]}"), ("Time horizon", hz or "—"),
            ("Risk score", f"{prof.get('risk_score', '—')}/100 → {prof.get('computed_profile', ctx['risk'])}"),
            ("Risk profile used", ctx["risk"] + (f" (changed by you: {prof.get('override_reason')})"
                                                 if prof.get("risk_profile") != prof.get("computed_profile") and
                                                 prof.get("override_reason") else "")),
            ("Money you may need", f"{_m(prof.get('liquidity_aed') or 0, 0)} — {prof.get('liquidity_when', 'Not expected')}"),
            ("Theme", themes().get(prof.get("theme", ctx["theme_key"]), ctx["theme"])["label"])]
    r.kv(rows)
    cons = (state.get("investor_profile") or {}).get("constraints") or {}
    if cons:
        r.note("Your limits: up to " + ", ".join(
            x for x in [f"{cons['max_weight']:.0%} in one stock" if "max_weight" in cons else "",
                        f"{cons['max_sector_weight']:.0%} in one sector" if "max_sector_weight" in cons else "",
                        f"{cons['max_smallcap']:.0%} in small companies" if "max_smallcap" in cons else ""] if x) + ".")

    # 03 recommendation
    r.section("What we recommend", "03 · Your portfolio", new_page=True)
    r.callout(f"{plan.get('method_label', '')} · {len(w)} stocks",
              f"We screened about 2,600 NSE companies through 106 checkpoints, kept those that fit your theme and risk "
              f"profile, read the latest news on the leaders, then chose the mix with "
              f"**{plan.get('method_label', '')}**. Expected return **{PCT(d['mu'])} a year** with typical "
              f"swings of **±{PCT(d['vol'])}**.")
    r.sub("Why the largest holdings are there")
    top = w.sort_values(ascending=False).head(10)
    r.table(["Stock", "Company", "Weight", "Why it's in"],
            [[s, _short(d["names"].get(s, s)), PCT(top[s]), _why(d, s)] for s in top.index],
            [1.2, 2.4, .7, 4], align=["L", "L", "R", "L"], size=7.2)
    rows, colors = _holdings_rows(d, wide=False)
    r.sub("All holdings")
    r.table(["Stock", "Company", "Sector", "Cap", "Weight", "Shares", f"Value ({C.code()})"], rows,
            [1.3, 2.5, 1.7, .7, .8, .7, 1.2], align=["L", "L", "L", "L", "R", "R", "R"], size=7, colors=colors)
    r.charts_row(list(_alloc_figs(d)))

    if pv:
        I = pv["inr"]
        r.section("Your portfolio today", "04 · Paper portfolio")
        r.kpis([("Value now", _m(pv["total_aed"], 0, inr=I["total"] if INR else None), "holdings + cash"),
                ("You put in", _m(pv["invested_aed"], 0, inr=I["invested"] if INR else None), "total deposits"),
                ("Gain / loss", _m(pv["total_pnl"], 0, inr=I["pnl"] if INR else None), PCT(I["return"] if INR else pv["total_return"])),
                ("Cash", _m(pv["cash_aed"], 0, inr=I["cash"] if INR else None), "not yet invested")])
        if not INR:
            r.para(f"Of the dirham gain or loss, **{_m(pv['price_effect'], 0)}** came from share prices and "
                   f"**{_m(pv['fx_effect'], 0)}** from the rupee's move against the dirham.")

    # 05 outcomes
    r.section("What could happen", "05 · Good years and bad years", new_page=True)
    if m:
        r.para(f"We simulated {len(m['mc'].final):,} possible futures using the portfolio's own history of monthly "
               f"returns. The darker band is where half the outcomes land; the lighter band covers nine in ten.")
        r.chart(_mc_fig(m))
        _mc_table(r, m)
    if d["replays"]:
        r.sub("If a past crisis happened again")
        rows = [[rp.label, f"{pd.Timestamp(rp.start):%b %Y} – {pd.Timestamp(rp.end):%b %Y}",
                 SPCT(rp.port_inr if INR else rp.port_aed),
                 _fmt_disp((rp.port_inr if INR else rp.port_aed) * d["value_disp"])] for rp in d["replays"]]
        r.table(["What happened", "When", "Your portfolio", f"In {C.code()}"], rows, [2.6, 1.8, 1, 1.2], size=7.2,
                neg_red=True, align=["L", "L", "R", "R"])
    if not INR:
        r.callout("The rupee matters to you",
                  "Your shares are priced in rupees but your goal is in dirhams. When the rupee weakens, your dirham "
                  "value falls even if share prices don't move. Over the long run the rupee has weakened by about "
                  "2–4% a year against the dirham; that is already in the numbers above.")
    b_ = journey.get("backtest")
    if b_:
        r.sub("How the approach would have done")
        r.kpis([("Return a year", PCT(b_.get("cagr")), f"benchmark {PCT(b_.get('bench_cagr'))}"),
                ("Sharpe ratio", NUM(b_.get("sharpe")), f"benchmark {NUM(b_.get('bench_sharpe'))}"),
                ("Worst fall", PCT(b_.get("max_dd")), "peak to trough"),
                ("Period", f"{float(b_.get('years') or 0):.1f} years", "after all costs and NRI tax")])
        r.note("This re-runs the whole method as if you had started years ago, using only information available at "
               "each date. It uses today's Nifty 500 list, which flatters results (survivorship bias).")
    r.para("Equities can fall sharply. If a fall of the size shown above would make you sell, tell us — a calmer "
           "strategy is one click away on the Build page.", size=8.4)

    # 06 costs and taxes
    r.section("Costs and taxes for NRIs", "06 · What you pay", new_page=True)
    r.sub(f"Costs on your {_fmt_disp(d['value_disp'])}")
    r.table(["Item", "Amount", "% of amount"], _costs_example(d), [4, 1.2, 1], size=7.4, total_last=True)
    tx = load_yaml("tax_and_costs")["tax"]
    gain = d["value_aed"] * d["fx_now"] * .10
    st_tax = gain * CT.effective_stcg_rate()
    lt_tax = max(gain - tx["ltcg"]["annual_exemption_inr"], 0) * tx["ltcg"]["rate"] * (1 + tx["cess"])
    to = (lambda inr: _fmt_disp(inr if INR else inr / d["fx_now"]))
    r.sub("Tax on a 10% profit — an example")
    r.table(["If you sell after…", "Profit", "Tax deducted (TDS)", "Rate"],
            [[f"Up to {tx['holding_period_months_for_lt']} months (short-term)", to(gain), to(st_tax),
              PCT(CT.effective_stcg_rate())],
             [f"More than {tx['holding_period_months_for_lt']} months (long-term)", to(gain), to(lt_tax),
              f"{tx['ltcg']['rate']:.1%} above ₹{tx['ltcg']['annual_exemption_inr'] / 1e5:.2f} lakh"]],
            [2.8, 1.1, 1.2, 1.6], size=7.4)
    r.bullets(["Every figure in this report already includes brokerage, STT, exchange and SEBI fees, stamp duty, GST, "
               "slippage and the currency spread.",
               "Holding for more than a year usually cuts the tax sharply, which is why we only trade when the benefit "
               "beats the cost and the tax.",
               "The UAE has no personal income tax, so you may be able to claim refunds of excess TDS in India — ask "
               "a tax adviser. These rules are simplified here."])

    # 07 monitoring
    r.section("How we look after it", "07 · Monitoring and rebalancing")
    mo = __import__("core.strategy", fromlist=["x"]).portfolio_cfg()["monitoring"]
    r.bullets([f"We check the portfolio {str(prof.get('monitoring', 'weekly')).lower()}.",
               f"A stock is traded only if its weight drifts more than ±{mo['band_rel']:.0%} of its target (or "
               f"±{mo['band_abs']:.0%} points) **and** the expected benefit beats every cost and tax.",
               f"No more than {mo['max_turnover']:.0%} of the portfolio is traded in a single check.",
               "We read the news on every holding: a red flag (fraud, regulator action, default, a CEO or auditor "
               "leaving) is raised for you to review.",
               "We also watch for rising risk and rising correlation, and remind you to review your notes."])
    acts = [a for a in _actions(d) if not a.startswith("**Run")]
    if acts and not acts[0].startswith("No action"):
        r.takeaways("Things to look at now", acts[:6], color=R.BURGUNDY)

    steps = dict(journey.all_steps())
    if "plan" not in steps and plan.get("holdings"):
        steps["plan"] = {"_at": str(plan.get("_at") or plan.get("created_at") or "")}
    if "profile" not in steps and prof.get("risk_profile"):
        steps["profile"] = {"_at": ""}
    r.section("Your checklist", "08 · Where you are")
    names = [("profile", "Profile completed"), ("macro", "Market & Macro checked"), ("funnel", "Stocks screened"), ("plan", "Portfolio built"),
             ("risk", "Risk validated"), ("stress", "Stress-tested"), ("backtest", "Backtested")]
    r.flags([("proceed" if k_ in steps else "investigate",
              lab + ((f" — {str(steps[k_].get('_at', ''))[:10]}" if steps[k_].get("_at") else "") if k_ in steps
                     else " — not done yet")) for k_, lab in names])
    r.sub("Words we use", keep=60)
    r.table(["Term", "What it means"], [list(g) for g in GLOSSARY], [1.4, 5.6], align=["L", "L"], size=7.4,
            bold_rows=set())
    r.disclaimer()
    return r.output_bytes()
