"""Decision & Checklist — Stage 16: approve, reject or reconstruct, with the brief's 20-item checklist
and the seven fundamental questions answered with this portfolio's numbers."""
import html
from datetime import datetime

import streamlit as st

from core import journey, plan_store, state
from core.config import app_cfg
from core.portfolio_store import Store
from core.screening import SEVERITY
from core.themes import business_check, themes
from core import currency as C
from ui.components import aed, chip, footer, inr_view_note, kpi, page_header
from ui.theme import GRADIENT, INK_SOFT

page_header("Decision & checklist", "Every gate in one place. Approve, reconstruct or reject — then the monitoring "
            "rules take over.", eyebrow="Decide · Stage 16")

J = journey.all_steps()
prof = state.get("investor_profile") or {}
plan = state.get("portfolio_plan") or {}
paper = Store().exists()


def g(key):
    return journey.get(key)


# ── gates ────────────────────────────────────────────────────────────────────
gates = []   # (stage label, decision or None if missing, summary, page)
gates.append(("01 · Investment objective & IPS", "proceed" if prof else None,
              f"{prof.get('risk_profile', '')} investor, {themes()[prof.get('theme', 'all_market')]['label']}, "
              f"{aed(prof.get('amount_aed', 0), 0)}" if prof else "Complete your profile", "pages/profile.py"))
m = g("macro")
gates.append(("02 · Macro & market", m["decision"] if m else None,
              f"Environment: {m['verdict']}" if m else "Open Market & Macro", "pages/macro.py"))
f = g("funnel")
gates.append(("03–10 · Universe → screening → ranking", ("proceed" if f["shortlisted"] >= 10 else "investigate") if f else None,
              f"{f['scanned']:,} stocks scanned → {f['shortlisted']} shortlisted ({f['clean']} clean 🟢)" if f else
              "Run the Universe Funnel", "pages/funnel.py"))
p = g("plan")
gates.append(("11–12 · Construction & optimisation", "proceed" if plan else None,
              f"{plan.get('method_label', '')}: {plan.get('n', '')} holdings, expected {plan.get('exp_return', 0):.1%} / "
              f"vol {plan.get('volatility', 0):.1%}" if plan else "Build and save a plan", "pages/build.py"))
r = g("risk")
gates.append(("13 · Portfolio-level validation", r["decision"] if r else None,
              f"VaR 95% {aed(r['var95_aed'], 0)}/day · diversification ratio {r['dr']:.2f}" if r else
              "Open Risk & Validation", "pages/risk.py"))
sres = g("stress")
if sres:
    ans = sres.get("answer") or state.get("stress_answer")
    tol = sres.get("tolerance")
    sd = "reject" if ans == "no" else ("investigate" if ans == "review" or (tol and sres["worst_pct"] < -tol) or not ans
                                       else "proceed")
    gates.append(("14 · Stress testing", sd, f"Worst case {aed(sres['worst_aed'], 0)} ({sres['worst_pct']:.0%}, "
                  f"{sres['worst_name']}) · your answer: {ans or 'not given'}", "pages/stress.py"))
else:
    gates.append(("14 · Stress testing", None, "Open Stress Tests and answer the survival question", "pages/stress.py"))
b = g("backtest")
gates.append(("15 · Backtest & robustness", ("proceed" if b["sharpe"] >= b["bench_sharpe"] else "investigate") if b else None,
              f"{b['cagr']:.1%}/yr in dirham terms vs benchmark {b['bench_cagr']:.1%} · Sharpe {b['sharpe']:.2f} "
              f"(after costs & TDS)" if b else "Run the Backtest", "pages/backtest.py"))
# theme & NRI compliance of the plan
th = themes()[plan.get("theme", prof.get("theme", "all_market"))] if plan or prof else None
breaches = []
if plan and th:
    from core.universe import build_universe

    uni = build_universe().set_index("symbol")
    for s in plan.get("weights", {}):
        if s in uni.index:
            if business_check(uni.at[s, "name"], uni.at[s, "industry"], uni.at[s, "cap_bucket"], th)[0] == "reject":
                breaches.append(s)
            if bool(uni.at[s, "nri_restricted"]):
                breaches.append(f"{s} (NRI list)")
gates.append(("Theme & NRI-limit compliance", ("investigate" if breaches else "proceed") if plan else None,
              ("Breaks: " + ", ".join(breaches)) if breaches else "Every holding fits the theme and NRI rules",
              "pages/customise.py"))

missing = [x for x in gates if x[1] is None]
worst = max((x[1] for x in gates if x[1]), key=SEVERITY.get, default="proceed")
if missing:
    rec, rec_txt = "investigate", f"Complete {len(missing)} missing step(s) before deciding."
elif worst == "reject":
    rec, rec_txt = "reject", "Reconstruct — a gate failed (see red). Rebuild with safer settings or reject."
elif worst == "reduce":
    rec, rec_txt = "reduce", "Reconstruct — some exposures break your limits."
elif worst == "investigate":
    rec, rec_txt = "investigate", "Approve with caveats — review the amber points first."
else:
    rec, rec_txt = "proceed", "Approve — every gate passed."

c1, c2 = st.columns([3, 2])
with c1:
    rows = "".join(
        f'<div style="display:flex;justify-content:space-between;gap:.8rem;padding:.55rem 0;border-bottom:1px solid #F1EDE4">'
        f'<div><div style="font-weight:700">{html.escape(lbl)}</div><div class="kpi-sub">{html.escape(txt)}</div></div>'
        f'<div style="white-space:nowrap">{chip(d) if d else chip("neutral", "Not done")}</div></div>'
        for lbl, d, txt, _ in gates)
    st.markdown(f'<div class="card"><div class="eyebrow">The decision tree — every gate</div>{rows}</div>',
                unsafe_allow_html=True)
with c2:
    st.markdown(f'<div class="card kpi"><div class="eyebrow">Recommendation</div><div style="margin:.4rem 0">{chip(rec)}</div>'
                f'<div style="font-size:1.1rem;font-weight:800">{html.escape(rec_txt)}</div>'
                f'<div class="kpi-sub" style="margin-top:.5rem">The app recommends; you decide. There is always a trade-off '
                f'between risk and return.</div></div>', unsafe_allow_html=True)
    for lbl, d, txt, page in missing[:4]:
        if st.button(f"→ {lbl.split('·')[1].strip()}", key=f"go_{page}", width="stretch"):
            st.switch_page(page)
    note = st.text_input("Comment (saved with your decision)")
    b1, b2, b3 = st.columns(3)
    choice = None
    if b1.button("✅ Approve", type="primary", width="stretch", disabled=bool(missing) or not plan):
        choice = "Approve"
    if b2.button("🔁 Reconstruct", width="stretch"):
        choice = "Reconstruct"
    if b3.button("✖ Reject", width="stretch"):
        choice = "Reject"
    if choice:
        journey.record("decision", {"choice": choice, "recommendation": rec_txt, "comment": note})
        plan_store.log_override("Final decision", "—", f"{choice} (app recommended: {rec_txt})", note,
                                theme_ok=not breaches)
        st.rerun()
    d = g("decision")
    if d:
        st.success(f"Decision recorded: **{d['choice']}** on {d['_at'].replace('T', ' ')}.")
        if d["choice"] == "Approve" and not paper:
            if st.button("Start the paper portfolio & monitoring →", type="primary"):
                st.switch_page("pages/portfolio.py")
        elif d["choice"] == "Reconstruct":
            st.caption("Go back to Customise or Build — or loosen/tighten your profile — then return here.")

# ── 20-item checklist (brief section 11) ─────────────────────────────────────
st.markdown("### Portfolio construction checklist")
mon = paper or (d and d.get("choice") == "Approve" and prof.get("monitoring"))
items = [
    ("Define investment objectives and risk tolerance", bool(prof), "pages/profile.py"),
    ("Analyze the macroeconomic environment", bool(m), "pages/macro.py"),
    ("Select the investment universe and benchmark", bool(f), "pages/funnel.py"),
    ("Calculate mean and expected returns", bool(f), "pages/scorecards.py"),
    ("Calculate variance and standard deviation", bool(f), "pages/scorecards.py"),
    ("Analyze skewness and kurtosis", bool(f), "pages/scorecards.py"),
    ("Calculate maximum drawdown and tail risk", bool(f), "pages/scorecards.py"),
    ("Calculate beta, alpha and systematic risk", bool(f), "pages/scorecards.py"),
    ("Evaluate fundamentals and valuation", bool(f and f.get("fundamentals")), "pages/scorecards.py"),
    ("Construct the correlation and covariance matrices", bool(r), "pages/risk.py"),
    ("Identify diversification opportunities", bool(r), "pages/risk.py"),
    ("Calculate risk-adjusted performance ratios", bool(f), "pages/funnel.py"),
    ("Assign portfolio weights", bool(plan), "pages/build.py"),
    ("Optimize the portfolio", bool(plan), "pages/build.py"),
    ("Calculate portfolio-level risk and return", bool(r), "pages/risk.py"),
    ("Evaluate individual asset contributions to risk", bool(r), "pages/risk.py"),
    ("Conduct scenario analysis and stress testing", bool(sres), "pages/stress.py"),
    ("Backtest and validate portfolio robustness", bool(b), "pages/backtest.py"),
    ("Review liquidity and implementation costs", bool(plan and r), "pages/risk.py"),
    ("Approve the portfolio and establish monitoring rules", bool(d and d["choice"] == "Approve" and mon),
     "pages/monitoring.py"),
]
done = sum(1 for _, ok, _ in items if ok)
st.markdown(f'<div class="card"><div style="display:flex;justify-content:space-between"><b>Portfolio construction progress</b>'
            f'<b>{done}/20</b></div><div style="height:10px;background:#F1EDE4;border-radius:6px;margin:.5rem 0 .8rem">'
            f'<div style="width:{done * 5}%;height:10px;background:{GRADIENT};border-radius:6px"></div></div>'
            + "".join(f'<div style="padding:.22rem 0;color:{"#0B1630" if ok else INK_SOFT}">{"✅" if ok else "⬜"} '
                      f'{i + 1}. {html.escape(t)}</div>' for i, (t, ok, _) in enumerate(items))
            + "</div>", unsafe_allow_html=True)

# ── seven fundamental questions (brief section 12) ───────────────────────────
st.markdown("### The seven fundamental questions — answered for this portfolio")
if C.is_inr():
    st.caption("Amounts are converted to rupees at today's rate. The returns and risks were measured in dirhams (your earning currency), so they include the currency effect.")


def q(question, framework, answer):
    st.markdown(f'<div class="card" style="margin-bottom:.6rem"><div class="eyebrow">{html.escape(framework)}</div>'
                f'<div style="font-weight:800;font-size:1.05rem">{html.escape(question)}</div>'
                f'<div style="margin-top:.3rem">{answer}</div></div>', unsafe_allow_html=True)


na = '<span style="color:#5B6478">Complete the related step to see this.</span>'
hold = plan.get("holdings", [])
secs = {}
for hh in hold:
    secs[hh["sector"]] = secs.get(hh["sector"], 0) + hh["weight"]
top_secs = ", ".join(f"{k} {v:.0%}" for k, v in sorted(secs.items(), key=lambda x: -x[1])[:3])
q("What am I buying?", "Fundamental and valuation analysis",
  (f"{plan.get('n')} Indian listed companies in the <b>{th['label'] if th else ''}</b> theme, chosen from "
   f"{f['scanned']:,} NSE stocks after 10 screening stages. Largest sectors: {top_secs}." if plan and f else na))
q("What can I earn?", "Expected return analysis",
  (f"Expected <b>{plan.get('exp_return', 0):.1%} a year</b> (model: shrunk history + CAPM)"
   + (f"; the walk-forward backtest earned <b>{b['cagr']:.1%} a year in dirham terms</b> after costs and NRI tax vs "
      f"{b['bench_cagr']:.1%} for the benchmark" if b else "")
   + (f"; the Monte Carlo median after {sres['years']} years is <b>{aed(sres['median_final'], 0)}</b>" if sres else "")
   + "." if plan else na))
q("What can I lose?", "Volatility, drawdown, skewness and kurtosis",
  (f"Volatility <b>{r['volatility']:.1%}</b>; on 1 day in 20 you'd lose at least <b>{aed(abs(r['var95_aed']), 0)}</b>; "
   f"historical worst fall <b>{r['max_drawdown']:.0%}</b>"
   + (f"; worst stress scenario <b>{aed(sres['worst_aed'], 0)}</b> ({sres['worst_name']})" if sres else "") + "."
   if r else na))
q("What drives my risk?", "Beta, factor and systematic risk analysis",
  (f"Market sensitivity (beta) <b>{r['beta']:.2f}</b>; the biggest single risk source is <b>{r['top_risk']}</b> "
   f"({r['top_risk_w']:.0%} of money, {r['top_risk_pct']:.0%} of risk); and 100% rupee exposure — "
   + (f"a 20% rupee fall alone costs <b>{aed(abs(sres['inr20_aed']), 0)}</b>." if sres and sres.get("inr20_aed") else
      "every rupee move changes your dirham value.") if r else na))
q("How do my investments interact?", "Correlation, covariance and diversification",
  (f"Average correlation <b>{r['avg_corr']:.2f}</b>; diversification ratio <b>{r['dr']:.2f}</b> (holding them together "
   f"cuts risk by about {1 - 1 / r['dr']:.0%}); {r['n']} holdings behave like <b>{r['enb']:.1f}</b> independent bets."
   if r else na))
q("How much should I allocate?", "Portfolio construction and optimization",
  (f"<b>{plan.get('method_label')}</b> for a {plan.get('risk_profile', '').lower()} investor: {plan.get('n')} positions, "
   f"largest {max((hh['weight'] for hh in hold), default=0):.0%}; {aed(plan.get('invested_aed', 0), 0)} invested in whole "
   f"shares, {aed(plan.get('cash_aed', 0), 0)} cash." if plan else na))
q("What happens if I am wrong?", "Stress testing, scenarios and robustness",
  (f"Worst case <b>{aed(sres['worst_aed'], 0)}</b>, about <b>{sres['recover_months']:.0f} months</b> to recover at the "
   f"expected return; Monte Carlo chance of ending below what you put in: <b>{sres['prob_loss']:.0%}</b>. "
   f"Weekly monitoring trades only when the benefit beats costs and NRI tax"
   + (f" — trading every week regardless would have cost {aed(b['weekly_gap'], 0)} in the backtest" if b else "")
   + "." if sres else na))
footer()
