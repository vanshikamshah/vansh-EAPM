"""Data & connections — broker status, keys checklist, refresh market data, snapshot info."""
import time

import streamlit as st

from core import data, state
from core.config import ANGEL_SECRET_NAMES, get_secret, mask
from core.instruments import load_instruments
from core.providers import angel
from core.providers.demo import meta, snapshot_exists
from core.universe import build_universe
from ui import live
from ui.components import footer, page_header

page_header("Data & connections", "Where prices come from, your broker link, and refreshing data.",
            eyebrow="Settings")

c1, c2 = st.columns(2, gap="large")
with c1:
    with st.container(border=True):
        st.markdown("#### Source priority")
        st.markdown(
            "1. **Angel One SmartAPI — Live.** Real-time quotes once you connect.\n"
            "2. **Yahoo Finance — Delayed.** Used automatically if the broker isn't connected or fails.\n"
            "3. **Demo snapshot — Offline.** Used if both are down, or when *Demo data* is on.\n\n"
            "Return and risk analytics always use dividend- and split-adjusted (total-return) prices "
            "from Yahoo, because broker candles aren't adjusted.\n\n"
            "**Company fundamentals:** Screener.in company pages (12 years of statements, quarterly results, "
            "shareholding), Yahoo Finance as backup, cached daily. **Macro:** RBI policy rates live from rbi.org.in, "
            "MoSPI/NSO CPI and GDP releases (config/macro.yaml), World Bank history, and Yahoo for USD/INR, Brent "
            "crude, the US 10-year yield and gold.")
        st.caption("Read-only: this app has no order functions. Trading is simulated (paper portfolio).")

with c2:
    with st.container(border=True):
        st.markdown("#### Angel One connection")
        st.write("Status:", angel.connection_text())
        rows = [(n, "✅ set" if get_secret(n) else "— missing") for n in ANGEL_SECRET_NAMES]
        st.table({"Key": [r[0] for r in rows], "In .env / secrets": [r[1] for r in rows]})
        with st.expander("How to add your keys"):
            st.markdown(
                "1. Open an Angel One account (NRI accounts supported) and log in at "
                "**smartapi.angelbroking.com** → *My Apps* → *Create an App* (type **Market Feeds**). "
                "Copy the **API Key**.\n"
                "2. Enable TOTP at **smartapi.angelbroking.com/enable-totp** and copy the **text code "
                "under the QR** (that's your TOTP secret).\n"
                "3. In the project folder, copy `.env.example` to `.env` and fill in the four lines.\n"
                "4. Restart the app and click **Connect to broker** in the sidebar. Repeat the click "
                "once a day — Angel One sessions expire daily.")
        if get_secret("ANGEL_API_KEY"):
            st.caption(f"API key on file: {mask(get_secret('ANGEL_API_KEY'))}")
    with st.container(border=True):
        st.markdown("#### News (optional key)")
        st.write("Google News, Yahoo Finance, Economic Times and Mint need no key and are always on.")
        st.write("Marketaux:", "✅ key set" if get_secret("MARKETAUX_API_TOKEN") else "— not set (optional)")
        with st.expander("How to add a free Marketaux key"):
            st.markdown(
                "1. Sign up free at **marketaux.com** (100 requests a day).\n"
                "2. Copy the **API token** from your dashboard.\n"
                "3. In `.env` fill in the line `MARKETAUX_API_TOKEN=` (on Streamlit Cloud: *Settings → Secrets*, "
                "`MARKETAUX_API_TOKEN = \"…\"`).\n"
                "4. Restart the app. Marketaux articles and their sentiment then appear when you open a stock.")

st.markdown("#### Market data cache")
if state.demo_mode():
    st.info("Demo data is on — the app is using the offline snapshot. Turn it off in the sidebar to refresh live data.")
else:
    info = data.cache_info()
    m1, m2, m3 = st.columns(3)
    m1.metric("Stocks cached", f"{info['symbols']:,}")
    m2.metric("History from", str(info["first"] or "—"))
    m3.metric("Last price date", str(info["last"] or "—"))

    scope = st.radio("Refresh scope", ["Nifty Total Market (~750 stocks, ~2 min)",
                                       "Entire NSE (~2,600 stocks, ~6 min)"], horizontal=True)
    if st.button("Refresh market data", type="primary"):
        uni = build_universe()
        syms = uni["symbol"].tolist() if scope.startswith("Entire") else \
            uni.loc[uni["in_total_market"], "symbol"].tolist()
        bar = st.progress(0.0, text="Starting…")
        t0 = time.time()

        def prog(f: float, msg: str) -> None:
            el = time.time() - t0
            eta = el / f * (1 - f) if f > 0 else 0
            bar.progress(min(f, 1.0), text=f"{msg} · about {eta / 60:.1f} min left")

        try:
            h = data.get_history(syms, progress=prog)
            bar.progress(1.0, text=f"Done in {time.time() - t0:.0f}s — {h.close.shape[1]:,} stocks up to "
                                   f"{h.close.index.max():%d %b %Y}")
            st.cache_data.clear()
        except Exception as e:
            st.error(f"Refresh failed: {e}. The app keeps using cached or demo data.")

st.markdown("#### Instrument master & demo snapshot")
c3, c4 = st.columns(2)
with c3:
    try:
        ins = load_instruments()
        st.write(f"Angel One instrument tokens cached today: **{len(ins):,}** NSE equities.")
    except Exception as e:
        st.write(f"Instrument master not available: {e}")
with c4:
    if snapshot_exists():
        m = meta()
        st.write(f"Demo snapshot: **{m.get('symbols', '?')}** instruments, {m.get('first')} → {m.get('last')}, "
                 f"built {m.get('built_at', '')[:16].replace('T', ' ')} IST.")
    else:
        st.write("No demo snapshot yet. Run `python scripts/build_demo_snapshot.py`.")

footer()
