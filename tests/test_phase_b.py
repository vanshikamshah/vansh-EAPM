"""Phase B: Screener parser, RBI parser, macro sensitivities, exposure map, currency conversion of statements."""
import numpy as np
import pandas as pd

from core import macro_data as MD
from core import macro_factors as MF
from core import screener as SC
from core import state

SCREENER_HTML = """
<h1>Demo Industries Ltd</h1>
<div class="company-profile"><div class="sub show-more-box about"><p>Makes widgets.<sup>[1]</sup></p></div></div>
<ul id="top-ratios">
 <li><span class="name">Market Cap</span><span class="value">₹ <span class="number">1,23,456</span> Cr.</span></li>
 <li><span class="name">Current Price</span><span class="value">₹ <span class="number">500</span></span></li>
 <li><span class="name">Book Value</span><span class="value">₹ <span class="number">100</span></span></li>
 <li><span class="name">Stock P/E</span><span class="value"><span class="number">25.5</span></span></li>
 <li><span class="name">ROE</span><span class="value"><span class="number">18.2</span> %</span></li>
</ul>
<div class="pros"><ul><li>Debt free</li></ul></div><div class="cons"><ul><li>Pricey</li></ul></div>
<table class="ranges-table"><tr><th colspan="2">Compounded Sales Growth</th></tr><tr><td>5 Years:</td><td>12%</td></tr></table>
<section id="profit-loss"><p class="sub">Consolidated Figures in Rs. Crores / View Standalone</p>
<table class="data-table"><thead><tr><th></th><th>Mar 2024</th><th>Mar 2025</th><th>TTM</th></tr></thead>
<tbody><tr><td>Sales +</td><td>1,000</td><td>1,200</td><td>1,300</td></tr>
<tr><td>OPM %</td><td>20%</td><td>22%</td><td>21%</td></tr>
<tr><td>Net Profit +</td><td>100</td><td>150</td><td>160</td></tr>
<tr><td>EPS in Rs</td><td>10</td><td>15</td><td>16</td></tr></tbody></table></section>
<section id="shareholding"><div id="quarterly-shp"><table class="data-table"><thead><tr><th></th><th>Jun 2026</th>
<th>Sep 2026</th></tr></thead><tbody><tr><td>Promoters +</td><td>50.1%</td><td>50.3%</td></tr></tbody></table></div></section>
"""


def test_screener_parse_and_checkpoint_fill():
    d = SC.parse(SCREENER_HTML)
    assert d["name"] == "Demo Industries Ltd" and d["about"] == "Makes widgets."
    assert SC.ratio(d, "Market Cap") == 123456 and SC.ratio(d, "ROE") == 18.2
    assert d["pros"] == ["Debt free"] and d["growth"]["Compounded Sales Growth"]["5 Years"] == 12
    pl = d["tables"]["profit-loss"]
    assert list(pl.index) == ["Sales", "OPM %", "Net Profit", "EPS in Rs"] and pl.loc["Sales", "TTM"] == 1300
    assert d["tables"]["shareholding"].loc["Promoters", "Sep 2026"] == 50.3
    d["tables"].update({k: pd.DataFrame() for k in SC.SECTIONS if k not in d["tables"]})
    f = SC.checkpoint_fill(d)
    assert abs(f["pb"] - 5.0) < 1e-9 and abs(f["roe"] - 0.182) < 1e-9 and f["market_cap"] == 123456 * 1e7
    assert abs(f["revenue_growth"] - 0.2) < 1e-9          # Mar 2025 vs Mar 2024, TTM ignored
    # JSON round trip used by the disk cache
    d2 = SC._from_json(SC._to_json(d))
    assert d2["tables"]["profit-loss"].loc["Net Profit", "Mar 2025"] == 150


def test_rbi_parser():
    html = ("<div>Policy Repo Rate : 6.00% Standing Deposit Facility Rate : 5.75% Marginal Standing Facility Rate : "
            "6.25% Bank Rate : 6.25% CRR : 3.00% SLR : 18.00% INR / 1 USD : 92.2130 INR / 1 AED : 25.1057 "
            "INR / 100 JPY : 56.9500 (As at 1.00pm of December 15, 2026)</div>")
    d = MD.parse_rbi(html)
    assert d["rates"]["repo"] == 0.06 and d["rates"]["crr"] == 0.03 and d["rates"]["slr"] == 0.18
    assert d["ref"]["AED"] == 25.1057 and abs(d["ref"]["JPY"] - 0.5695) < 1e-9
    assert d["ref_as_of"].startswith("1.00pm")


def test_commentary_flags_high_inflation_and_negative_real_rate():
    c = MD.commentary(0.06, 0.0617, 0.0609, 0.079, 0.0719)
    assert c[0][0] == "reduce" and "rising" in c[0][1]
    assert "-0.17%" in c[1][1]


def test_sensitivities_recover_known_betas():
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2019-01-01", periods=1500)
    # random-walk factor prices
    mkt = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, .01, len(idx)))), idx)
    fac = pd.DataFrame({t: 100 * np.exp(np.cumsum(rng.normal(0, .01, len(idx)))) for t in ["INR=X", "BZ=F", "GC=F"]}, idx)
    fac["^TNX"] = 3 + np.cumsum(rng.normal(0, .03, len(idx)))
    rm = mkt.resample("ME").last().pct_change()
    F = MF.factor_moves(fac)
    y = 1.1 * rm + 0.8 * F["BZ=F"] - 0.5 * F["INR=X"] + rng.normal(0, .002, len(rm))
    stock = (1 + y.fillna(0)).cumprod() * 100
    daily = stock.reindex(idx, method="bfill").ffill().to_frame("XYZ")
    b, t, r2 = MF.sensitivities(daily, mkt, fac)
    assert abs(b.loc["XYZ", "mkt"] - 1.1) < .05 and abs(b.loc["XYZ", "BZ=F"] - .8) < .05
    assert abs(b.loc["XYZ", "INR=X"] + .5) < .05 and abs(t.loc["XYZ", "BZ=F"]) > 5 and r2["XYZ"] > .9
    imp = MF.shock_impact(b, {"BZ=F": .2})
    assert abs(imp["XYZ"] - .16) < .02


def test_exposure_aliases():
    cfg = {"Information Technology": {"rupee": 2}, "Financial Services": {"rates": -1}, "Healthcare": {"rupee": 1}}
    assert MF.exposure_for("Information Technology", cfg)["rupee"] == 2
    assert MF.exposure_for("IT - Software", cfg)["rupee"] == 2          # Screener sector name
    assert MF.exposure_for("Banks", cfg)["rates"] == -1
    assert MF.exposure_for("Pharmaceuticals", cfg)["rupee"] == 1
    assert MF.exposure_for("", cfg) is None


def test_statement_conversion_uses_each_periods_rate(monkeypatch):
    from ui import fundamentals_ui as FU

    state.set("ccy_view", "AED")
    monkeypatch.setattr(FU, "_fx_for", lambda cols: {"Mar 2015": 17.5, "Mar 2025": 23.0})
    df = pd.DataFrame({"Mar 2015": [175.0, 20.0, 35.0], "Mar 2025": [230.0, 22.0, 46.0]},
                      index=["Sales", "OPM %", "EPS in Rs"])
    out, unit = FU.convert(df, "profit-loss")
    assert "AED million" in unit
    assert abs(out.loc["Sales", "Mar 2015"] - 100.0) < 1e-9          # ₹175 cr = ₹1,750m ÷ 17.5 = AED 100m
    assert abs(out.loc["Sales", "Mar 2025"] - 100.0) < 1e-9
    assert out.loc["OPM %", "Mar 2025"] == 22.0                       # percentages untouched
    assert abs(out.loc["EPS in Rs", "Mar 2025"] - 2.0) < 1e-9         # per-share: ₹46 ÷ 23
    state.set("ccy_view", "INR")
    same, unit = FU.convert(df, "profit-loss")
    assert same.equals(df) and "₹ crore" in unit
    state.set("ccy_view", "AED")


# ── Phase C ──────────────────────────────────────────────────────────────────

def test_indicators_match_definitions():
    import numpy as np
    import pandas as pd

    from core import technicals as T

    idx = pd.bdate_range("2024-01-01", periods=300)
    c = pd.Series(100 + np.cumsum(np.sin(np.arange(300) / 7)), index=idx)
    assert abs(T.sma(c, 20).iloc[-1] - c.iloc[-20:].mean()) < 1e-9
    up, mid, lo = T.bollinger(c)
    assert abs((up - mid).iloc[-1] - 2 * c.iloc[-20:].std(ddof=0)) < 1e-9
    r = T.rsi(c)
    assert r.dropna().between(0, 100).all()
    assert T.rsi(pd.Series(np.arange(1.0, 60.0), index=idx[:59])).iloc[-1] == 100   # only gains → 100
    m, s, h = T.macd(c)
    assert abs((m - s - h).abs().max()) < 1e-12
    df = T.from_close(c)
    assert (df["High"] >= df[["Open", "Close"]].max(axis=1)).all()
    ha = T.heikin_ashi(df)
    assert abs(ha["Close"].iloc[5] - df.iloc[5][["Open", "High", "Low", "Close"]].mean()) < 1e-9
    sg = T.signals(df)
    assert sg["all"]["label"] in ("Strong buy", "Buy", "Neutral", "Sell", "Strong sell")
    assert set(T.pivots(df)) == {"R2", "R1", "Pivot", "S1", "S2"}


def test_strategy_overrides_flow_into_optimiser():
    from core import optimise as O
    from core import state
    from core import strategy as STR

    STR.reset()
    assert O.recommended("Moderate") == STR.default_method("Moderate")
    STR.set_overrides({"method": "hrp", "vol_cap": 0.3, "max_weight": 0.07, "shrink_to_market": 0.5, "band_rel": 0.4})
    assert O.recommended("Conservative") == "hrp"
    assert O.cfg()["vol_cap"]["Moderate"] == 0.3
    assert O.cfg()["expected_returns"]["shrink_to_market"] == 0.5
    assert STR.constraints("Moderate")["max_weight"] == 0.07
    from core.rebalance import mcfg
    assert mcfg()["band_rel"] == 0.4
    rows = STR.summary("Moderate")
    assert any(r["Changed"] for r in rows)
    STR.reset()
    assert not state.get(STR.KEY)


# ── Phase D ──────────────────────────────────────────────────────────────────

def test_pdf_engine_builds_unicode_report():
    import numpy as np

    from core import report_pdf as R

    r = R.Report("Test report", "Portfolio report", "Amounts in Indian rupees (₹)")
    r.cover("Your plan", "Sub ≤ → ₹", "A. Investor", [("Value", "₹1,00,000"), ("Return", "12%")])
    r.new_page()
    r.section("Summary", "01", "Intro with **bold**.")
    r.kpis([("A", "₹1", "x"), ("B", "2%", "y")], cols=2)
    r.flags([("proceed", "ok"), ("reject", "no")])
    r.table(["Stock", "Weight"], [["X", "10%"]] * 60)
    f, ax = R.fig()
    ax.plot(np.arange(10))
    r.chart(f, caption="c")
    r.charts_row([R.donut(["a", "b"], [1, 2]), R.hbar(["x"], [0.1])])
    r.disclaimer()
    b = r.output_bytes()
    assert b[:5] == b"%PDF-" and len(b) > 20000
