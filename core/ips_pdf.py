"""Investment Policy Statement (IPS) as a PDF, built with fpdf2 core fonts (no font files needed).

Core PDF fonts only cover Latin-1, so symbols like ₹, ≈, ≤ and dashes are transliterated.
"""
from __future__ import annotations

from datetime import datetime

from fpdf import FPDF

from core.config import app_cfg, load_yaml
from core.profile import HORIZONS, OBJECTIVES, InvestorProfile
from core.themes import themes

INK = (17, 20, 55)
SOFT = (90, 96, 128)
ACCENT = (79, 70, 229)       # indigo
VIOLET = (124, 58, 237)
PINK = (236, 72, 153)
LINE = (230, 232, 250)

_MAP = {"₹": "Rs ", "≈": "~", "≤": "<=", "≥": ">=", "—": " - ", "–": "-", "’": "'", "‘": "'",
        "“": '"', "”": '"', "…": "...", "×": "x", "→": "->", "⚠️": "", "⚠": "", "•": "-", "·": "|",
        "δ": "delta", "β": "beta", "μ": "mu", "σ": "sigma"}


def latin(s: str) -> str:
    for k, v in _MAP.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


class _Doc(FPDF):
    def header(self):
        for i, col in enumerate((ACCENT, VIOLET, PINK)):      # three-stop gradient band
            self.set_fill_color(*col)
            self.rect(i * 70, 0, 70, 4, "F")
        self.set_y(10)
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(*ACCENT)
        self.cell(0, 5, latin(app_cfg()["app"]["name"].upper() + "  |  INVESTMENT POLICY STATEMENT"))
        self.ln(9)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*SOFT)
        self.multi_cell(0, 3.4, latin(
            "Educational project (EAPM, SP Jain School of Global Management). Not investment advice; not a "
            "SEBI-registered adviser or portfolio manager. Paper trading only. Tax, NRI-limit and cost figures "
            f"are simplified and must be verified.   Page {self.page_no()}"), align="C")


def _section(pdf: _Doc, title: str) -> None:
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(*ACCENT)
    pdf.cell(0, 7, latin(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*LINE)
    pdf.line(pdf.l_margin, pdf.get_y(), 210 - pdf.r_margin, pdf.get_y())
    pdf.ln(2)


def _rows(pdf: _Doc, rows: list[tuple[str, str]]) -> None:
    for k, v in rows:
        pdf.set_font("Helvetica", "", 9.5)
        pdf.set_text_color(*SOFT)
        pdf.cell(58, 6, latin(k))
        pdf.set_text_color(*INK)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(0, 6, latin(v), new_x="LMARGIN", new_y="NEXT")


def _para(pdf: _Doc, text: str, size: float = 9.5) -> None:
    pdf.set_font("Helvetica", "", size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 5, latin(text), new_x="LMARGIN", new_y="NEXT")


def build_ips(p: InvestorProfile, plan: dict | None = None) -> bytes:
    """Return the IPS PDF as bytes. `plan` (optional) adds the proposed portfolio summary."""
    th = themes()[p.theme]
    c = p.constraints
    bench_name = app_cfg()["benchmarks"].get(p.benchmark, p.benchmark)
    tax = load_yaml("tax_and_costs")["tax"]
    pf = load_yaml("portfolio")
    method = {"min_variance": "Minimum-variance portfolio", "max_sharpe": "Maximum-Sharpe portfolio",
              "max_return_vol_cap": f"Maximum expected return with volatility capped at "
                                    f"{pf['vol_cap'][p.risk_profile]:.0%}"}[pf["recommended_method"][p.risk_profile]]

    pdf = _Doc(format="A4")
    pdf.set_auto_page_break(True, margin=20)
    pdf.set_margins(18, 14, 18)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(*INK)
    pdf.cell(0, 11, latin("Investment Policy Statement"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(*SOFT)
    pdf.cell(0, 6, latin(f"Prepared for {p.name or 'the investor'}  |  {datetime.now():%d %B %Y}  |  "
                         f"Base currency: AED"), new_x="LMARGIN", new_y="NEXT")

    _section(pdf, "1. Investor")
    _rows(pdf, [("Investor type", "Non-Resident Indian (NRI)"),
                ("Country of residence", p.country),
                ("Investment route", f"Portfolio Investment Scheme (PIS), {p.account_type} account "
                                     f"({'repatriable' if p.account_type == 'NRE' else 'non-repatriable'})"),
                ("Amount to invest", f"AED {p.amount_aed:,.2f}"),
                ("Monthly top-up", f"AED {p.monthly_topup_aed:,.2f}" if p.monthly_topup_aed else "None")])

    _section(pdf, "2. Objectives")
    obj, obj_desc = OBJECTIVES[p.objective]
    _rows(pdf, [("Investment objective", f"{obj} - {obj_desc}"),
                ("Time horizon", HORIZONS[p.horizon]),
                ("Return objective", f"The best expected return for a {p.risk_profile.lower()} level of "
                                     f"risk, measured in AED, versus the {bench_name}."),
                ("Construction rule", method)])
    if p.horizon == "<1":
        _para(pdf, "Warning: equities are unsuitable for horizons under one year; all gains would be "
                   "short-term and taxed at the higher STCG rate.")

    _section(pdf, "3. Risk tolerance")
    rows = [("Questionnaire score", f"{p.risk_score}/100 -> {p.computed_profile}"),
            ("Risk profile adopted", p.risk_profile + (" (investor override)" if p.overridden else ""))]
    if p.overridden and p.override_reason:
        rows.append(("Override reason", p.override_reason))
    if p.loss_tolerance:
        rows.append(("Stated loss tolerance", f"About {p.loss_tolerance:.0%} in a bad year"))
    _rows(pdf, rows)

    _section(pdf, "4. Liquidity & constraints")
    _rows(pdf, [("Liquidity needs", f"AED {p.liquidity_aed:,.0f} - {p.liquidity_when}" if p.liquidity_aed
                 else "None expected"),
                ("Theme", th["label"] + (f" ({th['disclaimer']})" if th.get("disclaimer") else "")),
                ("Number of stocks", f"{c['min_stocks']} to {c['max_stocks']}"),
                ("Weight per stock", f"{c['min_weight']:.0%} to {c['max_weight']:.0%}"),
                ("Max per sector", f"{c['max_sector_weight']:.0%}"),
                ("Max small-cap exposure", f"{c['max_smallcap']:.0%}"),
                ("Exclusions", ", ".join(p.exclude_symbols + p.exclude_industries) or "None"),
                ("Instruments", "Delivery-based, long-only Indian listed equity (no intraday, short selling "
                                "or F&O under PIS)"),
                ("NRI limits", "Stocks on the RBI foreign/NRI caution-ban list are excluded")])

    _section(pdf, "5. Benchmark, monitoring & rebalancing")
    _rows(pdf, [("Benchmark", f"{bench_name} (in AED)"),
                ("Monitoring frequency", p.monitoring),
                ("Approval mode", "Trades proposed, investor approves each one" if p.approval_mode == "propose"
                 else "Auto-apply to the paper portfolio (simulation only)"),
                ("Rebalancing rule", "Trade only when a holding fails a checkpoint, a weight drifts outside its "
                                     "band (+/-25% relative or +/-3 pp) or portfolio risk drifts, AND the expected "
                                     "benefit exceeds the full cost of trading including NRI TDS.")])
    if p.approval_mode == "auto":
        _para(pdf, "Note: in real life, a service that trades without the client's approval each time is "
                   "discretionary portfolio management and requires SEBI PMS registration. This app is a simulation.",
              8.5)

    _section(pdf, "6. Tax & currency")
    _para(pdf, f"Indian tax is deducted at source (TDS) on sale: short-term gains (held <= 12 months) "
               f"{tax['stcg']['rate']:.1%}, long-term gains {tax['ltcg']['rate']:.1%} above "
               f"Rs {tax['ltcg']['annual_exemption_inr']:,.0f} per financial year, plus surcharge (capped at 15%) "
               f"and {tax['cess']:.0%} cess. NRIs cannot set off the basic exemption limit. Tax is computed in INR "
               f"and reported in AED. {tax['dtaa_note'].strip()} All values are reported in AED; INR moves against "
               f"the AED (pegged to the USD at 3.6725) affect returns and are shown separately.")

    if plan:
        _section(pdf, "7. Proposed portfolio (paper)")
        _rows(pdf, [("Method", plan.get("method_label", "")),
                    ("Expected return / volatility", f"{plan.get('exp_return', 0):.1%} / {plan.get('volatility', 0):.1%} a year"),
                    ("Holdings", str(plan.get("n", ""))),
                    ("Invested / cash", f"AED {plan.get('invested_aed', 0):,.2f} / AED {plan.get('cash_aed', 0):,.2f}")])
        holdings = plan.get("holdings", [])
        if holdings:
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 8.5)
            pdf.set_text_color(*SOFT)
            for h_, wdt in (("Stock", 40), ("Sector", 62), ("Weight", 20), ("Shares", 20), ("AED", 32)):
                pdf.cell(wdt, 5.5, h_)
            pdf.ln()
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(*INK)
            for r in holdings:
                pdf.cell(40, 5, latin(str(r["symbol"])))
                pdf.cell(62, 5, latin(str(r["sector"])[:34]))
                pdf.cell(20, 5, f"{r['weight']:.1%}")
                pdf.cell(20, 5, f"{int(r['shares'])}")
                pdf.cell(32, 5, f"{r['value_aed']:,.2f}")
                pdf.ln()

    _section(pdf, "Acknowledgement")
    _para(pdf, "I confirm that this statement reflects my objectives, constraints and tolerance for risk. "
               "There is always a trade-off between risk and return; no portfolio offers minimum risk and "
               "maximum return at the same time.")
    pdf.ln(8)
    pdf.cell(80, 6, "_______________________________")
    pdf.cell(0, 6, f"Date: {datetime.now():%d/%m/%Y}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*SOFT)
    pdf.cell(80, 5, "Investor signature")
    return bytes(pdf.output())
