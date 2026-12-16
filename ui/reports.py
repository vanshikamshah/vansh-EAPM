"""The three downloadable PDF reports.

- research(...)        Equity research report on one stock (from the Stock Scorecards page).
- portfolio_report()   Analyst-style portfolio report: holdings, allocation, risk, stress, backtest, macro, strategy.
- client_report()      Plain-English report for the investor: profile, plan, what to expect, costs, next steps.

Every amount follows the global currency view (AED or INR), with the same rules as the screens: one currency per
report; historical amounts at their own dates' rates; INR reports note that they exclude currency movement.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from core import currency as C
from core import journey, state
from core import report_pdf as R
from core.config import app_cfg

PCT = lambda v, d=1: "—" if v is None or v != v else f"{v:.{d}%}"  # noqa: E731
NUM = lambda v, d=2: "—" if v is None or v != v else f"{v:,.{d}f}"  # noqa: E731


def _ccy_note() -> str:
    return ("Amounts in Indian rupees (₹) — this view excludes currency movement" if C.is_inr()
            else "Amounts in UAE dirhams (AED) — historical amounts at the rate on their own dates")


def _m(aed: float | None, d: int = 0, inr: float | None = None, fx: float | None = None) -> str:
    try:
        return C.money(aed, d, inr=inr, fx=fx)
    except Exception:
        return "—"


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


def _name() -> str:
    prof = state.get("investor_profile") or {}
    return prof.get("name") or "Investor"


# ═════════════════════════════════════════════════════════════════════════════
# 1. RESEARCH REPORT
# ═════════════════════════════════════════════════════════════════════════════

def research(sym: str, row: dict, m: dict, f: dict, sections: list[tuple[str, list]], overall: str, top_reason: str,
             p: pd.Series, b: pd.Series, bname: str, profile: str, theme_label: str, composite: float | None = None,
             iv: dict | None = None, med_pe: float | None = None, fx: float | None = None) -> bytes:
    from core import technicals as T
    from ui import fundamentals_ui as FU

    fx = fx or C.live_fx()
    sc = {}
    try:
        sc = FU.data(sym) or {}
    except Exception:
        pass
    name = sc.get("name") or row.get("name", sym)
    last = float(p.iloc[-1])
    lab = R.DECISION.get(overall, (R.SOFT, overall))[1]
    pe = f.get("pe")
    r = R.Report(f"{name} — research report", "Equity research report", _ccy_note())
    r.cover(name, f"Equity research · {row.get('industry', '')} · {row.get('cap_bucket', '')}-cap · NSE: {sym}\n"
                  f"Assessed for a {profile.lower()} investor, theme “{theme_label}”, against the {bname}.",
            _name(), [("Last price", _px(last, fx)), ("Verdict", lab), ("Composite score",
                                                                         f"{composite:.0f}/100" if composite == composite and composite is not None else "—"),
                      ("P/E", NUM(pe, 1))])

    # ── summary ──
    r.new_page()
    r.section("Investment summary", "01 · At a glance")
    r.callout(f"Checkpoint verdict: {lab}", top_reason, color=R.DECISION.get(overall, (R.GOLD,))[0])
    rat = sc.get("ratios") or {}

    def rv(k, i=0):
        try:
            return rat[k]["values"][i]
        except Exception:
            return None
    mc = rv("Market Cap")
    hi, lo = rv("High / Low", 0), rv("High / Low", 1)
    r.kpis([("Market cap", C.big(mc * 1e7, fx) if mc else C.big(f.get("market_cap") or np.nan, fx), "Screener / Yahoo"),
            ("52-week range", f"{_px(lo, fx)} – {_px(hi, fx)}" if hi and lo else "—", "low – high"),
            ("P/E", NUM(pe, 1), f"industry median {NUM(med_pe, 1)}" if med_pe else "price ÷ earnings"),
            ("P/B", NUM(f.get("pb"), 2), "price ÷ book value"),
            ("ROE", PCT(f.get("roe")), "return on equity"), ("ROCE", f"{rv('ROCE'):.1f}%" if rv("ROCE") else "—",
                                                               "return on capital employed"),
            ("Dividend yield", PCT(f.get("dividend_yield"), 2), "trailing"),
            ("Profit margin", PCT(f.get("profit_margin")), "net, latest year"),
            ("CAGR (in ₹)", PCT(m.get("cagr")), f"over {m.get('years', 0):.1f} years"),
            ("Volatility", PCT(m.get("volatility")), "a year"), ("Max drawdown", PCT(m.get("max_drawdown")),
                                                                 "worst fall"),
            ("Beta", NUM(m.get("beta")), f"vs {bname}")])
    if sc.get("about"):
        r.sub("About the company")
        r.para(sc["about"][:1400], size=8.6)
    if sc.get("pros") or sc.get("cons"):
        r.sub("Strengths")
        r.bullets(sc.get("pros") or ["None listed."], color=R.GREEN)
        r.sub("Watch-outs")
        r.bullets(sc.get("cons") or ["None listed."], color=R.RED)
        r.para("Strengths and watch-outs are machine-generated by Screener.in.", size=6.8, color=R.MUTED)

    # ── price performance ──
    r.section("Price performance", "02 · Market", "Share prices are shown in rupees, the currency the stock trades "
              "in, so this page is the same in either currency view.")
    fig, ax = R.fig(7.2, 2.9)
    pp = p.loc[p.index >= p.index.max() - pd.Timedelta(days=5 * 365)]
    ax.plot(pp.index, pp, color=R.HEX["NAVY"], lw=1.3, label=sym)
    ax.plot(pp.index, p.rolling(50).mean().loc[pp.index], color=R.HEX["GOLD"], lw=1, label="50-day average")
    ax.plot(pp.index, p.rolling(200).mean().loc[pp.index], color=R.HEX["BURGUNDY"], lw=1, label="200-day average")
    ax.set_title(f"{sym} share price (₹)")
    ax.legend(loc="upper left", ncol=3)
    r.chart(fig)
    bb = b.reindex(pp.index).ffill().dropna()
    if len(bb) > 20:
        fig, ax = R.fig(7.2, 2.3)
        ax.plot(pp.index, pp / pp.iloc[0] * 100, color=R.HEX["NAVY"], lw=1.3, label=sym)
        ax.plot(bb.index, bb / bb.iloc[0] * 100, color=R.HEX["MUTED"], lw=1.1, ls="--", label=bname)
        ax.set_title("Growth of 100 (rebased)")
        ax.legend(loc="upper left", ncol=2)
        r.chart(fig)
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
        rows.append([lab_ + (" (a year)" if yrs > 1 else ""), PCT(ann(sr)), PCT(ann(br)), PCT(ann(sr) - ann(br))])
    cols = {(i, 3): (R.GREEN if float(x[3].strip("%").replace("—", "0")) >= 0 else R.RED) for i, x in enumerate(rows)
            if x[3] != "—"}
    r.table(["Period", sym, bname, "Difference"], rows, [2, 1.3, 1.3, 1.3], colors=cols)

    # ── financials ──
    tabs = sc.get("tables") or {}
    pl = tabs.get("profit-loss")
    if isinstance(pl, pd.DataFrame) and len(pl):
        r.section("Financial statements", "03 · Fundamentals",
                  f"From Screener.in ({sc.get('basis', 'consolidated')} figures). " +
                  ("Rupee crore." if C.is_inr() else "AED million, each year at its own year's exchange rate."))
        conv, unit = FU.convert(pl, "profit-loss")
        sales = FU._row(conv, "Sales", "Revenue")
        prof_ = FU._row(conv, "Net Profit")
        opm = FU._row(pl, "OPM %", "Financing Margin %")
        if sales is not None and prof_ is not None:
            cols_ = [c for c in conv.columns if c != "TTM"][-10:]
            fig, ax = R.fig(7.2, 2.7)
            x = np.arange(len(cols_))
            ax.bar(x - .2, sales[cols_].astype(float), .4, color=R.HEX["NAVY"], label="Sales")
            ax.bar(x + .2, prof_[cols_].astype(float), .4, color=R.HEX["GOLD"], label="Net profit")
            ax.set_xticks(x, [c.replace("Mar ", "FY") for c in cols_], fontsize=6.8)
            ax.set_title(f"Sales and net profit ({unit.split(',')[0]})")
            if opm is not None:
                ax2 = ax.twinx()
                ax2.plot(x, opm[cols_].astype(float), color=R.HEX["EMERALD"], marker="o", ms=3, lw=1.2,
                         label="Operating margin %")
                ax2.set_ylim(0, max(1, float(opm[cols_].astype(float).max()) * 1.6))
                ax2.grid(False)
                ax2.spines["right"].set_visible(True)
                ax2.set_ylabel("OPM %", fontsize=7)
                h1, l1 = ax.get_legend_handles_labels()
                h2, l2 = ax2.get_legend_handles_labels()
                ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=3)
            r.chart(fig)
        keep = [k for k in ("Sales", "Revenue", "Operating Profit", "Financing Profit", "OPM %", "Net Profit",
                            "EPS in Rs", "Dividend Payout %") if k in conv.index]
        cols_ = list(conv.columns[-6:])
        r.table(["", *[_col(c) for c in cols_]], [[k.replace("EPS in Rs", "EPS (" + ("₹" if C.is_inr() else "AED") + ")"),
                                *[NUM(v, 2 if "EPS" in k else 0) for v in conv.loc[k, cols_]]] for k in keep],
                [2.2] + [1] * len(cols_), size=7.2)
        q = tabs.get("quarters")
        if isinstance(q, pd.DataFrame) and len(q):
            r.sub("Recent quarters")
            qc, _ = FU.convert(q, "quarters")
            keep = [k for k in ("Sales", "Revenue", "Operating Profit", "OPM %", "Net Profit", "EPS in Rs") if k in qc.index]
            cols_ = list(qc.columns[-6:])
            r.table(["", *[_col(c) for c in cols_]], [[k, *[NUM(v, 2 if "EPS" in k else 0) for v in qc.loc[k, cols_]]]
                                                    for k in keep],
                    [2.2] + [1] * len(cols_), size=7.2)
        g = sc.get("growth") or {}
        if g:
            r.sub("Compounded growth (Screener)")
            periods = ["10 Years", "5 Years", "3 Years", "TTM / last year"]
            rows = []
            for k, d in g.items():
                vals = [d.get("10 Years"), d.get("5 Years"), d.get("3 Years"), d.get("TTM", d.get("1 Year", d.get("Last Year")))]
                rows.append([k, *[("—" if v is None else f"{v:.0f}%") for v in vals]])
            r.table(["", *periods], rows, [2.2, 1, 1, 1, 1], size=7.4)
        shp = tabs.get("shareholding")
        if isinstance(shp, pd.DataFrame) and len(shp):
            last_c = shp.columns[-1]
            parts = {k: float(v) for k, v in shp[last_c].items() if not str(k).startswith("No.") and v == v and v > 0}
            if parts:
                r.chart(R.hbar(list(parts), [v / 100 for v in parts.values()], f"Shareholding pattern ({_col(last_c)})",
                               w=6.0, h=1.9), width=r.W * .8)

    # ── valuation ──
    r.section("Valuation", "04 · Is the price reasonable?")
    rows = [("Price / earnings", f"{NUM(pe, 1)}" + (f"  (industry median {NUM(med_pe, 1)})" if med_pe else "")),
            ("Price / book", NUM(f.get("pb"), 2)), ("Dividend yield", PCT(f.get("dividend_yield"), 2)),
            ("Revenue growth (latest year)", PCT(f.get("revenue_growth"))),
            ("Earnings growth (latest year)", PCT(f.get("earnings_growth")))]
    if iv:
        rows += [("Intrinsic value (simple DCF)", f"{_px(iv['value_per_share'], fx)} per share"),
                 ("Margin of safety", f"{iv['margin_of_safety']:+.0%} versus the current price"),
                 ("DCF assumptions", f"FCF yield {iv['fcf_yield']:.1%}, growth {iv['growth']:.0%} for 5 years then "
                                     f"{iv['terminal_growth']:.0%}, discounted at {iv['discount']:.1%} (CAPM)")]
    r.kv(rows)
    if iv and iv.get("unreliable"):
        r.para("Free cash flow looks unusual this year, so treat the DCF as a rough sanity check only.", size=7.8,
               color=R.AMBER)

    # ── checkpoints ──
    r.section("Checkpoint scorecard", "05 · The app's screening rules",
              f"Every checkpoint applied to this stock for a {profile.lower()} investor. The overall verdict is the "
              "most severe light.")
    for title, fl in sections:
        if fl:
            r.sub(title)
            r.flags(fl)

    # ── risk ──
    r.section("Risk profile", "06 · How it behaves")
    keys = [("Annual volatility", "volatility", PCT), ("Downside deviation", "downside_deviation", PCT),
            ("Daily VaR 95%", "var_95_daily", PCT), ("Daily expected shortfall 95%", "es_95_daily", PCT),
            ("Skewness", "skewness", NUM), ("Excess kurtosis", "excess_kurtosis", NUM),
            ("Beta", "beta", NUM), ("Jensen's alpha", "alpha", PCT), ("R² vs benchmark", "r_squared", PCT),
            ("Upside / downside capture", None, None), ("Sharpe ratio", "sharpe", NUM), ("Sortino ratio", "sortino", NUM),
            ("Calmar ratio", "calmar", NUM), ("Positive months", "pct_positive_months", PCT),
            ("Momentum (12-1 months)", "momentum_12_1", PCT)]
    rows = []
    for lab_, k, fmt in keys:
        if k is None:
            rows.append([lab_, f"{NUM(m.get('upside_capture'))} / {NUM(m.get('downside_capture'))}"])
        else:
            rows.append([lab_, fmt(m.get(k))])
    half = (len(rows) + 1) // 2
    merged = [a + (rows[half + i] if half + i < len(rows) else ["", ""]) for i, a in enumerate(rows[:half])]
    r.table(["Measure", "Value", "Measure", "Value"], merged, [2.2, 1, 2.2, 1], align=["L", "R", "L", "R"])

    # ── macro ──
    try:
        from core import macro_factors as MF
        from ui import macro_ui as MU

        out = MU.sensitivity([sym])
        if out is not None and sym in out[0].index:
            betas, tstats, r2 = out
            r.section("Macro sensitivity", "07 · Rupee, oil, rates and gold",
                      "Monthly regression over 5 years: how the stock has moved beyond the market when each factor "
                      f"moved (R² {float(r2.get(sym, np.nan)):.0%}).")
            r.bullets(MF.explain(sym, betas.loc[sym], tstats.loc[sym]))
    except Exception:
        pass

    # ── technical ──
    try:
        df = T.get_ohlc(sym, "1D")
        if df.empty:
            df = T.from_close(p)
        sg = T.signals(df)
        r.section("Technical snapshot", "08 · Daily chart signals", "TradingView-style votes on the latest daily bar. "
                  "Educational only; the app does not pick stocks on these signals.")
        r.kpis([("Summary", sg["all"]["label"], f"buy {sg['all']['buy']} · neutral {sg['all']['neutral']} · sell {sg['all']['sell']}"),
                ("Moving averages", sg["ma_score"]["label"], f"buy {sg['ma_score']['buy']} · sell {sg['ma_score']['sell']}"),
                ("Oscillators", sg["osc_score"]["label"], f"buy {sg['osc_score']['buy']} · sell {sg['osc_score']['sell']}")], cols=3)
        r.bullets(sg["notes"])
    except Exception:
        pass

    r.disclaimer([f"Fundamentals: Screener.in ({sc.get('url', 'screener.in')}), fetched {sc.get('fetched_at', '')[:16]}; "
                  "Yahoo Finance where Screener was unavailable.",
                  "Prices: Yahoo Finance (adjusted for splits and dividends). Benchmark: " + bname + "."])
    return r.output_bytes()


# ═════════════════════════════════════════════════════════════════════════════
# shared portfolio data
# ═════════════════════════════════════════════════════════════════════════════

def _portfolio_data() -> dict | None:
    """Plan + inputs + optional paper-portfolio valuation, all computed once for both portfolio reports."""
    from core import risk as RK
    from ui import live
    from ui import portfolio_ctx as PCX

    ctx = PCX.load()
    if ctx is None:
        return None
    plan, inp, meta = ctx["plan"], ctx["inp"], ctx["meta"]
    w = PCX.current_weights(ctx)
    w = w[w > 0]
    w = w / w.sum()
    syms = [s for s in w.index if s in inp.returns.columns]
    w = w.reindex(syms).fillna(0)
    w = w / w.sum()
    cov = inp.cov.loc[syms, syms]
    rets = inp.returns[syms]
    pr = (rets * w).sum(axis=1)
    fx = ctx["fx"]
    fxd = fx.reindex(fx.index.union(pr.index)).ffill().reindex(pr.index)
    pr_aed = RK.to_aed_returns(pr, fxd) if not C.is_inr() else pr
    d = {"ctx": ctx, "plan": plan, "w": w, "cov": cov, "rets": rets, "pr": pr_aed, "meta": meta, "inp": inp,
         "fx_now": C.live_fx(), "bname": app_cfg()["benchmarks"].get(ctx["bench"], ctx["bench"])}
    d["mu"] = float((inp.mu.reindex(syms) * w).sum())
    d["vol"] = RK.volatility(w, cov)
    d["beta"] = float((inp.beta.reindex(syms) * w).sum())
    d["rc"] = RK.risk_contributions(w, cov)
    d["dr"] = RK.diversification_ratio(w, cov)
    d["enb"] = RK.effective_number_of_bets(w, cov)
    d["corr"] = RK.corr_from_cov(cov)
    d["avgc"] = RK.avg_pairwise(d["corr"])
    # paper portfolio, if started
    try:
        from core import paper
        from ui import paper_ctx as P

        st_ = P.store()
        if st_.exists():
            held = list(st_.positions().index)
            px = P.prices_now(held)
            d["paper"] = paper.valuation(st_, px, d["fx_now"])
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
    # sensitivity
    try:
        from ui import macro_ui as MU

        d["sens"] = MU.sensitivity(list(syms))
    except Exception:
        d["sens"] = None
    return d


def _holdings_rows(d: dict) -> tuple[list[list], dict]:
    plan, meta, w = d["plan"], d["meta"], d["w"]
    hold = {h["symbol"]: h for h in plan.get("holdings", [])}
    pv = d.get("paper")
    rows, colors = [], {}
    for i, s in enumerate(w.sort_values(ascending=False).index):
        mrow = meta.loc[s] if s in meta.index else {}
        name = str(mrow.get("name", s))[:30] if len(mrow) else s
        sec = str(mrow.get("industry", mrow.get("sector", ""))) if len(mrow) else ""
        cap = str(mrow.get("cap_bucket", "")) if len(mrow) else ""
        if pv is not None and len(pv["holdings"]) and s in pv["holdings"].index:
            hh = pv["holdings"].loc[s]
            val = _m(hh["value_aed"], 0, inr=hh["value_inr"] if C.is_inr() else None)
            pl = hh["unrealised"] if not C.is_inr() else hh["unrealised_inr"]
            plt_ = _m(hh["unrealised"], 0, inr=hh["unrealised_inr"] if C.is_inr() else None)
            colors[(i, 6)] = R.GREEN if pl >= 0 else R.RED
            rows.append([s, name, sec[:22], cap, PCT(w[s]), f"{int(hh['shares'])}", val, plt_])
        else:
            h = hold.get(s, {})
            rows.append([s, name, sec[:22], cap, PCT(w[s]), str(h.get("shares", "—")),
                         _m(h.get("value_aed"), 0) if h else "—"])
    return rows, colors


def _alloc_figs(d: dict):
    meta, w = d["meta"], d["w"]
    sec_col = "industry" if "industry" in meta.columns else "sector"
    sec = w.groupby(meta[sec_col].reindex(w.index).fillna("Other")).sum().sort_values(ascending=False)
    if len(sec) > 9:
        sec = pd.concat([sec.iloc[:8], pd.Series({"Other": sec.iloc[8:].sum()})])
    capw = w.groupby(meta["cap_bucket"].reindex(w.index).fillna("Small")).sum().reindex(["Large", "Mid", "Small"]).fillna(0)
    return R.donut([str(x) for x in sec.index], list(sec.values), "By sector"), \
        R.hbar(list(capw.index), list(capw.values), "By company size", w=3.4, h=1.8)


def _corr_fig(corr: pd.DataFrame):
    import matplotlib.colors as mc
    import matplotlib.pyplot as plt

    from ui.theme import CORR_RANGE, CORR_SCALE

    n = len(corr)
    cmap = mc.LinearSegmentedColormap.from_list("studio", [(float(p), c) for p, c in CORR_SCALE])
    c = corr.copy().astype(float)
    np.fill_diagonal(c.values, np.nan)
    fig, ax = plt.subplots(figsize=(7.2, min(6.8, .23 * n + 1.6)))
    im = ax.imshow(c.values, cmap=cmap, vmin=CORR_RANGE[0], vmax=CORR_RANGE[1])
    ax.set_xticks(range(n), corr.columns, rotation=90, fontsize=5.6)
    ax.set_yticks(range(n), corr.index, fontsize=5.6)
    ax.grid(False)
    if n <= 26:
        for i in range(n):
            for j in range(n):
                if i != j:
                    v = c.values[i, j]
                    ax.text(j, i, f"{v:.2f}".replace("0.", "."), ha="center", va="center", fontsize=4.2,
                            color="white" if v > .45 else R.HEX["INK"])
    cb = fig.colorbar(im, ax=ax, fraction=.03, pad=.02)
    cb.ax.tick_params(labelsize=6)
    ax.set_title("Correlation of daily returns (5 years)")
    return fig


def _growth_fig(d: dict):
    import matplotlib.pyplot as plt

    from ui import live

    pr = d["pr"]
    v = (1 + pr).cumprod() * 100
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    ax.plot(v.index, v, color=R.HEX["NAVY"], lw=1.3, label="These weights")
    try:
        h = live.history([d["ctx"]["bench"]], years=6)
        bp = h.close[d["ctx"]["bench"]].reindex(v.index).ffill().dropna()
        if not C.is_inr():
            fx = d["ctx"]["fx"]
            bp = bp / fx.reindex(fx.index.union(bp.index)).ffill().reindex(bp.index)
        ax.plot(bp.index, bp / bp.iloc[0] * 100, color=R.HEX["MUTED"], lw=1.1, ls="--", label=d["bname"])
    except Exception:
        pass
    ax.set_title(f"Growth of 100 in {'rupees' if C.is_inr() else 'dirhams'} if held for the past 5 years (in-sample)")
    ax.legend(loc="upper left", ncol=2)
    return fig


def _stress_backtest(r: R.Report, client: bool = False) -> None:
    s_ = journey.get("stress")
    b_ = journey.get("backtest")
    if s_:
        r.sub("Stress tests" if not client else "If markets turn rough")
        items = [f"Worst historical replay: **{s_.get('worst_name', '—')}**, a fall of **{PCT(s_.get('worst_pct'))}** "
                 f"({_m(s_.get('worst_aed'))}) with about {s_.get('recover_months', 0):.0f} months to recover.",
                 f"If the rupee fell 20% against the dirham: about {_m(s_.get('inr20_aed'))}."
                 if not C.is_inr() else "A 20% fall in the rupee would not change the rupee value; it would cut the "
                                        "dirham value by about 20%.",
                 f"Monte Carlo over {s_.get('years', 5)} years: {PCT(s_.get('prob_loss'))} chance of ending below what "
                 f"you put in; {PCT(s_.get('prob_target'))} chance of reaching your target; median outcome "
                 f"{_m(s_.get('median_final'))}."]
        r.bullets(items)
    if b_:
        r.sub("Walk-forward backtest" if not client else "How the approach would have done")
        r.kpis([("Return a year", PCT(b_.get("cagr")), f"benchmark {PCT(b_.get('bench_cagr'))}"),
                ("Sharpe ratio", NUM(b_.get("sharpe")), f"benchmark {NUM(b_.get('bench_sharpe'))}"),
                ("Worst fall", PCT(b_.get("max_dd")), "peak to trough"),
                ("Period", f"{float(b_.get('years') or 0):.1f} years", "after all costs and NRI tax")])
        if client:
            r.para("This re-runs the whole method as if you had started years ago, using only information available at "
                   "each date. It uses today's Nifty 500 list, which flatters results (survivorship bias).", size=8,
                   color=R.SOFT)


# ═════════════════════════════════════════════════════════════════════════════
# 2. PORTFOLIO REPORT
# ═════════════════════════════════════════════════════════════════════════════

def portfolio_report() -> bytes | None:
    from core import macro_factors as MF
    from core import risk as RK
    from core import strategy as STR

    d = _portfolio_data()
    if d is None:
        return None
    plan, ctx, w = d["plan"], d["ctx"], d["w"]
    pv = d.get("paper")
    theme = ctx["theme"]["label"]
    r = R.Report("Portfolio report", "Portfolio report", _ccy_note())
    value = (_m(pv["total_aed"], 0, inr=pv["inr"]["total"] if C.is_inr() else None) if pv
             else _m(plan.get("invested_aed"), 0))
    r.cover("Portfolio report", f"{theme} · {ctx['risk']} risk profile · built with "
                                f"{plan.get('method_label', '')} · benchmark {d['bname']}", _name(),
            [("Value", value), ("Holdings", str(len(w))), ("Expected return", PCT(d["mu"])), ("Volatility", PCT(d["vol"]))])

    r.new_page()
    r.section("Summary", "01 · The portfolio today")
    r.kpis([("Expected return", PCT(d["mu"]), "a year, model estimate"), ("Volatility", PCT(d["vol"]), "a year, in ₹"),
            ("Sharpe ratio", NUM((d["mu"] - ctx["rf"]) / d["vol"] if d["vol"] else np.nan), f"at {ctx['rf']:.1%} risk-free"),
            ("Beta", NUM(d["beta"]), f"vs {d['bname']}"),
            ("Diversification ratio", NUM(d["dr"]), "higher = more diversified"),
            ("Independent bets", NUM(d["enb"], 1), f"from {len(w)} holdings"),
            ("Average correlation", NUM(d["avgc"]), "between pairs"),
            ("Largest position", PCT(float(w.max())), str(w.idxmax()))])
    if pv:
        I = pv["inr"]
        INR = C.is_inr()
        r.sub("Paper portfolio performance")
        k = [("Value now", _m(pv["total_aed"], 0, inr=I["total"] if INR else None), "holdings + cash"),
             ("Invested", _m(pv["invested_aed"], 0, inr=I["invested"] if INR else None), "money put in"),
             ("Profit / loss", _m(pv["total_pnl"], 0, inr=I["pnl"] if INR else None),
              PCT(I["return"] if INR else pv["total_return"])),
             ("Costs + tax paid", _m(pv["costs_aed"] + pv["taxes_aed"], 0, inr=(I["costs"] + I["taxes"]) if INR else None),
              "charges, spread, TDS")]
        r.kpis(k)
        if not INR:
            r.callout("Where the dirham profit came from",
                      f"Share prices: **{_m(pv['price_effect'], 0)}**  ·  Rupee vs dirham: **{_m(pv['fx_effect'], 0)}**  ·  "
                      f"Realised (after tax): **{_m(pv['realised_net'], 0)}**.")
        else:
            r.para("The INR view excludes currency movement; switch to AED for the price vs currency split.", size=7.8,
                   color=R.SOFT)
        vh = d.get("paper_hist")
        if vh is not None and len(vh) > 2:
            fig, ax = R.fig(7.2, 2.3)
            ax.plot(vh.index, vh, color=R.HEX["NAVY"], lw=1.4)
            ax.fill_between(vh.index, vh, vh.min() * .98, color=R.HEX["NAVY"], alpha=.07)
            R.money_axis(ax, C.prefix())
            ax.set_title("Paper portfolio value")
            r.chart(fig)

    r.section("Holdings", "02 · What you own")
    rows, colors = _holdings_rows(d)
    hdr = ["Stock", "Company", "Sector", "Cap", "Weight", "Shares", f"Value ({C.code()})"] + (["Unrealised P&L"] if pv else [])
    r.table(hdr, rows, [1.3, 2.4, 1.8, .7, .8, .7, 1.3] + ([1.3] if pv else []), align=["L", "L", "L", "L", "R", "R", "R", "R"],
            size=7, colors=colors)
    r.charts_row(list(_alloc_figs(d)))

    r.section("Risk", "03 · Where the risk comes from",
              "Risk contribution = each stock's share of total portfolio volatility (weight × its covariance with the "
              "portfolio). A stock whose risk share is far above its money share deserves a look.")
    rc = d["rc"]
    col = "pct_risk"
    top = rc[col].sort_values(ascending=False).head(12)
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    x = np.arange(len(top))
    ax.bar(x - .2, w.reindex(top.index), .4, color=R.HEX["GOLD"], label="Share of money")
    ax.bar(x + .2, top.values, .4, color=R.HEX["NAVY"], label="Share of risk")
    ax.set_xticks(x, top.index, rotation=45, ha="right", fontsize=6.5)
    R.pct_axis(ax)
    ax.legend(loc="upper right")
    ax.set_title("Money vs risk — the 12 biggest risk contributors")
    r.chart(fig)
    try:
        val_aed = pv["total_aed"] if pv else float(plan.get("invested_aed") or ctx["amount"])
        vt = RK.var_table(d["pr"].dropna(), val_aed)
        vrows = []
        for _, x in vt.iterrows():
            amt = x["VaR AED"] * (d["fx_now"] if C.is_inr() else 1)
            es = x["ES AED"] * (d["fx_now"] if C.is_inr() else 1)
            pref = C.prefix()
            vrows.append([x["Method"], x["Confidence"], PCT(x["VaR %"], 2), f"{pref}{abs(amt):,.0f}", PCT(x["ES %"], 2),
                          f"{pref}{abs(es):,.0f}"])
        r.sub("One-day value at risk")
        r.table(["Method", "Confidence", "VaR %", "VaR", "Expected shortfall %", "Expected shortfall"], vrows,
                [1.8, .9, .8, 1, 1.2, 1.2], align=["L", "L", "R", "R", "R", "R"])
    except Exception:
        pass
    risk_j = journey.get("risk")
    if risk_j and risk_j.get("findings"):
        r.sub("Risk findings")
        r.flags([tuple(x) for x in risk_j["findings"]])
    r.chart(_corr_fig(d["corr"]), caption="Navy = moves opposite, cream = unrelated, red = moves together. "
                                          "Values printed for up to 26 stocks.")

    r.section("Behaviour and stress", "04 · History, scenarios and backtest")
    r.chart(_growth_fig(d), caption="Today's weights applied to the past — in-sample, so it flatters. The walk-forward "
                                    "backtest below is the honest test.")
    _stress_backtest(r)

    sens = d.get("sens")
    if sens is not None:
        betas, tstats, _ = sens
        imp = MF.standard_impacts(betas)
        ww = d["w"].reindex(imp.index).fillna(0)
        port = (imp.mul(ww, axis=0)).sum()
        r.section("Macro sensitivity", "05 · Rupee, oil, rates and gold",
                  "Estimated effect of a standard shock on each holding, beyond the market (monthly regression, "
                  "5 years). ‘·’ marks weak links (|t| < 1.2).")
        labels = {t: MF.FACTORS[t][3] for t in imp.columns}
        rows, cols = [], {}
        for i, s in enumerate(imp.index):
            row_ = [s]
            for j, t in enumerate(imp.columns):
                v = imp.at[s, t]
                weak = abs(tstats.at[s, t]) < 1.2 if t in tstats.columns else True
                row_.append(("·" if weak else "") + PCT(v))
                if not weak:
                    cols[(i, j + 1)] = R.GREEN if v > 0 else R.RED
            rows.append(row_)
        rows.append(["Portfolio", *[PCT(port[t]) for t in imp.columns]])
        cols.update({(len(rows) - 1, j + 1): R.NAVY for j in range(len(imp.columns))})
        r.table(["Stock", *[labels[t] for t in imp.columns]], rows, [1.2] + [1] * len(imp.columns), size=6.8, colors=cols)

    r.section("Strategy in force", "06 · Rules this portfolio follows")
    rows = [[x["Element"], x["Default for you"], x["In force now"] + (" ✎" if x["Changed"] else "")]
            for x in STR.summary(ctx["risk"], (state.get("investor_profile") or {}).get("constraints"))]
    r.table(["Element", "Default for your profile", "In force"], rows, [2.4, 1.6, 1.6], align=["L", "L", "L"], size=7.4)

    r.disclaimer(["Expected returns blend shrunk history with CAPM; risk uses Ledoit–Wolf covariance of 5 years of "
                  "daily returns. Both are estimates.",
                  "Stress-test and backtest figures come from the last run of those pages "
                  f"({(journey.get('stress') or {}).get('_at', 'not run')}, "
                  f"{(journey.get('backtest') or {}).get('_at', 'not run')})."])
    return r.output_bytes()


# ═════════════════════════════════════════════════════════════════════════════
# 3. CLIENT REPORT
# ═════════════════════════════════════════════════════════════════════════════

def client_report() -> bytes | None:
    from core.profile import HORIZONS, OBJECTIVES
    from core.themes import themes

    prof = state.get("investor_profile") or {}
    d = _portfolio_data()
    if d is None:
        return None
    plan, ctx, w = d["plan"], d["ctx"], d["w"]
    pv = d.get("paper")
    name = prof.get("name") or "Investor"
    first = name.split()[0]
    goal_ccy = prof.get("goal_currency", "AED")
    r = R.Report(f"Client report — {name}", "Client report", _ccy_note())
    r.cover("Your investment plan", f"{ctx['theme']['label']} · {ctx['risk']} risk profile · "
                                    f"{HORIZONS.get(prof.get('horizon', '3-5'), '')} horizon", name,
            [("Amount", _m(ctx["amount"], 0)), ("Risk profile", ctx["risk"]), ("Holdings", str(len(w))),
             ("Expected return", PCT(d["mu"]))])

    r.new_page()
    r.section(f"Dear {first},", "A note before you read")
    r.para(f"This report sets out the Indian equity portfolio we built for you from your answers: what you asked for, "
           f"what we recommend and why, how it might behave in good and bad years, what it costs, and how we will keep "
           f"it on track. Your goal is measured in **{goal_ccy}**. " +
           ("Figures are shown in dirhams, so they include the effect of the rupee's moves." if not C.is_inr() else
            "Figures are shown in rupees, which leaves out the rupee's movement against the dirham.") +
           " Everything here is a paper (simulated) portfolio — no real money has moved.")

    r.section("What you told us", "01 · Your profile")
    obj = OBJECTIVES.get(prof.get("objective", "growth"), ("Growth", ""))
    rows = [("Country of residence", prof.get("country", "—")), ("Account type", prof.get("account_type", "NRE") +
             (" (repatriable)" if prof.get("account_type", "NRE") == "NRE" else " (non-repatriable)")),
            ("Amount to invest", _m(prof.get("amount_aed", ctx["amount"]), 0)),
            ("Monthly top-up", _m(prof.get("monthly_topup_aed") or 0, 0)),
            ("Goal currency", goal_ccy), ("Objective", f"{obj[0]} — {obj[1]}"),
            ("Time horizon", HORIZONS.get(prof.get("horizon", "3-5"), "—")),
            ("Risk score", f"{prof.get('risk_score', '—')}/100 → {prof.get('computed_profile', ctx['risk'])}"),
            ("Risk profile used", ctx["risk"] + (f" (changed by you: {prof.get('override_reason')})"
                                                 if prof.get("risk_profile") != prof.get("computed_profile") and
                                                 prof.get("override_reason") else "")),
            ("Money you may need", f"{_m(prof.get('liquidity_aed') or 0, 0)} — {prof.get('liquidity_when', 'Not expected')}"),
            ("Theme", themes().get(prof.get("theme", ctx["theme_key"]), ctx["theme"])["label"])]
    r.kv(rows)

    r.section("What we recommend", "02 · Your portfolio")
    r.callout(f"{plan.get('method_label', '')} · {len(w)} stocks",
              f"We screened about 2,600 NSE companies through 106 checkpoints, kept those that fit your theme and risk "
              f"profile, then chose the mix with **{plan.get('method_label', '').lower()}**. Expected return "
              f"**{PCT(d['mu'])} a year** with typical swings of **±{PCT(d['vol'])}** — so in a normal year the "
              f"result could land anywhere between about {PCT(d['mu'] - d['vol'])} and {PCT(d['mu'] + d['vol'])}.")
    rows, colors = _holdings_rows(d)
    r.table(["Stock", "Company", "Sector", "Cap", "Weight", "Shares", f"Value ({C.code()})"] + (["Gain / loss"] if pv else []),
            rows, [1.3, 2.4, 1.8, .7, .8, .7, 1.3] + ([1.3] if pv else []),
            align=["L", "L", "L", "L", "R", "R", "R", "R"], size=7, colors=colors)
    r.charts_row(list(_alloc_figs(d)))

    if pv:
        I = pv["inr"]
        INR = C.is_inr()
        r.section("Your portfolio today", "03 · Paper portfolio")
        r.kpis([("Value now", _m(pv["total_aed"], 0, inr=I["total"] if INR else None), "holdings + cash"),
                ("You put in", _m(pv["invested_aed"], 0, inr=I["invested"] if INR else None), "total deposits"),
                ("Gain / loss", _m(pv["total_pnl"], 0, inr=I["pnl"] if INR else None), PCT(I["return"] if INR else pv["total_return"])),
                ("Cash", _m(pv["cash_aed"], 0, inr=I["cash"] if INR else None), "not yet invested")])
        if not INR:
            r.para(f"Of the dirham gain or loss, **{_m(pv['price_effect'], 0)}** came from share prices and "
                   f"**{_m(pv['fx_effect'], 0)}** from the rupee's move against the dirham.")

    r.section("What to expect", "04 · Good years and bad years")
    _stress_backtest(r, client=True)
    r.para("Equities can fall sharply. If a fall of the size shown above would make you sell, tell us — a calmer "
           "strategy is one click away on the Build page.", size=8.4)

    r.section("Costs and taxes for NRIs", "05 · What you pay")
    from core.config import load_yaml

    tx = load_yaml("tax_and_costs")["tax"]
    r.bullets(["Buying and selling: brokerage, STT, exchange and SEBI fees, stamp duty and GST — all included in every "
               "figure in this report.",
               "Converting dirhams to rupees costs a bank spread; we include it.",
               f"Tax is deducted at source (TDS) when you sell at a profit: short-term (held up to "
               f"{tx['holding_period_months_for_lt']} months) at {tx['stcg']['rate']:.0%}, long-term at "
               f"{tx['ltcg']['rate']:.1%} above ₹{tx['ltcg']['annual_exemption_inr'] / 1e5:.2f} lakh a year, plus "
               f"surcharge and {tx['cess']:.0%} cess.",
               "The UAE has no personal income tax, so you may be able to claim refunds of excess TDS in India — ask "
               "a tax adviser. These rules are simplified here."])

    r.section("How we look after it", "06 · Monitoring and rebalancing")
    mo = __import__("core.strategy", fromlist=["x"]).portfolio_cfg()["monitoring"]
    r.bullets([f"We check the portfolio {str(prof.get('monitoring', 'weekly')).lower()}.",
               f"A stock is traded only if its weight drifts more than ±{mo['band_rel']:.0%} of its target (or "
               f"±{mo['band_abs']:.0%} points) **and** the expected benefit beats every cost and tax.",
               f"No more than {mo['max_turnover']:.0%} of the portfolio is traded in a single check.",
               "We also watch for rising risk, rising correlation and changes in each company's story, and remind you to "
               "review your notes."])

    steps = journey.all_steps()
    r.section("Your checklist", "07 · Where you are")
    names = [("macro", "Market & Macro checked"), ("funnel", "Stocks screened"), ("plan", "Portfolio built"),
             ("risk", "Risk validated"), ("stress", "Stress-tested"), ("backtest", "Backtested")]
    r.flags([("proceed" if k in steps else "investigate", lab + (f" — {steps[k]['_at'][:10]}" if k in steps else
                                                                   " — not done yet")) for k, lab in names])
    r.disclaimer()
    return r.output_bytes()
