"""Investor Profile & IPS — six-step onboarding (brief Phase A) ending in a downloadable IPS PDF."""
from dataclasses import replace

import streamlit as st

from core import profile as P
from core import state
from core.config import app_cfg
from core.ips_pdf import build_ips
from core.themes import themes
from ui.components import aed, footer, page_header
from ui.theme import GRADIENT, GREEN, INDIGO, INK_SOFT, LINE

page_header("Your investor profile", "Six short steps. At the end you get your Investment Policy Statement "
            "(IPS) — the rulebook your portfolio must follow.", eyebrow="Plan · Phase A")

STEPS = ["About you", "Your money", "Risk", "Theme", "Rules", "Review"]
if "ob_draft" not in st.session_state:
    saved = P.load()
    st.session_state.ob_draft = saved or P.InvestorProfile()
    st.session_state.ob_step = 5 if saved else 0
d: P.InvestorProfile = st.session_state.ob_draft
step = st.session_state.get("ob_step", 0)

# ── step tracker ─────────────────────────────────────────────────────────────
dots = []
for i, name in enumerate(STEPS):
    done, cur = i < step, i == step
    bg = (GRADIENT if cur else GREEN) if (done or cur) else "#ECE6DA"
    fg = "#FFFFFF" if (done or cur) else INK_SOFT
    dots.append(f'<div style="display:flex;align-items:center;gap:.45rem;opacity:{1 if done or cur else .75}">'
                f'<div style="width:28px;height:28px;border-radius:50%;background:{bg};color:{fg};display:flex;'
                f'align-items:center;justify-content:center;font-size:.78rem;font-weight:700">{"✓" if done else i + 1}</div>'
                f'<span style="font-size:.86rem;font-weight:{700 if cur else 500}">{name}</span></div>')
st.markdown('<div class="card" style="display:flex;gap:1.1rem;flex-wrap:wrap;padding:.8rem 1.1rem;'
            'margin-bottom:1rem">' + "".join(dots) + "</div>", unsafe_allow_html=True)


def nav(back: bool = True, next_label: str = "Continue →") -> bool:
    c1, c2, _ = st.columns([1, 1.4, 4])
    if back and c1.button("← Back", key=f"back{step}"):
        st.session_state.ob_step = step - 1
        st.rerun()
    return c2.button(next_label, type="primary", key=f"next{step}")


def go(n: int) -> None:
    st.session_state.ob_step = n
    st.rerun()


def start_draft(profile: P.InvestorProfile, at_step: int, new: bool) -> None:
    """Load a profile into the wizard. Risk answers are cleared so the radios follow the new draft."""
    for k in [k for k in st.session_state if str(k).startswith("q_")]:
        del st.session_state[k]
    st.session_state.ob_draft = profile
    st.session_state.ob_new = new
    go(at_step)


# A blank profile in progress: the saved one stays in force until "Save my profile" is clicked.
if st.session_state.get("ob_new") and P.load() is not None:
    note, back_btn = st.columns([3.4, 1.6])
    note.info("You're filling in a **new profile**. Your saved profile is still in use until you click "
              "**Save my profile** on the last step.")
    if back_btn.button("↩ Keep saved profile", width="stretch",
                       help="Throw away this blank form and go back to your saved profile."):
        start_draft(P.load(), 5, new=False)


# ── 1. About you ─────────────────────────────────────────────────────────────
if step == 0:
    st.markdown("### About you")
    st.caption("This pilot is for Non-Resident Indians in the Gulf investing in Indian shares via the "
               "Portfolio Investment Scheme (PIS).")
    with st.container(border=True):
        name = st.text_input("Your name (optional — printed on the IPS)", d.name)
        country = st.selectbox("Country of residence", P.COUNTRIES, index=P.COUNTRIES.index(d.country))
        acct = st.radio("Bank account used for investing", ["NRE", "NRO"], index=["NRE", "NRO"].index(d.account_type),
                        captions=["Repatriable — money (and gains) can go back to the Gulf freely.",
                                  "Non-repatriable — for income earned in India; repatriation is limited."],
                        horizontal=True)
    if nav(back=False):
        st.session_state.ob_draft = replace(d, name=name, country=country, account_type=acct)
        go(1)

# ── 2. Your money ────────────────────────────────────────────────────────────
elif step == 1:
    st.markdown("### Your money and your goal")
    from core import currency as C

    with st.container(border=True):
        goal_opts = ["AED", "INR"]
        goal = st.radio("What currency is your goal in?", goal_opts, horizontal=True,
                        index=goal_opts.index(getattr(d, "goal_currency", "AED") or "AED"),
                        captions=["Dirhams — e.g. you'll spend the money in the Gulf",
                                  "Rupees — e.g. a home or family needs in India"],
                        help="Sets the default display currency (you can switch any time in the top bar).")
        # amounts are entered in the display currency and stored in AED
        fx_now = C.live_fx()
        k = fx_now if C.is_inr() else 1.0
        cur = C.code()
        c1, c2 = st.columns(2)
        amount = c1.number_input(f"Amount to invest ({cur})", min_value=1000.0 * k, step=1000.0 * k,
                                 value=float(d.amount_aed) * k, format="%.2f") / k
        topup = c2.number_input(f"Optional monthly top-up ({cur})", min_value=0.0, step=500.0 * k,
                                value=float(d.monthly_topup_aed) * k, format="%.2f") / k
        c1.caption("You'll send dirhams; we convert at today's rate (₹" + f"{fx_now:.3f} per dirham)."
                   if C.is_inr() else "Converted to rupees at the live rate when you invest.")
        keys = list(P.OBJECTIVES)
        obj = st.radio("What is this money for?", keys, index=keys.index(d.objective),
                       format_func=lambda k: P.OBJECTIVES[k][0],
                       captions=[P.OBJECTIVES[k][1] for k in keys], horizontal=True)
        hz = st.segmented_control("Time horizon", list(P.HORIZONS), default=d.horizon,
                                  format_func=P.HORIZONS.get) or d.horizon
        if hz == "<1":
            st.warning("Shares are unsuitable for money needed within a year: prices can fall sharply in the "
                       "short run, and any gains would be taxed as short-term (20% + cess for NRIs).", icon="⚠️")
    if nav():
        st.session_state.ob_draft = replace(d, amount_aed=amount, monthly_topup_aed=topup, objective=obj, horizon=hz,
                                            goal_currency=goal)
        C.set_view(goal)                      # the goal currency becomes the default display currency
        go(2)

# ── 3. Risk questionnaire ────────────────────────────────────────────────────
elif step == 2:
    st.markdown("### How much risk is right for you?")
    st.caption("Eight quick questions. There are no right answers — be honest; the portfolio is built around them.")
    answers = {}
    with st.container(border=True):
        for key, q, opts in P.QUESTIONS:
            labels = [o[0] for o in opts]
            prev = d.answers.get(key)
            answers[key] = st.radio(q, labels, index=labels.index(prev) if prev in labels else None, key=f"q_{key}")
    complete = all(answers.values())
    score = P.score_answers({k: v for k, v in answers.items() if v})
    computed = P.profile_from_score(score)
    if complete:
        st.markdown(
            f'<div class="card"><div class="kpi-label">Your risk score</div><div class="kpi-value">{score}/100 · '
            f'{computed}</div><div style="height:10px;background:#F1EDE4;border-radius:6px;margin-top:.5rem">'
            f'<div style="width:{score}%;height:10px;background:{GRADIENT};border-radius:6px"></div></div>'
            f'<div class="kpi-sub" style="margin-top:.4rem">0–39 Conservative · 40–69 Moderate · 70–100 Aggressive. '
            f'We\'ll build the portfolio that gives the best expected return for this level of risk.</div></div>',
            unsafe_allow_html=True)
        override = st.toggle("I'd like a different risk profile", value=d.overridden)
        chosen, reason = computed, ""
        if override:
            opts_ = ["Conservative", "Moderate", "Aggressive"]
            chosen = st.radio("Use this profile instead", opts_, horizontal=True,
                              index=opts_.index(d.risk_profile if d.overridden else computed))
            reason = st.text_input("Why? (recorded in your IPS)", d.override_reason)
            if chosen != computed:
                st.warning(f"You're choosing **{chosen}** although your answers suggest **{computed}**. "
                           "This is recorded in your IPS as an investor override.", icon="⚠️")
    else:
        st.info("Answer all eight questions to see your risk profile.")
    if nav() and complete:
        st.session_state.ob_draft = replace(
            d, answers=answers, risk_score=score, computed_profile=computed, risk_profile=chosen,
            override_reason=reason if chosen != computed else "",
            constraints=P.default_constraints(chosen) if chosen != d.risk_profile else d.constraints)
        go(3)

# ── 4. Theme ─────────────────────────────────────────────────────────────────
elif step == 3:
    st.markdown("### Pick your theme")
    st.caption("Your theme sets the guardrails: the app will never add a stock outside it on its own.")
    th = {k: v for k, v in themes().items() if k != "all_market"}
    sel = st.session_state.get("ob_theme", d.theme)
    cols = st.columns(3)
    for i, (k, v) in enumerate(th.items()):
        with cols[i % 3]:
            on = k == sel
            st.markdown(
                f'<div class="card" style="margin-bottom:.4rem;border:{"2px solid " + INDIGO if on else "1px solid " + LINE};'
                f'{"background:linear-gradient(135deg,#FFFFFF 0%,#EEF2FA 100%);" if on else ""}'
                f'min-height:140px"><div class="step-t">{v["label"]}{" ✓" if on else ""}</div>'
                f'<div class="step-d">{v["blurb"]}</div>'
                + (f'<div class="step-d" style="color:#8A5A0B">⚠️ {v["disclaimer"]}</div>' if v.get("disclaimer") else "")
                + "</div>", unsafe_allow_html=True)
            if st.button("Selected" if on else "Choose", key=f"th_{k}", type="primary" if on else "secondary",
                         width="stretch"):
                st.session_state.ob_theme = k
                st.rerun()
    if nav():
        st.session_state.ob_draft = replace(d, theme=sel, benchmark=P.suggested_benchmark(sel))
        go(4)

# ── 5. Rules ─────────────────────────────────────────────────────────────────
elif step == 4:
    st.markdown("### Your rules")
    c = dict(d.constraints)
    with st.container(border=True):
        st.markdown("**Portfolio limits** (defaults suit a " + d.risk_profile.lower() + " investor)")
        c1, c2 = st.columns(2)
        lo, hi = c1.slider("Number of stocks", 5, 40, (int(c["min_stocks"]), int(c["max_stocks"])))
        wlo, whi = c2.slider("Weight per stock (%)", 0, 30, (int(round(c["min_weight"] * 100)),
                                                              int(round(c["max_weight"] * 100))))
        sec = c1.slider("Max in any one sector (%)", 10, 100, int(round(c["max_sector_weight"] * 100)), 5)
        small = c2.slider("Max in small-caps (%)", 0, 100, int(round(c["max_smallcap"] * 100)), 5)
        if hi * whi < 100:
            st.error(f"{hi} stocks × {whi}% max can't reach 100% — raise the max weight or the number of stocks.")
        if lo * wlo > 100:
            st.error(f"{lo} stocks × {wlo}% minimum is more than 100% — lower the minimum weight.")
        c.update(min_stocks=lo, max_stocks=hi, min_weight=wlo / 100, max_weight=whi / 100,
                 max_sector_weight=sec / 100, max_smallcap=small / 100)
    with st.container(border=True):
        st.markdown("**Exclusions** (never bought, never re-added)")
        from core.universe import build_universe

        @st.cache_data(ttl=6 * 3600, show_spinner=False)
        def _uni(demo):
            return build_universe()

        uni = _uni(state.demo_mode())
        industries = sorted(i for i in uni["industry"].unique() if i != "Unclassified")
        ex_ind = st.multiselect("Sectors to exclude", industries, default=[i for i in d.exclude_industries if i in industries])
        ex_sym = st.multiselect("Stocks to exclude", sorted(uni["symbol"]), default=d.exclude_symbols)
    with st.container(border=True):
        st.markdown("**Liquidity, benchmark and monitoring**")
        c1, c2 = st.columns(2)
        from core import currency as C

        kx = C.live_fx() if C.is_inr() else 1.0
        liq = c1.number_input(f"Money you might withdraw ({C.code()})", 0.0, float(d.amount_aed) * kx,
                              float(d.liquidity_aed) * kx, 1000.0 * kx) / kx
        when = c2.selectbox("When might you need it?", ["Not expected", "Within 1 year", "In 1–3 years",
                                                        "In 3–5 years", "After 5 years"],
                            index=["Not expected", "Within 1 year", "In 1–3 years", "In 3–5 years",
                                   "After 5 years"].index(d.liquidity_when))
        benches = app_cfg()["benchmarks"]
        sug = P.suggested_benchmark(d.theme)
        bm = c1.selectbox("Benchmark", list(benches), index=list(benches).index(d.benchmark if d.benchmark in benches else sug),
                          format_func=benches.get, help=f"Suggested for your theme: {benches.get(sug, sug)}")
        freq = c2.segmented_control("Check my portfolio", P.FREQUENCIES, default=d.monitoring) or d.monitoring
        mode = st.radio("When a check finds a worthwhile trade…", ["propose", "auto"],
                        index=["propose", "auto"].index(d.approval_mode), horizontal=True,
                        format_func={"propose": "Propose trades — I approve", "auto": "Auto-apply to my paper portfolio"}.get)
        if mode == "auto":
            st.info("In real life, a service that trades without asking you each time is *discretionary portfolio "
                    "management* and needs SEBI PMS registration. Here it's a simulation on a paper portfolio.", icon="ℹ️")
    if nav():
        st.session_state.ob_draft = replace(d, constraints=c, exclude_industries=ex_ind, exclude_symbols=ex_sym,
                                            liquidity_aed=liq, liquidity_when=when, benchmark=bm,
                                            monitoring=freq, approval_mode=mode)
        go(5)

# ── 6. Review & IPS ──────────────────────────────────────────────────────────
else:
    th = themes()[d.theme]
    benches = app_cfg()["benchmarks"]
    st.markdown("### Review your Investment Policy Statement")
    c1, c2, c3 = st.columns(3)
    blocks = [
        (c1, "You", [("Resident of", d.country), ("Account", f"{d.account_type} via PIS"),
                     ("Investing", aed(d.amount_aed)), ("Monthly top-up", aed(d.monthly_topup_aed) if d.monthly_topup_aed else "—")]),
        (c2, "Goal & risk", [("Objective", P.OBJECTIVES[d.objective][0]), ("Horizon", P.HORIZONS[d.horizon]),
                             ("Risk score", f"{d.risk_score}/100"),
                             ("Profile", d.risk_profile + (" (override)" if d.overridden else ""))]),
        (c3, "Theme & rules", [("Theme", th["label"]), ("Stocks", f"{d.constraints['min_stocks']}–{d.constraints['max_stocks']}"),
                               ("Per stock", f"{d.constraints['min_weight']:.0%}–{d.constraints['max_weight']:.0%}"),
                               ("Benchmark", benches.get(d.benchmark, d.benchmark))]),
    ]
    for col, title, rows in blocks:
        body = "".join(f'<div style="display:flex;justify-content:space-between;gap:.6rem;padding:.28rem 0;'
                       f'border-bottom:1px solid #F1EDE4"><span style="color:{INK_SOFT};font-size:.86rem">{k}</span>'
                       f'<span style="font-weight:600;font-size:.9rem;text-align:right">{v}</span></div>' for k, v in rows)
        col.markdown(f'<div class="card"><div class="eyebrow">{title}</div>{body}</div>', unsafe_allow_html=True)
    st.caption("Need to change something?")
    edit = st.columns(5)
    for i, nm in enumerate(STEPS[:-1]):
        if edit[i].button(f"✎ {nm}", key=f"edit{i}", width="stretch"):
            go(i)
    n1, _ = st.columns([1.6, 3])
    if n1.button("＋ New profile", width="stretch",
                 help="Opens a blank form at step 1. Your saved profile is kept until you save the new one."):
        start_draft(P.InvestorProfile(), 0, new=True)

    st.markdown("")
    a, b, c = st.columns([1.3, 1.3, 2])
    if a.button("Save my profile", type="primary"):
        P.save(d)
        st.session_state.ob_new = False
        from core import journey

        journey.record("profile", {"risk_profile": d.risk_profile, "score": d.risk_score, "theme": d.theme,
                                   "horizon": d.horizon, "amount_aed": d.amount_aed})
        state.set("investor_profile", d.to_state())
        state.set("screen_settings", None)      # funnel now follows the profile
        state.set("funnel_result", None)
        state.set("portfolio_plan", None)
        st.success("Saved. Your funnel and portfolio will now follow this profile.")
    plan = state.get("portfolio_plan")
    b.download_button("Download IPS (PDF)", build_ips(d, plan), file_name="Investment_Policy_Statement.pdf",
                      mime="application/pdf")
    if c.button("Build my portfolio →"):
        P.save(d)
        st.session_state.ob_new = False
        state.set("investor_profile", d.to_state())
        state.set("screen_settings", None)
        state.set("funnel_result", None)
        st.switch_page("pages/build.py")
    st.caption("The IPS includes your proposed portfolio once you've built one.")

footer()
