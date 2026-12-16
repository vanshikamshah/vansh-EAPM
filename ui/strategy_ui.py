"""'Your strategy' panel on the Build page: how the default is chosen and applied, and the investor's tweaks."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import optimise as O
from core import state
from core import strategy as STR
from core.config import load_yaml


def panel(risk: str, base_limits: dict | None) -> None:
    tweaked = STR.is_tweaked()
    st.markdown("### Your strategy" + (' <span class="chip" style="background:#FBF1DC;color:#8A6420">customised'
                                       '</span>' if tweaked else ""), unsafe_allow_html=True)
    t1, t2, t3 = st.tabs(["How we set your default", "Tweak the strategy", "What's in force"])
    with t1:
        _how(risk)
    with t2:
        _tweak(risk, base_limits)
    with t3:
        df = pd.DataFrame(STR.summary(risk, base_limits))
        st.dataframe(df, hide_index=True, width="stretch",
                     column_config={"Changed": st.column_config.TextColumn("", width="small"),
                                    "Where it's applied": st.column_config.TextColumn(width="large")})
        st.caption("✎ = you changed it. The same strategy is used everywhere: Build, Customise, Backtest and the "
                   "monitoring checks on My Portfolio.")


def _how(risk: str) -> None:
    y = load_yaml("portfolio")
    m = {p: O.METHODS[y["recommended_method"][p]] for p in ("Conservative", "Moderate", "Aggressive")}
    cap = y["vol_cap"]
    sc = y["defaults"]["max_smallcap"]
    st.markdown(
        f"""
<div class="flow" style="grid-template-columns:repeat(4,1fr)">
  <div class="flow-step"><div class="eyebrow">1 · Your answers</div><b>Risk profile: {risk}</b>
  <div class="page-sub" style="font-size:.84rem">The onboarding questionnaire scores your capacity and willingness
  for risk (0–100) and your horizon.</div></div>
  <div class="flow-step"><div class="eyebrow">2 · Limits</div><b>Guard-rails</b>
  <div class="page-sub" style="font-size:.84rem">{y['defaults']['min_stocks']}–{y['defaults']['max_stocks']} stocks,
  ≤{y['defaults']['max_weight']:.0%} each, ≤{y['defaults']['max_sector_weight']:.0%} per sector, small caps ≤
  {sc['Conservative']:.0%} / {sc['Moderate']:.0%} / {sc['Aggressive']:.0%} by profile.</div></div>
  <div class="flow-step"><div class="eyebrow">3 · Method</div><b>{m[risk]}</b>
  <div class="page-sub" style="font-size:.84rem">The point on the efficient frontier that suits your profile
  (table below).</div></div>
  <div class="flow-step"><div class="eyebrow">4 · Keep it on track</div><b>Cost-aware rebalancing</b>
  <div class="page-sub" style="font-size:.84rem">Trade only when a weight drifts beyond
  ±{y['monitoring']['band_rel']:.0%} of target (or ±{y['monitoring']['band_abs']:.0%} pts) <i>and</i> the benefit beats
  costs and tax.</div></div>
</div>""", unsafe_allow_html=True)
    tbl = pd.DataFrame([
        {"Profile": "Conservative", "Method": m["Conservative"], "Goal": "Calmest possible mix",
         "Volatility cap": "—", "Small caps ≤": f"{sc['Conservative']:.0%}"},
        {"Profile": "Moderate", "Method": m["Moderate"], "Goal": "Most return per unit of risk",
         "Volatility cap": "—", "Small caps ≤": f"{sc['Moderate']:.0%}"},
        {"Profile": "Aggressive", "Method": m["Aggressive"], "Goal": "Highest expected return within a cap",
         "Volatility cap": f"{cap['Aggressive']:.0%}", "Small caps ≤": f"{sc['Aggressive']:.0%}"}])
    st.dataframe(tbl, hide_index=True, width="stretch")
    st.caption("Every method sees the same inputs: expected returns = blend of shrunk history and CAPM; risk = "
               "Ledoit–Wolf covariance of 5 years of daily returns. The other eight methods are always shown "
               "alongside for comparison. Defaults live in config/portfolio.yaml.")


def _tweak(risk: str, base_limits: dict | None) -> None:
    ov = STR.overrides()
    eff = STR.portfolio_cfg()
    lim = STR.constraints(risk, base_limits)
    er, mo = eff["expected_returns"], eff["monitoring"]

    st.markdown("**Start from a style** — then fine-tune below.")
    preset = st.radio("Style", list(STR.PRESETS), horizontal=True, label_visibility="collapsed",
                      index=list(STR.PRESETS).index(state.get("strategy_preset", "Profile default")),
                      key="strategy_preset_pick")
    st.caption(STR.PRESET_BLURB[preset])
    if preset != state.get("strategy_preset", "Profile default"):
        state.set("strategy_preset", preset)
        STR.set_overrides(_diff({**dict(STR.PRESETS[preset])}, risk, base_limits) if preset != "Profile default" else {})
        st.session_state.pop("method_pick", None)
        st.session_state["chosen_method"] = STR.PRESETS[preset].get("method", STR.default_method(risk))
        st.rerun()

    with st.form("strategy_form"):
        c1, c2 = st.columns(2)
        meths = list(O.METHODS)
        method = c1.selectbox("Construction method", meths, index=meths.index(eff["recommended_method"][risk]),
                              format_func=lambda k: O.METHODS[k] + (" (your profile's default)"
                                                                    if k == STR.default_method(risk) else ""),
                              help="Which portfolio is recommended and used for your plan and the backtest.")
        c1.caption(O.METHOD_BLURB[method])
        vol_cap = c2.slider("Volatility cap (for 'Max return at a volatility cap')", 0.12, 0.35,
                            float(eff["vol_cap"][risk]), 0.01, format="%.2f",
                            help="Highest yearly volatility allowed when chasing return. 0.20 = 20%.")
        st.markdown("**Holding limits**")
        a, b, c, d = st.columns(4)
        n_rng = a.slider("Number of stocks", 5, 40, (int(lim["min_stocks"]), int(lim["max_stocks"])))
        max_w = b.slider("Max in one stock", 0.04, 0.25, float(lim["max_weight"]), 0.01, format="%.2f")
        min_w = c.slider("Min in one stock", 0.0, 0.05, float(lim["min_weight"]), 0.005, format="%.3f")
        max_sec = d.slider("Max in one sector", 0.15, 0.60, float(lim["max_sector_weight"]), 0.05, format="%.2f")
        a, b, c, d = st.columns(4)
        max_sc = a.slider("Max in small caps", 0.0, 0.60, float(lim["max_smallcap"]), 0.05, format="%.2f")
        st.markdown("**Return & risk assumptions**")
        lb = b.select_slider("Price history used", [3, 5, 7, 10], value=int(er["lookback_years"]),
                             format_func=lambda x: f"{x} years")
        shrink = c.slider("Shrink past returns to market", 0.0, 1.0, float(er["shrink_to_market"]), 0.05,
                          help="1.0 = ignore each stock's own past return. High values guard against chasing "
                               "last year's winners.")
        capm = d.slider("Weight on CAPM", 0.0, 1.0, float(er["capm_weight"]), 0.05,
                        help="Share of the expected return that comes from beta × equity risk premium.")
        a, b, c, _ = st.columns(4)
        erp = a.slider("Equity risk premium", 0.03, 0.10, float(er["equity_risk_premium"]), 0.005, format="%.3f")
        st.markdown("**Rebalancing**")
        band_rel = b.slider("Drift band (% of target)", 0.10, 0.50, float(mo["band_rel"]), 0.05, format="%.2f")
        band_abs = c.slider("…or absolute drift (pts)", 0.01, 0.06, float(mo["band_abs"]), 0.005, format="%.3f")
        turn = st.slider("Max turnover per check", 0.10, 0.60, float(mo["max_turnover"]), 0.05, format="%.2f")
        s1, s2 = st.columns([1, 1])
        apply_ = s1.form_submit_button("Apply my strategy", type="primary", width="stretch")
        reset_ = s2.form_submit_button("Reset to my profile's default", width="stretch")

    if apply_:
        new = {"method": method, "vol_cap": vol_cap, "min_stocks": n_rng[0], "max_stocks": n_rng[1], "max_weight": max_w,
               "min_weight": min_w, "max_sector_weight": max_sec, "max_smallcap": max_sc, "lookback_years": lb,
               "shrink_to_market": shrink, "capm_weight": capm, "equity_risk_premium": erp, "band_rel": band_rel,
               "band_abs": band_abs, "max_turnover": turn}
        problems = []
        if min_w * n_rng[1] > 1:
            problems.append("minimum weight × maximum stocks is above 100%")
        if max_w * n_rng[0] < 1:
            problems.append(f"with at most {max_w:.0%} per stock you need at least {int(1 / max_w + .999)} stocks")
        if problems:
            st.error("These limits can't all be met: " + "; ".join(problems) + ".")
        else:
            STR.set_overrides(_diff(new, risk, base_limits))
            st.session_state["chosen_method"] = method
            st.session_state.pop("method_pick", None)
            st.rerun()
    if reset_:
        STR.reset()
        state.set("strategy_preset", "Profile default")
        st.session_state.pop("strategy_preset_pick", None)
        st.session_state.pop("chosen_method", None)
        st.session_state.pop("method_pick", None)
        st.rerun()
    if ov:
        st.caption("Your tweaks are kept for this session and saved with your plan when you click "
                   "**Use this portfolio as my plan**. Backtest and monitoring use them too.")


def _diff(new: dict, risk: str, base_limits: dict | None) -> dict:
    """Keep only values that differ from the profile default, so 'customised' means something."""
    from core.profile import default_constraints

    y = load_yaml("portfolio")
    d = dict(base_limits or default_constraints(risk))
    ref = {"method": y["recommended_method"][risk], "vol_cap": y["vol_cap"][risk], **d,
           **{k: y["expected_returns"][k] for k in STR.ASSUMPTION_KEYS},
           **{k: y["monitoring"][k] for k in STR.REBAL_KEYS}}
    out = {}
    for k, v in new.items():
        r = ref.get(k)
        if isinstance(v, float) and isinstance(r, (int, float)):
            if abs(v - r) > 1e-9:
                out[k] = round(v, 4)
        elif v != r:
            out[k] = v
    return out
