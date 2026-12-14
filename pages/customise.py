"""Customise — swap, lock, exclude, re-weight or add stocks, with an instant before/after impact panel."""
import html
from datetime import datetime

import pandas as pd
import streamlit as st

from core import optimise as O
from core import plan_store, state
from core import risk as R
from core.themes import business_check
from ui import live
from ui import portfolio_ctx as pc
from core import currency as C
from ui.components import EMOJI, chip, footer, inr_view_note, kpi, page_header
from ui.theme import GREEN, INK_SOFT, RED

page_header("Customise your portfolio", "You're in control. Swap, lock, exclude or re-weight any holding — or add "
            "any NSE stock — and see the impact instantly.", eyebrow="Build · Section 9")

ctx0 = pc.load()
if ctx0 is None:
    pc.need_plan()
    footer()
    st.stop()

plan = ctx0["plan"]
if not state.get("custom"):
    state.set("custom", {"weights": dict(plan["weights"]), "locked": list(plan.get("locked", [])),
                         "excluded": list(plan.get("excluded", [])), "pinned": {}, "added": [],
                         "history": [dict(plan["weights"])], "last": None})
cu = state.get("custom")
ctx = pc.load(extra=cu["added"]) if cu["added"] else ctx0
inp, meta, cons, theme = ctx["inp"], ctx["meta"], ctx["cons"], ctx["theme"]
method = plan.get("method", O.recommended(ctx["risk"]))
uni = ctx["res"].universe.set_index("symbol")
res = ctx["res"]


# ── helpers ──────────────────────────────────────────────────────────────────

def summary(weights: dict) -> dict:
    w = pd.Series(weights, dtype=float)
    w = w[w.index.isin(inp.symbols)]
    # INR view: history measured in rupees (no currency effect); AED view: converted at each day's rate
    return R.summary(w, inp.mu, inp.cov, inp.returns, inp.beta, inp.bench_returns, ctx["rf"],
                     None if C.is_inr() else ctx["fx"])


def compliance(weights: dict) -> list[tuple[str, str]]:
    w = pd.Series(weights, dtype=float)
    out = []
    for s in w.index:
        dec, why = business_check(uni.at[s, "name"], uni.at[s, "industry"], uni.at[s, "cap_bucket"], theme) \
            if s in uni.index else ("investigate", "unknown stock")
        if dec == "reject":
            out.append(("reject", f"{s} breaks your theme: {why}."))
        if s in uni.index and bool(uni.at[s, "nri_restricted"]):
            out.append(("reject", f"{s} is on the RBI NRI/FPI caution-ban list."))
        if s not in set(res.shortlist["symbol"]):
            out.append(("investigate", f"{s} wasn't on the screened shortlist — check its scorecard."))
    over = w[w > cons.max_weight + 1e-3]
    for s, x in over.items():
        out.append(("investigate", f"{s} is {x:.1%}, above your {cons.max_weight:.0%} per-stock limit."))
    sec = w.groupby(meta["industry"].reindex(w.index)).sum()
    for s_, x in sec[sec > cons.max_sector_weight + 1e-3].items():
        out.append(("reduce", f"{s_} is {x:.0%} of the portfolio, above your {cons.max_sector_weight:.0%} sector limit."))
    small = w[meta["cap_bucket"].reindex(w.index) == "Small"].sum()
    if small > cons.max_smallcap + 1e-3:
        out.append(("reduce", f"Small-caps are {small:.0%}, above your {cons.max_smallcap:.0%} limit."))
    if not (cons.min_stocks <= len(w) <= cons.max_stocks):
        out.append(("investigate", f"{len(w)} holdings — your range is {cons.min_stocks}–{cons.max_stocks}."))
    return out


def commit(new_weights: dict, action: str, symbol: str, detail: str) -> None:
    reason = st.session_state.get("override_reason", "")
    theme_ok = not any(d == "reject" for d, _ in compliance(new_weights))
    cu["history"].append(dict(cu["weights"]))
    cu["weights"] = {k: float(v) for k, v in new_weights.items() if v > 1e-6}
    cu["last"] = {"action": action, "symbol": symbol}
    plan_store.log_override(action, symbol, detail, reason, theme_ok)
    state.set("custom", cu)
    st.session_state["_clear_reason"] = True       # cleared before the box is drawn on the next run
    st.rerun()


def fixed_weights(weights: dict) -> dict:
    f = dict(cu["pinned"])
    for s in cu["locked"]:
        if s in weights:
            f[s] = weights[s]
    return {k: v for k, v in f.items() if k in weights}


def reopt(weights: dict, fixed: dict) -> dict | None:
    try:
        w = O.reoptimise(method, inp, list(weights), cons, ctx["risk"], fixed)
        return w.to_dict()
    except Exception as e:
        st.error(f"Couldn't re-optimise around your choice: {e}")
        return None


# ── top summary ──────────────────────────────────────────────────────────────
W = cu["weights"]
k = st.columns(4)
with k[0]:
    kpi("Method", O.METHODS.get(method, method), "re-optimises around your choices")
with k[1]:
    kpi("Holdings", f"{len(W)}", f"your range {cons.min_stocks}–{cons.max_stocks}")
with k[2]:
    kpi("Locked", f"{len([s for s in cu['locked'] if s in W])}", "never sold by the rebalancer")
with k[3]:
    kpi("Changes made", f"{len(cu['history']) - 1}", "since the plan was built")

# ── holdings table ───────────────────────────────────────────────────────────
st.markdown("### Your holdings")
now = summary(W)
rc = now["risk_contrib"]
short = set(res.shortlist["symbol"])
decision = res.shortlist.set_index("symbol")["decision"]
tbl = pd.DataFrame({
    "🔒": ["🔒" if s in cu["locked"] else ("📌" if s in cu["pinned"] else "") for s in W],
    "Stock": list(W), "Company": [uni.at[s, "name"] if s in uni.index else s for s in W],
    "Sector": [meta.at[s, "industry"] for s in W], "Cap": [meta.at[s, "cap_bucket"] for s in W],
    "Weight": [W[s] for s in W], "Risk share": [rc["pct_risk"].get(s, float("nan")) for s in W],
    "Screen": [EMOJI.get(decision.get(s, ""), "✋ Added by you") if s in short else "✋ Added by you" for s in W],
}).sort_values("Weight", ascending=False)
ev = st.dataframe(tbl, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                  key=f"hold_tbl_{len(cu['history'])}_{len(cu['locked'])}", column_config={
                      "Weight": st.column_config.ProgressColumn("Weight", format="percent", min_value=0,
                                                                max_value=max(0.15, tbl["Weight"].max())),
                      "Risk share": st.column_config.NumberColumn("Risk share", format="percent",
                                                                  help="Share of total portfolio volatility from this stock"),
                      "🔒": st.column_config.TextColumn("", width="small")})
st.caption("🔒 locked (never sold)  ·  📌 weight set by you  ·  Click a row to act on it.")
sel = ev.selection.rows if ev and ev.selection else []
sym = tbl.iloc[sel[0]]["Stock"] if sel else None

if st.session_state.pop("_clear_reason", False):
    st.session_state["override_reason"] = ""
st.text_input("Reason for your next change (optional — saved in the override log)", key="override_reason")

# ── action panel ─────────────────────────────────────────────────────────────
if sym:
    st.markdown(f"#### Act on **{sym}** · {uni.at[sym, 'name'] if sym in uni.index else ''} · now {W[sym]:.1%}")
    t_swap, t_lock, t_excl, t_wt = st.tabs(["🔁 Swap", "🔒 Lock", "🚫 Exclude", "⚖️ Re-weight"])
    with t_swap:
        pool = [s for s in res.shortlist["symbol"] if s not in W and s not in cu["excluded"] and s in inp.symbols]
        if not pool:
            st.info("No other theme-eligible stocks left on the shortlist.")
        else:
            sl = res.shortlist.set_index("symbol").loc[pool]
            sl["same_sector"] = sl["industry"] == meta.at[sym, "industry"]
            sl = sl.sort_values(["same_sector", "composite"], ascending=[False, False]).head(8)
            alt = pd.DataFrame({"Stock": sl.index, "Company": sl["name"], "Sector": sl["industry"],
                                "Score": sl["composite"], "Screen": sl["decision"].map(EMOJI),
                                "Sharpe": sl["sharpe"], "Volatility": sl["volatility"], "Max DD": sl["max_drawdown"]})
            st.caption("Ranked theme-eligible alternatives — same sector first. Open any on the Scorecards page.")
            st.dataframe(alt, hide_index=True, width="stretch", column_config={
                "Score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                "Sharpe": st.column_config.NumberColumn(format="%.2f"),
                "Volatility": st.column_config.NumberColumn(format="percent"),
                "Max DD": st.column_config.NumberColumn(format="percent")})
            new = st.selectbox("Swap for", alt["Stock"].tolist(),
                               format_func=lambda s: f"{s} — {sl.at[s, 'name']} (score {sl.at[s, 'composite']:.0f})")
            if st.button(f"Swap {sym} → {new}", type="primary"):
                w2 = dict(W)
                w2[new] = w2.pop(sym)
                if sym in cu["locked"]:
                    cu["locked"].remove(sym)
                cu["pinned"].pop(sym, None)
                commit(w2, "Swap", sym, f"Replaced by {new} at {W[sym]:.1%}")
    with t_lock:
        is_locked = sym in cu["locked"]
        st.write("Locked stocks are never sold by the automatic rebalancer and keep their weight when you "
                 "re-optimise.")
        if st.button("Unlock" if is_locked else f"Lock {sym}", type="primary"):
            if is_locked:
                cu["locked"].remove(sym)
            else:
                cu["locked"].append(sym)
            commit(dict(W), "Unlock" if is_locked else "Lock", sym, f"at {W[sym]:.1%}")
    with t_excl:
        st.write(f"Removes {sym} and never re-adds it. Its {W[sym]:.1%} is shared among the rest by re-optimising.")
        if st.button(f"Exclude {sym}", type="primary"):
            w2 = {s: v for s, v in W.items() if s != sym}
            if sym in cu["locked"]:
                cu["locked"].remove(sym)
            cu["pinned"].pop(sym, None)
            cu["excluded"].append(sym)
            w3 = reopt(w2, fixed_weights(w2))
            if w3 is None:
                tot = sum(w2.values())
                w3 = {s: v / tot for s, v in w2.items()}
            commit(w3, "Exclude", sym, f"Removed ({W[sym]:.1%}); others re-optimised")
    with t_wt:
        nw = st.slider(f"New weight for {sym} (%)", 0.5, 40.0, round(W[sym] * 100, 1), 0.5) / 100
        st.caption(f"{sym} is pinned at this weight; the other {len(W) - 1} holdings are re-optimised around it "
                   f"({O.METHODS.get(method, method)}).")
        if st.button(f"Set {sym} to {nw:.1%}", type="primary"):
            cu["pinned"][sym] = nw
            w2 = dict(W)
            w2[sym] = nw
            w3 = reopt(w2, fixed_weights(w2))
            if w3 is not None:
                commit(w3, "Re-weight", sym, f"{W[sym]:.1%} → {nw:.1%}; others re-optimised")

with st.expander("➕ Add any NSE stock"):
    choices = sorted(s for s in uni.index if s not in W and s not in cu["excluded"])
    add = st.selectbox("Stock", choices, index=None, placeholder="Search by symbol…",
                       format_func=lambda s: f"{s} — {uni.at[s, 'name']}")
    aw = st.slider("Weight (%)", 1.0, 20.0, max(2.0, cons.min_weight * 100), 0.5) / 100
    if add:
        dec, why = business_check(uni.at[add, "name"], uni.at[add, "industry"], uni.at[add, "cap_bucket"], theme)
        if dec == "reject":
            st.warning(f"{add} is outside your **{theme['label']}** theme ({why}). You can still add it — it will be "
                       "recorded as an override that breaks the theme.", icon="⚠️")
        if add not in short:
            st.info(f"{add} didn't make the screened shortlist. Check its scorecard first.", icon="🔎")
    if st.button("Add to portfolio", type="primary", disabled=not add):
        cu["added"].append(add)
        cu["pinned"][add] = aw
        state.set("custom", cu)
        ctx2 = pc.load(extra=cu["added"])
        if add not in ctx2["inp"].symbols:
            cu["added"].remove(add)
            cu["pinned"].pop(add)
            st.error(f"Not enough price history for {add} to add it.")
        else:
            inp, meta = ctx2["inp"], ctx2["meta"]
            w2 = dict(W)
            w2[add] = aw
            w3 = reopt(w2, fixed_weights(w2))
            if w3 is not None:
                commit(w3, "Add", add, f"Added at {aw:.1%}; others re-optimised")

c1, c2, c3, c4 = st.columns(4)
if c1.button("↻ Re-optimise", width="stretch", help="Re-optimise all unpinned weights around your locked and "
                                                      "re-weighted stocks"):
    w3 = reopt(dict(W), fixed_weights(W))
    if w3 is not None:
        commit(w3, "Re-optimise", "—", f"{O.METHODS.get(method)} around {len(fixed_weights(W))} pinned/locked")
if c2.button("↶ Undo last change", width="stretch", disabled=len(cu["history"]) < 2):
    cu["weights"] = cu["history"].pop()
    cu["last"] = None
    plan_store.log_override("Undo", "—", "Reverted the last change")
    st.rerun()
if c3.button("⟲ Reset to plan", width="stretch"):
    state.set("custom", None)
    plan_store.log_override("Reset", "—", "Back to the built plan")
    st.rerun()
save = c4.button("💾 Save as my plan", type="primary", width="stretch")

# ── impact panel ─────────────────────────────────────────────────────────────
st.markdown("### Impact of your changes")
base_choice = st.radio("Compare with", ["Before my last change", "The original plan"], horizontal=True)
before_w = cu["history"][-1] if base_choice.startswith("Before") else plan["weights"]
before = summary(before_w)
rows = [("Expected return", "exp_return", "pct", 1), ("Volatility", "volatility", "pct", -1),
        ("Sharpe ratio", "sharpe", "dec", 1), ("Sortino ratio", "sortino", "dec", 1),
        ("Beta (Σ wβ)", "beta_weighted", "dec", 0), (f"Max drawdown (hist., {C.code()})", "max_drawdown", "pct", 1),
        (f"VaR 95% 1-day ({C.code()})", "var95", "aed", 1), (f"Expected shortfall 95% ({C.code()})", "es95", "aed", 1),
        ("Diversification ratio", "diversification_ratio", "dec", 1), ("Effective number of bets", "enb", "dec", 1)]
amt = ctx["amount"]


def fmt(v, kind):
    if kind == "pct":
        return f"{v:.2%}"
    if kind == "aed":
        return C.money(v * amt, 0)
    return f"{v:.2f}"


body = ""
for label, key, kind, good in rows:
    b, a = before[key], now[key]
    d = a - b
    tiny = abs(d) < {"pct": 5e-5, "aed": 0.5 / amt, "dec": 5e-3}[kind]      # below display precision
    col = INK_SOFT if tiny or good == 0 else (GREEN if d * good > 0 else RED)
    arrow = "—" if tiny else ("▲" if d > 0 else "▼")
    dtxt = "" if tiny else (f"{d:+.2%}" if kind == "pct" else ("+" if d > 0 else "") + C.money(d * amt, 0)
                            if kind == "aed" else f"{d:+.2f}")
    body += (f'<tr style="border-bottom:1px solid #EEF0FA"><td style="padding:.5rem .6rem;font-weight:600">{label}</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;color:{INK_SOFT}">{fmt(b, kind)}</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;font-weight:800">{fmt(a, kind)}</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;color:{col};font-weight:700">{arrow} {dtxt}</td></tr>')
last = cu.get("last")
if last and last["symbol"] in rc.index:
    s_ = last["symbol"]
    body += (f'<tr><td style="padding:.5rem .6rem;font-weight:600">{html.escape(s_)}\'s share of portfolio risk</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;color:{INK_SOFT}">'
             f'{before["risk_contrib"]["pct_risk"].get(s_, 0):.1%}</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;font-weight:800">{rc.at[s_, "pct_risk"]:.1%}</td>'
             f'<td style="padding:.5rem .6rem;text-align:right;color:{INK_SOFT}">weight {W[s_]:.1%}</td></tr>')
comp_now = compliance(W)
theme_ok = not any(d == "reject" for d, _ in comp_now)
st.markdown('<div class="card" style="padding:.4rem .6rem"><table style="width:100%;border-collapse:collapse">'
            '<tr style="color:#5A6080;font-size:.8rem;text-align:right"><th style="text-align:left;padding:.4rem .6rem">'
            'Metric</th><th>Before</th><th>Now</th><th>Change</th></tr>' + body +
            f'<tr><td style="padding:.5rem .6rem;font-weight:600">Theme compliance</td><td></td>'
            f'<td style="padding:.5rem .6rem;text-align:right;font-weight:800">'
            f'{"✅ " + html.escape(theme["label"]) if theme_ok else "⚠️ breaks your theme"}</td><td></td></tr>'
            '</table></div>', unsafe_allow_html=True)
st.caption("Expected return, volatility, Sharpe and beta use the optimiser's model; drawdown, VaR, expected shortfall and "
           f"Sortino use these weights' actual history in {C.code()} (in-sample).")
inr_view_note()
if comp_now:
    st.markdown("**Checks on the customised portfolio**")
    for d, msg in comp_now:
        st.markdown(f"{chip(d)} {html.escape(msg)}", unsafe_allow_html=True)

# ── save ─────────────────────────────────────────────────────────────────────
if save:
    from core.allocation import allocate

    try:
        q = live.quotes(list(W))
        fxr = live.fx_rate()
        px = pd.Series({s: q[s].ltp for s in W if s in q})
        smalls = {s for s in W if meta.at[s, "cap_bucket"] == "Small"}
        al = allocate(pd.Series(W), px, amt, fxr.inr_per_aed, smalls)
        t = al.table.set_index("symbol")
        new_plan = dict(plan)
        new_plan.update({
            "weights": dict(W), "locked": [s for s in cu["locked"] if s in W], "excluded": cu["excluded"],
            "exp_return": now["exp_return"], "volatility": now["volatility"], "sharpe": now["sharpe"],
            "beta": now["beta_weighted"], "n": len(W), "invested_aed": al.invested_aed, "cash_aed": al.cash_aed,
            "inr_per_aed": fxr.inr_per_aed, "customised": datetime.now().isoformat(timespec="minutes"),
            "method_label": O.METHODS.get(method, method) + " (customised)",
            "holdings": [{"symbol": s, "sector": meta.at[s, "industry"], "weight": float(t.at[s, "weight"]),
                          "shares": int(t.at[s, "shares"]), "price_inr": float(t.at[s, "price_inr"]),
                          "value_aed": float(t.at[s, "value_aed"]), "cost_aed": float(t.at[s, "cost_aed"])}
                         for s in t.index if t.at[s, "shares"] > 0]})
        state.set("portfolio_plan", new_plan)
        plan_store.save_plan(new_plan)
        plan_store.log_override("Save", "—", f"Saved customised plan ({len(W)} holdings)",
                                theme_ok=theme_ok)
        cu["history"] = [dict(W)]
        state.set("custom", cu)
        st.success("Saved. Your plan, IPS and the paper portfolio (Phase 6) now use these weights.")
    except Exception as e:
        st.error(f"Couldn't save: {e}")

# ── override log ─────────────────────────────────────────────────────────────
st.markdown("### Override history")
log = plan_store.load_log()
if log:
    lg = pd.DataFrame(log[::-1])
    lg["theme_ok"] = lg["theme_ok"].map({True: "✅", False: "⚠️"})
    st.dataframe(lg.rename(columns={"time": "When", "action": "Action", "symbol": "Stock", "detail": "Detail",
                                    "reason": "Your reason", "theme_ok": "Theme"}),
                 hide_index=True, width="stretch", height=min(300, 40 + 35 * len(lg)))
else:
    st.caption("No overrides yet. Every change you make is recorded here with a timestamp.")
footer()
