"""Monitoring & Rebalancing — scheduled checks, proposals to approve, and the 'simulate last N weeks' demo."""
import json
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import rebalance as RB
from core import state
from core.config import app_cfg, load_yaml
from ui import live
from ui import paper_ctx as P
from core import currency as C
from ui.components import aed, footer, inr_view_note, kpi, page_header
from ui.theme import AMBER, INDIGO, MUTED, PINK

page_header("Monitoring & rebalancing", "Monitor often, trade only when it's worth it: every check re-scores your "
            "holdings, and trades are proposed only when the benefit beats the full cost — NRI tax included.",
            eyebrow="Own · Section 13")

st_ = P.store()
tab_live, tab_sim = st.tabs(["📅 My portfolio's checks", "🎬 Simulate the last N weeks"])

with tab_live:
    if not st_.exists():
        st.info("Start your paper portfolio on the *My Portfolio* page first.", icon="🧱")
        if st.button("Go to My Portfolio →"):
            st.switch_page("pages/portfolio.py")
    else:
        s = P.settings(st_)
        last = st_.last_check()
        days = load_yaml("portfolio")["monitoring"]["check_every_days"].get(s["frequency"])
        ref = pd.Timestamp(last["as_of"]) if last else pd.Timestamp(st_.meta()["created"])
        nxt = (ref + pd.Timedelta(days=days)).date() if days else None
        with st.container(border=True):
            c1, c2, c3 = st.columns(3)
            freq = c1.selectbox("Check frequency", ["Manual", "Weekly", "Monthly", "Quarterly"],
                                index=["Manual", "Weekly", "Monthly", "Quarterly"].index(s["frequency"]))
            mode = c2.selectbox("When a trade is worth it", ["propose", "auto"], index=["propose", "auto"].index(s["approval"]),
                                format_func={"propose": "Propose — I approve", "auto": "Auto-apply (paper only)"}.get)
            if (freq, mode) != (s["frequency"], s["approval"]):
                st_.set_meta(frequency=freq, approval_mode=mode)
                st.rerun()
            c3.markdown(f"**Last check:** {last['as_of'] if last else 'never'}  \n**Next due:** "
                        f"{nxt or 'when you run one'}" + ("  \n*Runs automatically when you open the app.*" if days else ""))
            if mode == "auto":
                st.caption("In real life, trading without asking you each time is discretionary portfolio management and "
                           "needs SEBI PMS registration. Here it only changes the paper portfolio.")

        if st.button("Run this week's check now", type="primary"):
            with st.spinner("Re-scoring holdings, checking drift, pricing trades and NRI tax…"):
                try:
                    rep = P.run_live_check(st_, "manual")
                    state.set("last_report", rep)
                    st.rerun()               # refresh 'last check / next due' above
                except Exception as e:
                    st.error(f"The check couldn't run: {e}")
        last = st_.last_check()
        if last:
            rep = last["report"]
            P.render_report(rep, "Latest check")
            if last["status"] == "pending":
                a, b, _ = st.columns([1, 1, 3])
                if a.button("✅ Approve trades", type="primary"):
                    ctx = P.check_context(st_)
                    n = RB.apply_check(st_, last["id"], ctx.prices, ctx.fx, date.today())
                    st.success(f"Done — {n} paper trade(s) booked at today's prices. See My Portfolio.")
                    st.rerun()
                if b.button("✖ Reject"):
                    st_.set_check_status(last["id"], "rejected")
                    st.rerun()
            elif last.get("status") in ("approved", "auto-applied"):
                st.caption(f"Status: {last['status']}.")

        ch = st_.checks()
        if len(ch):
            st.markdown("### Check history")
            _reps = [json.loads(r) for r in ch["report"]]
            ch["what happened"] = [C.localise(r_["decision_text"], r_.get("fx")) for r_ in _reps]
            ch["value_aed"] = [C.to_view(r_["value_aed"], fx=r_.get("fx")) for r_ in _reps]
            st.dataframe(ch[["as_of", "kind", "status", "value_aed", "what happened"]].iloc[::-1], hide_index=True,
                         width="stretch", column_config={
                             "value_aed": st.column_config.NumberColumn("Value", format=C.col_fmt(0)),
                             "what happened": st.column_config.TextColumn(width="large")})

with tab_sim:
    st.markdown("Replays the engine on **your plan** over recent weeks — funding a separate simulation portfolio N weeks "
                "ago and running a check at every week's close, using only the data available that week. Your real "
                "paper portfolio isn't touched.")
    plan = state.get("portfolio_plan")
    if not plan:
        st.info("Build and save a plan first (Build Portfolio).", icon="🧱")
    else:
        c1, c2, c3 = st.columns([2, 1.4, 1])
        n = c1.slider("Weeks to replay", 4, 52, 26)
        auto = c2.toggle("Auto-approve proposals", value=True)
        go_ = c3.button("Simulate", type="primary")
        if go_:
            from core import fx as FX
            from core import optimise as O
            from core import simulate as SIM
            from core.data import get_history
            from core.profile import default_constraints
            from core.universe import build_universe

            prof = state.get("investor_profile") or {}
            risk = plan.get("risk_profile") or prof.get("risk_profile", "Moderate")
            bench = plan.get("benchmark", "^NSEI")
            bar = st.progress(0.0, text="Loading history…")
            uni = build_universe().set_index("symbol")
            h = get_history(uni.index.tolist() + [bench])
            meta = uni.loc[[x for x in h.close.columns if x in uni.index], ["name", "industry", "cap_bucket", "nri_restricted"]]
            fx = FX.history(date.today() - timedelta(days=1500))
            hz = load_yaml("scenarios")["monte_carlo"]["horizon_years"].get(prof.get("horizon", "3-5"), 5)
            out = SIM.simulate(n, pd.Series(plan["weights"]), float(plan.get("amount_aed") or 100000), h.close, h.volume,
                               bench, fx, meta, risk, plan.get("theme", "all_market"), prof.get("horizon", "3-5"),
                               O.Constraints.from_dict(__import__("core.strategy", fromlist=["x"]).constraints(risk, prof.get("constraints"))),
                               plan.get("method") or O.recommended(risk), plan.get("locked", []),
                               plan.get("excluded", []), app_cfg()["risk_free"]["rate"], hz, auto,
                               lambda f, m: bar.progress(f, text=m))
            bar.empty()
            out.pop("store")
            state.set("sim_out", out)
        out = state.get("sim_out")
        if out:
            ch, tr, v = out["checks"], out["trades"], out["values"]
            bh_s, bench_s = out["buyhold"], out["bench"]
            if C.is_inr():                      # each day's dirham value × that day's rate = the rupee value
                from core import fx as FX

                _fxh = FX.history(v.index.min().date() - timedelta(days=10))

                def _inr(s):
                    return s * _fxh.reindex(_fxh.index.union(s.index)).ffill().bfill().reindex(s.index)

                v, bh_s, bench_s = _inr(v), _inr(bh_s), _inr(bench_s)

            def VV(x):
                return C.fmt_inr(x, 0) if C.is_inr() else C.fmt_aed(x, 0)
            rebal = tr[tr["check_id"].notna()]
            k = st.columns(4)
            with k[0]:
                kpi("Checks run", f"{len(ch)}", f"{(ch['status'] == 'no_trade').sum()} said 'no trade needed'")
            with k[1]:
                kpi("Checks that traded", f"{ch['status'].isin(['approved', 'auto-applied']).sum()}",
                    f"{len(rebal)} trades after the first purchase")
            with k[2]:
                kpi("Rebalancing cost + TDS", VV(float(((rebal['cost_inr'] + rebal['tax_inr']) / (1.0 if C.is_inr() else rebal['fx'])).sum()) if len(rebal) else 0),
                    "only when the benefit was bigger")
            with k[3]:
                kpi("Final value", VV(float(v.iloc[-1])), f"buy & hold {VV(float(bh_s.iloc[-1]))}",
                    delta=float(v.iloc[-1] / bh_s.iloc[-1] - 1),
                    help_text="Delta = versus simply holding the starting portfolio.")
            fig = go.Figure()
            fig.add_scatter(x=v.index, y=v, name="With weekly checks", line=dict(color=INDIGO, width=3))
            fig.add_scatter(x=bh_s.index, y=bh_s, name="Buy & hold", line=dict(color=AMBER, width=1.6))
            fig.add_scatter(x=bench_s.index, y=bench_s, name=f"Benchmark ({C.code()})",
                            line=dict(color=MUTED, width=1.6, dash="dot"))
            for d in pd.to_datetime(ch.loc[ch["status"].isin(["approved", "auto-applied"]), "as_of"]):
                fig.add_vline(x=d, line_color=PINK, line_dash="dot")
            fig.update_layout(height=380, title=dict(text=f"Simulated value in {C.code()} (pink lines = weeks that traded)"))
            fig.update_yaxes(tickprefix=C.prefix(), tickformat=",.0f")
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            inr_view_note()
            ch = ch.copy()
            _reps = [json.loads(r) for r in ch["report"]]
            ch["what happened"] = [C.localise(r_["decision_text"], r_.get("fx")) for r_ in _reps]
            ch["value_aed"] = [C.to_view(r_["value_aed"], fx=r_.get("fx")) for r_ in _reps]
            st.dataframe(ch[["as_of", "status", "value_aed", "what happened"]], hide_index=True, width="stretch",
                         column_config={"value_aed": st.column_config.NumberColumn("Value", format=C.col_fmt(0)),
                                        "what happened": st.column_config.TextColumn(width="large")})
            wk = st.selectbox("Open a week's report", ch["as_of"].tolist()[::-1])
            P.render_report(json.loads(ch.loc[ch["as_of"] == wk, "report"].iloc[0]), "Simulated check")
footer()
