"""My Portfolio — the paper portfolio, marked to market in AED with the price / currency split."""
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import paper, state
from core.config import app_cfg
from core.market_clock import is_market_open, now_ist
from ui import live
from ui import paper_ctx as P
from core import currency as C
from ui.components import aed, footer, inr_view_note, kpi, page_header
from ui.theme import ACCENT, CYAN, INDIGO, MUTED, PINK

page_header("My Portfolio", "Your paper portfolio, live — in dirhams every unit of profit or loss is split into the "
            "share-price effect and the rupee effect.", eyebrow="Own · Section 13")

st_ = P.store()
if not st_.exists():
    plan = state.get("portfolio_plan")
    st.markdown('<div class="soon"><div class="eyebrow">No paper portfolio yet</div>'
                '<div class="step-t">Start a simulated portfolio from your plan</div>'
                '<div class="step-d">We convert your AED at today\'s rate (less the bank\'s spread), buy whole shares at '
                'today\'s prices with every Indian charge included, and track it from here. No real money moves and no '
                'order is ever sent to a broker.</div></div>', unsafe_allow_html=True)
    if not plan:
        if st.button("Build a portfolio first →", type="primary"):
            st.switch_page("pages/build.py")
    elif st.button(f"Start my paper portfolio with {aed(float(plan.get('amount_aed') or 100000), 0)}", type="primary"):
        with st.spinner("Converting AED, buying whole shares…"):
            try:
                P.start_portfolio(plan)
                st.rerun()
            except Exception as e:
                st.error(f"Couldn't start the portfolio: {e}")
    footer()
    st.stop()

rep = state.get("auto_check_report")
if rep:
    st.info(f"📅 Your scheduled check ran automatically: {rep['decision_text']} See *Monitoring & Rebalancing*.",
            icon="✅")
    state.set("auto_check_report", None)

meta = st_.meta()
bench = meta.get("benchmark", "^NSEI")
bname = app_cfg()["benchmarks"].get(bench, bench)
open_now = is_market_open()


@st.fragment(run_every=60 if open_now else None)
def live_panel() -> None:
    held = list(st_.positions().index)
    try:
        px = P.prices_now(held + [bench])
        fxr = live.fx_rate()
    except Exception as e:
        st.error(f"Couldn't load prices right now ({e}). Try Demo data in the sidebar.")
        return
    fx_now = fxr.inr_per_aed
    v = paper.valuation(st_, px, fx_now)
    I = v["inr"]                                   # rupee-native figures (historical ones at their trade-date values)
    INR = C.is_inr()
    st.caption(f"🟢 NSE open — refreshing every 60 s · last refresh {now_ist():%H:%M:%S} IST" if open_now
               else f"⚪ NSE closed — showing last close · checked {now_ist():%H:%M} IST")
    b_ret = None
    if meta.get("bench_start") and bench in px:
        b_ret = px[bench] / meta["bench_start"] - 1 if INR else \
            (px[bench] / meta["bench_start"]) * (meta["fx_start"] / fx_now) - 1
    my_ret = I["return"] if INR else v["total_return"]
    k = st.columns(4)
    with k[0]:
        kpi("Portfolio value", aed(v["total_aed"], inr=I["total"] if INR else None),
            "holdings at live prices + cash", "Holdings at live prices plus cash" +
            (", in rupees." if INR else ", converted at the live rate."))
    with k[1]:
        if INR:
            kpi("Total return", aed(None, inr=I["pnl"]), f"on {aed(None, 0, inr=I['invested'])} invested since "
                f"{meta['created']}", delta=I["return"], help_text="Share-price moves, costs and tax — in rupees.")
        else:
            kpi("Total return", aed(v["total_pnl"]), f"on {aed(v['invested_aed'], 0)} invested since {meta['created']}",
                delta=v["total_return"], help_text="Everything: price moves, the rupee, costs and tax.")
    with k[2]:
        kpi(f"vs {bname}", "—" if b_ret is None else f"{my_ret - b_ret:+.2%}",
            "" if b_ret is None else f"benchmark {b_ret:+.2%} in {C.code()}",
            f"Your return minus the benchmark's, both in {C.code()}.")
    with k[3]:
        kpi("Cash", aed(v["cash_aed"], inr=I["cash"] if INR else None), "uninvested, in your NRE/NRO account")
    k = st.columns(4)
    if INR:
        with k[0]:
            kpi("Unrealised P&L", aed(None, inr=I["unrealised"]), "share prices vs your buy prices")
        with k[1]:
            kpi("Invested", aed(None, 0, inr=I["invested"]), "rupees received on each deposit date")
        with k[2]:
            kpi("Realised P&L", aed(None, inr=I["realised_net"]), "on sales, after costs and TDS")
        with k[3]:
            kpi("Costs & TDS paid", aed(None, inr=I["costs"] + I["taxes"]),
                f"costs {aed(None, 0, inr=I['costs'])} · TDS {aed(None, 0, inr=I['taxes'])}",
                "Rupee amounts on each trade date: brokerage, STT, fees, GST, stamp, PIS, slippage, FX spread, NRI TDS.")
    else:
        with k[0]:
            kpi("Stock-price effect", aed(v["price_effect"]), "share prices moved (at your buy FX)",
                "Σ shares × (price now − buy price) ÷ FX at purchase.")
        with k[1]:
            kpi("Currency effect", aed(v["fx_effect"]),
                f"{meta.get('inception_fx', 0):.3f} → {fx_now:.3f} rupees per dirham",
                "Σ shares × price now × (1/FX now − 1/FX at purchase): what the rupee did to your dirhams.")
        with k[2]:
            kpi("Realised P&L", aed(v["realised_net"]), "on sales, after costs and TDS (at each sale's rate)")
        with k[3]:
            kpi("Costs & TDS paid", aed(v["costs_aed"] + v["taxes_aed"]),
                f"costs {aed(v['costs_aed'], 0)} · TDS {aed(v['taxes_aed'], 0)}",
                "At each trade date's rate: brokerage, STT, fees, GST, stamp, PIS, slippage, FX spread and NRI TDS.")
    inr_view_note()

    H = v["holdings"].copy()
    if len(H):
        tgt = pd.Series(meta.get("targets", {}), dtype=float)
        H["target"] = tgt.reindex(H.index)
        H["LT status"] = ["✓ long-term" if r["next_lt_days"] != r["next_lt_days"] else f"long-term in {int(r['next_lt_days'])} days"
                          for _, r in H.iterrows()]
        money = C.col_fmt(0)
        if INR:
            show = pd.DataFrame({"symbol": H.index, "shares": H["shares"], "avg_cost": H["avg_cost_inr"],
                                 "price": H["price_inr"], "value": H["value_inr"], "weight": H["weight"],
                                 "target": H["target"], "unrealised": H["unrealised_inr"], "LT status": H["LT status"]})
        else:                                      # avg cost at each lot's buy-date rate; price & value at the live rate
            show = pd.DataFrame({"symbol": H.index, "shares": H["shares"], "avg_cost": H["cost_aed"] / H["shares"],
                                 "price": H["price_inr"] / fx_now, "value": H["value_aed"], "weight": H["weight"],
                                 "target": H["target"], "unrealised": H["unrealised"], "price_effect": H["price_effect"],
                                 "fx_effect": H["fx_effect"], "LT status": H["LT status"]})
        st.dataframe(show.sort_values("value", ascending=False), hide_index=True, width="stretch", column_config={
            "symbol": "Stock", "shares": st.column_config.NumberColumn("Shares", format="%d"),
            "avg_cost": st.column_config.NumberColumn(f"Avg cost ({C.code()})", format=C.col_fmt(2)),
            "price": st.column_config.NumberColumn(f"Price ({C.code()})", format=C.col_fmt(2)),
            "value": st.column_config.NumberColumn("Value", format=money),
            "weight": st.column_config.NumberColumn("Weight", format="percent"),
            "target": st.column_config.NumberColumn("Target", format="percent"),
            "unrealised": st.column_config.NumberColumn("Unrealised P&L", format=money),
            "price_effect": st.column_config.NumberColumn("Price effect", format=money),
            "fx_effect": st.column_config.NumberColumn("Currency effect", format=money)})
        fig = go.Figure()
        if INR:
            h2 = H.sort_values("unrealised_inr")
            fig.add_bar(y=h2.index, x=h2["unrealised_inr"], name="Unrealised P&L", orientation="h",
                        marker_color=[INDIGO if x >= 0 else PINK for x in h2["unrealised_inr"]])
            title = "Each holding's unrealised P&L in rupees"
        else:
            h2 = H.sort_values("unrealised")
            fig.add_bar(y=h2.index, x=h2["price_effect"], name="Stock-price effect", orientation="h", marker_color=INDIGO)
            fig.add_bar(y=h2.index, x=h2["fx_effect"], name="Currency effect", orientation="h", marker_color=PINK)
            title = "Where each holding's AED P&L came from"
        fig.update_layout(barmode="relative", height=max(300, 24 * len(h2)), hovermode="y unified",
                          title=dict(text=title))
        fig.update_xaxes(tickprefix=C.prefix())
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


live_panel()

# ── value over time ──────────────────────────────────────────────────────────
INRV = C.is_inr()
st.markdown("### Value over time")
try:
    held_all = list(dict.fromkeys(st_.trades()["symbol"].tolist()))
    h = live.history(held_all + [bench], years=2)
    fxh = live.fx_history(date.today() - timedelta(days=800))
    vh = paper.value_history(st_, h.close, fxh)
    if len(vh) > 1:
        fxd = fxh.reindex(fxh.index.union(vh.index)).ffill().reindex(vh.index)
        cl_ = st_.cash_ledger()
        put_in = float(cl_.loc[cl_["kind"] == "deposit_gross", "amount_inr"].sum()) if INRV else st_.contributions_aed()
        if INRV:                                   # each day's value at that day's rate = the rupee value
            vh = vh * fxd
            bp = h.close[bench].reindex(vh.index).ffill()
        else:
            bp = h.close[bench].reindex(vh.index).ffill() / fxd
        bv = bp / bp.iloc[0] * put_in
        f2 = go.Figure()
        f2.add_scatter(x=vh.index, y=vh, name="Your portfolio", line=dict(color=INDIGO, width=2.8), fill="tozeroy",
                       fillcolor="rgba(79,70,229,0.07)")
        f2.add_scatter(x=bv.index, y=bv, name=f"{bname} ({C.code()})", line=dict(color=MUTED, width=1.6))
        f2.add_hline(y=put_in, line_dash="dot", line_color=CYAN, annotation_text="money put in")
        f2.update_layout(height=320)
        f2.update_yaxes(tickprefix=C.prefix(), tickformat=",.0f")
        st.plotly_chart(f2, width="stretch", config={"displayModeBar": False})
    else:
        st.caption("The value chart fills in from the next trading day.")
except Exception as e:
    st.caption(f"Value history unavailable: {e}")

# ── ledger (historical amounts at each transaction date's rate) ──────────────
t1, t2, t3, t4 = st.tabs(["Trade history", "Lots", "Cash ledger", "Overrides"])
k_ = 1.0 if INRV else None
with t1:
    tr = st_.trades()
    if len(tr):
        div = 1.0 if INRV else tr["fx"]
        tr["price_v"] = tr["price_inr"] / div
        tr["value_v"] = tr["value_inr"] / div
        tr["cost_v"] = tr["cost_inr"] / div
        tr["tds_v"] = tr["tax_inr"] / div
        st.dataframe(tr[["date", "side", "symbol", "shares", "price_v", "value_v", "cost_v", "tds_v", "reason"]]
                     .iloc[::-1], hide_index=True, width="stretch", column_config={
                         "price_v": st.column_config.NumberColumn(f"Price ({C.code()})", format=C.col_fmt(2)),
                         "value_v": st.column_config.NumberColumn("Value", format=C.col_fmt(0)),
                         "cost_v": st.column_config.NumberColumn("Costs", format=C.col_fmt(2)),
                         "tds_v": st.column_config.NumberColumn("TDS", format=C.col_fmt(2))})
        st.caption("Amounts at each trade date's exchange rate." if not INRV else "Rupee amounts as traded.")
with t2:
    lots = st_.lots()
    div = 1.0 if INRV else lots["fx"]
    lv = pd.DataFrame({"symbol": lots["symbol"], "buy_date": lots["buy_date"], "shares": lots["shares"],
                       "open_shares": lots["open_shares"], "price": lots["price_inr"] / div,
                       "buy_costs": lots["cost_inr"] / div, "fx": lots["fx"]})
    st.dataframe(lv, hide_index=True, width="stretch", column_config={
        "price": st.column_config.NumberColumn(f"Buy price ({C.code()})", format=C.col_fmt(2)),
        "buy_costs": st.column_config.NumberColumn(f"Buy costs ({C.code()})", format=C.col_fmt(2)),
        "fx": st.column_config.NumberColumn("Rate at buy (rupees per dirham)", format="%.4f")})
    st.caption("Every purchase is a separate lot with its date, price and exchange rate — needed for the 12-month "
               "long-term test and the price/currency split. Sales use long-term lots first.")
with t3:
    cl = st_.cash_ledger()
    if len(cl):
        cl["amount"] = cl["amount_inr"] / (1.0 if INRV else cl["fx"])
        st.dataframe(cl[["date", "kind", "amount", "note"]], hide_index=True, width="stretch", column_config={
            "amount": st.column_config.NumberColumn(f"Amount ({C.code()})", format=C.col_fmt(2))})
with t4:
    st.dataframe(st_.overrides(), hide_index=True, width="stretch")

with st.expander("Add money · reset"):
    c1, c2 = st.columns(2)
    with c1:
        fxn = live.fx_rate().inr_per_aed
        amt_v = st.number_input(f"Top-up ({C.code()})", 0.0, step=1000.0 * (fxn if INRV else 1.0))
        amt = amt_v / fxn if INRV else amt_v          # the paper portfolio records dirhams sent
        if st.button("Add top-up", disabled=amt <= 0):
            paper.deposit(st_, date.today(), amt, fxn)
            st.success(f"Added {aed(amt, 0)} as cash. The next check will invest it if that's worth the cost.")
    with c2:
        sure = st.checkbox("I understand this deletes the paper portfolio's lots, trades and checks")
        if st.button("Reset paper portfolio", disabled=not sure):
            st_.reset()
            st.rerun()
footer()
