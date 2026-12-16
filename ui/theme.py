"""Visual identity — "Private Banking": a warm white canvas, deep sapphire-navy ink, champagne-gold
accents and an emerald highlight. Serif display headings for a premium feel; Inter for everything you
read and every number. Traffic-light colours are reserved for decisions.

Legacy colour names (INDIGO, VIOLET, PINK, CYAN, AMBER …) are kept as aliases so every page picks up
the new palette without code changes.
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ── palette ──────────────────────────────────────────────────────────────────
INK = "#0B1630"          # headings & numbers (deep navy-black)
INK_SOFT = "#5B6478"     # secondary text
CANVAS = "#FBFAF7"       # page background (warm white)
CARD = "#FFFFFF"
LINE = "#ECE6DA"         # warm hairlines & borders
NAVY = "#14306B"         # primary
SAPPHIRE = "#2F5DB8"
BURGUNDY = "#B0365E"
EMERALD = "#0E9384"
CHAMPAGNE = "#C2913E"    # gold accent
GOLD_LIGHT = "#E9D3A3"
SKY = "#4A86C5"
OLIVE = "#6E8B3D"
COPPER = "#D9703A"
MUTED = "#A8AFC0"        # neutral series (e.g. "in ₹" comparison lines)

# legacy aliases used across the pages
INDIGO, VIOLET, PINK, CYAN, AMBER, LIME, ORANGE = NAVY, SAPPHIRE, BURGUNDY, EMERALD, CHAMPAGNE, OLIVE, COPPER
ACCENT = NAVY
ACCENT_SOFT = "#EEF2FA"
GOLD = CHAMPAGNE
GREEN, RED = "#12855B", "#C2364A"
GRADIENT = f"linear-gradient(120deg, #0B1C44 0%, {NAVY} 55%, {SAPPHIRE} 100%)"
GOLD_GRADIENT = f"linear-gradient(100deg, #A8782C 0%, {CHAMPAGNE} 35%, #E8C989 60%, {CHAMPAGNE} 100%)"
SERIES = [NAVY, CHAMPAGNE, EMERALD, BURGUNDY, SKY, OLIVE, COPPER, "#7A6FB0"]

# correlation scale for zmin=-0.5 … zmax=1 (Indian stocks mostly sit between 0.1 and 0.6, so most of the
# colour range is spent there): navy (opposite) → cream (0, unrelated) → gold → orange → crimson → wine
CORR_RANGE = (-0.5, 1.0)


def _cpos(v: float) -> float:
    return (v - CORR_RANGE[0]) / (CORR_RANGE[1] - CORR_RANGE[0])


CORR_SCALE = [[_cpos(v), c] for v, c in [(-0.5, "#14306B"), (-0.2, "#8DB2E3"), (0.0, "#FAF7EF"), (0.08, "#F6E7B8"),
                                         (0.16, "#EFC86E"), (0.24, "#E9A24A"), (0.32, "#DD7A3A"),
                                         (0.42, "#C94A3A"), (0.55, "#A61E3F"), (1.0, "#4A0620")]]
HEAT_SCALE = [[0.0, "#FAF7EF"], [0.2, "#F3DE9E"], [0.4, "#EBB45A"], [0.6, "#D9703A"], [0.8, "#B8283F"],
              [1.0, "#5C0A26"]]


def ramp(n: int) -> list[str]:
    """n colours blending emerald → navy → sapphire → gold (for funnels, sequences)."""
    stops = [(14, 147, 132), (20, 48, 107), (47, 93, 184), (194, 145, 62)]
    out = []
    for i in range(n):
        t = i / max(n - 1, 1) * (len(stops) - 1)
        k = min(int(t), len(stops) - 2)
        f = t - k
        a, b = stops[k], stops[k + 1]
        out.append("#%02X%02X%02X" % tuple(round(a[j] + (b[j] - a[j]) * f) for j in range(3)))
    return out


_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,600;0,700;0,800;1,600;1,700&family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-feature-settings: "tnum" 1;
}}
h1, h2, h3, .display {{ font-family: 'Playfair Display', Georgia, serif !important; color: {INK};
  letter-spacing: -0.01em; }}
h3 {{ font-weight: 700 !important; position:relative; padding-bottom:.35rem; }}
h3::after {{ content:""; position:absolute; left:0; bottom:0; width:42px; height:2px; background:{GOLD_GRADIENT};
  border-radius:2px; }}

/* canvas */
[data-testid="stAppViewContainer"] {{
  background:
    radial-gradient(1000px 420px at 100% -12%, rgba(194,145,62,.08), transparent 60%),
    radial-gradient(800px 380px at -10% 0%, rgba(20,48,107,.05), transparent 60%),
    {CANVAS};
}}
[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1260px; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #FFFFFF 0%, #FBF8F1 100%);
  border-right: 1px solid {LINE}; }}
[data-testid="stSidebarNav"] a {{ border-radius: 10px; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {ACCENT_SOFT};
  box-shadow: inset 3px 0 0 {CHAMPAGNE}; }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: {NAVY}; font-weight: 700; }}
[data-testid="stNavSectionHeader"] {{ color:{CHAMPAGNE} !important; letter-spacing:.12em; }}

/* buttons */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, .stLinkButton > a {{
  border-radius: 999px; padding: .5rem 1.2rem; font-weight: 600; border: 1px solid {LINE};
  background: {CARD}; color: {INK}; transition: all .15s ease; }}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {{ border-color: {CHAMPAGNE};
  color: {NAVY}; transform: translateY(-1px); box-shadow: 0 6px 16px rgba(194,145,62,.18); }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"],
.stDownloadButton > button[kind="primary"] {{
  background: {GRADIENT}; border: 1px solid #0B1C44; color: #FFFFFF;
  box-shadow: 0 8px 20px rgba(20,48,107,.25), inset 0 -2px 0 rgba(194,145,62,.85); }}
.stButton > button[kind="primary"]:hover, .stDownloadButton > button[kind="primary"]:hover {{ color: #FFFFFF;
  filter: brightness(1.08); box-shadow: 0 10px 26px rgba(20,48,107,.32), inset 0 -2px 0 {CHAMPAGNE}; }}

/* page header */
.page-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:1rem;
  flex-wrap:wrap; margin-bottom: 1.1rem; }}
.eyebrow {{ font-size:.72rem; font-weight:700; letter-spacing:.16em; text-transform:uppercase;
  color:{CHAMPAGNE}; margin-bottom:.3rem; }}
.page-title {{ font-family:'Playfair Display',Georgia,serif; font-size:2.35rem; font-weight:700;
  line-height:1.12; margin:0; letter-spacing:-0.01em; color:{INK} !important; display:inline-block;
  padding-bottom:.08em; }}
[data-testid="stHeaderActionElements"], .page-title a {{ display:none !important; }}
.page-sub {{ color:{INK_SOFT}; font-size:1rem; margin-top:.4rem; max-width: 760px; }}

/* status badge */
.badge {{ display:inline-flex; align-items:center; gap:.45rem; padding:.34rem .8rem;
  border-radius:999px; font-size:.78rem; font-weight:700; border:1px solid {LINE};
  background:{CARD}; color:{INK}; white-space:nowrap; box-shadow:0 4px 12px rgba(11,22,48,.06); }}
.badge .dot {{ width:8px; height:8px; border-radius:50%; }}
.badge.live .dot {{ background:{GREEN}; animation: pulse 1.6s infinite; }}
.badge.delayed .dot {{ background:{CHAMPAGNE}; }}
.badge.demo .dot {{ background:{SAPPHIRE}; }}
.badge .when {{ color:{INK_SOFT}; font-weight:500; }}
@keyframes pulse {{ 0% {{ box-shadow:0 0 0 0 rgba(18,133,91,.55); }}
  70% {{ box-shadow:0 0 0 7px rgba(18,133,91,0); }} 100% {{ box-shadow:0 0 0 0 rgba(18,133,91,0); }} }}

/* cards & KPIs */
.card {{ background:{CARD}; border:1px solid {LINE}; border-radius:16px; padding:1.1rem 1.2rem;
  box-shadow: 0 1px 2px rgba(11,22,48,.04), 0 10px 28px rgba(11,22,48,.05); height:100%;
  transition: transform .15s ease, box-shadow .15s ease; }}
.card:hover {{ transform: translateY(-2px); box-shadow: 0 14px 34px rgba(11,22,48,.09); }}
.kpi {{ position:relative; box-shadow: inset 0 3px 0 {CHAMPAGNE}, 0 1px 2px rgba(11,22,48,.04),
  0 10px 28px rgba(11,22,48,.05); }}
.kpi:hover {{ box-shadow: inset 0 3px 0 {CHAMPAGNE}, 0 14px 34px rgba(11,22,48,.09); }}
.kpi-label {{ font-size:.78rem; color:{INK_SOFT}; font-weight:600; display:flex; gap:.35rem;
  align-items:center; letter-spacing:.02em; text-transform:uppercase; }}
.kpi-value {{ font-family:'Inter',sans-serif; font-size:clamp(1rem, 1.45vw, 1.5rem);
  font-weight:800; color:{INK}; margin-top:.25rem; letter-spacing:-0.02em; white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis; }}
.kpi-sub {{ font-size:.8rem; color:{INK_SOFT}; margin-top:.15rem; overflow-wrap:break-word; }}
.up {{ color:{GREEN}; font-weight:700; }} .down {{ color:{RED}; font-weight:700; }}

/* ⓘ tooltips: pure CSS, appear instantly on hover / tap */
.tip {{ position:relative; display:inline-flex; flex:0 0 auto; width:16px; height:16px; border-radius:50%;
  background:{ACCENT_SOFT}; color:{NAVY}; border:1px solid #D6DEEE; font-size:.64rem; font-weight:800;
  font-family:Georgia,serif; font-style:italic; align-items:center; justify-content:center; cursor:help;
  text-transform:none; letter-spacing:0; vertical-align:middle; outline:none; }}
.tip:hover, .tip:focus {{ background:{NAVY}; color:#FFFFFF; border-color:{NAVY}; }}
.tip .tip-box {{ visibility:hidden; opacity:0; position:absolute; z-index:10000; left:50%; top:calc(100% + 8px);
  transform:translateX(-50%) translateY(-4px); width:max-content; max-width:300px; padding:.6rem .75rem;
  background:#0B1630; color:#F4F1E8; border-radius:10px; font-family:'Inter',sans-serif; font-style:normal;
  font-size:.8rem; font-weight:500; line-height:1.45; text-align:left; white-space:normal;
  box-shadow:0 12px 30px rgba(11,22,48,.28); border-top:2px solid {CHAMPAGNE};
  transition:opacity .12s ease, transform .12s ease; pointer-events:none; }}
.tip .tip-box::before {{ content:""; position:absolute; top:-7px; left:50%; transform:translateX(-50%);
  border:6px solid transparent; border-bottom-color:{CHAMPAGNE}; border-top:0; }}
.tip:hover .tip-box, .tip:focus .tip-box {{ visibility:visible; opacity:1; transform:translateX(-50%) translateY(0); }}
.tip.left .tip-box {{ left:auto; right:-10px; transform:none; }}
.tip.left .tip-box::before {{ left:auto; right:12px; transform:none; }}

/* chips */
.chip {{ display:inline-flex; align-items:center; gap:.3rem; padding:.18rem .65rem;
  border-radius:999px; font-size:.76rem; font-weight:700; }}
.chip.proceed {{ background:#DDF3EA; color:#0E6B49; }}
.chip.investigate {{ background:#FBF0D6; color:#8A5A0B; }}
.chip.reduce {{ background:#FCE6D8; color:#A84A16; }}
.chip.reject {{ background:#F9DFE3; color:#9C1F33; }}
.chip.neutral {{ background:{ACCENT_SOFT}; color:{NAVY}; }}

/* journey steps */
.step {{ display:flex; gap:.8rem; align-items:flex-start; }}
.step-n {{ flex:0 0 32px; height:32px; border-radius:50%; background:{GRADIENT}; color:#FFFFFF;
  font-weight:800; display:flex; align-items:center; justify-content:center; font-size:.88rem;
  box-shadow:0 0 0 2px #FFFFFF, 0 0 0 3px {CHAMPAGNE}; }}
.step-t {{ font-weight:700; color:{INK}; }}
.step-d {{ font-size:.86rem; color:{INK_SOFT}; margin-top:.15rem; }}

/* hero */
.hero {{ position:relative; overflow:hidden; background:{GRADIENT}; border-radius: 24px;
  padding: 2.6rem 2.6rem 2.3rem; color: #FFFFFF; margin-bottom: 1.4rem;
  box-shadow: 0 24px 60px rgba(11,28,68,.28); border:1px solid rgba(194,145,62,.55); }}
.hero::before {{ content:""; position:absolute; width:520px; height:520px; right:-160px; top:-220px;
  border-radius:50%; background: radial-gradient(circle, rgba(233,201,137,.38), transparent 62%); }}
.hero::after {{ content:""; position:absolute; inset:0;
  background-image: radial-gradient(rgba(233,211,163,.16) 1px, transparent 1.2px); background-size: 18px 18px;
  -webkit-mask-image: linear-gradient(100deg, transparent 35%, #000 100%); mask-image: linear-gradient(100deg, transparent 35%, #000 100%); }}
.hero > * {{ position:relative; z-index:1; }}
.hero h1 {{ color:#FFFFFF !important; font-size:3rem; font-weight:700 !important; margin:0 0 .7rem;
  line-height:1.08; letter-spacing:-0.01em; }}
.hero h1 i {{ font-style:italic; background:{GOLD_GRADIENT}; -webkit-background-clip:text; background-clip:text;
  color:transparent; -webkit-text-fill-color:transparent; padding-right:.08em; }}
.hero p {{ color:rgba(255,255,255,.88); font-size:1.06rem; max-width:680px; margin:0; }}
.hero .eyebrow {{ color:{GOLD_LIGHT}; }}
.hero em {{ font-style:normal; color:{GOLD_LIGHT}; font-weight:600; }}
.hero-stats {{ display:flex; gap:2.2rem; flex-wrap:wrap; margin-top:1.5rem; padding-top:1.1rem;
  border-top:1px solid rgba(233,211,163,.28); }}
.hero-stats b {{ display:block; font-family:'Playfair Display',serif; font-size:1.6rem; color:#FFFFFF; }}
.hero-stats span {{ font-size:.78rem; color:rgba(255,255,255,.7); letter-spacing:.04em; }}

/* process flow chart (How it works) */
.flow {{ display:grid; grid-template-columns: repeat(6, minmax(0,1fr)); gap:1.1rem; margin:.6rem 0 1rem; }}
.flow-step {{ position:relative; background:{CARD}; border:1px solid {LINE}; border-radius:16px;
  padding:1rem .95rem 1rem; box-shadow:0 10px 28px rgba(11,22,48,.05); display:flex; flex-direction:column; }}
.flow-step:not(:last-child)::after {{ content:"➜"; position:absolute; right:-1.05rem; top:2.1rem; width:1rem;
  text-align:center; color:{CHAMPAGNE}; font-size:1rem; font-weight:700; }}
.flow-num {{ display:flex; align-items:center; gap:.55rem; }}
.flow-num .n {{ width:30px; height:30px; border-radius:50%; background:{GRADIENT}; color:#fff; font-weight:800;
  display:flex; align-items:center; justify-content:center; font-size:.85rem;
  box-shadow:0 0 0 2px #fff, 0 0 0 3px {CHAMPAGNE}; }}
.flow-num .ph {{ font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; color:{CHAMPAGNE}; font-weight:800; }}
.flow-t {{ font-family:'Playfair Display',serif; font-weight:700; font-size:1.08rem; color:{INK}; margin:.6rem 0 .35rem;
  line-height:1.2; }}
.flow-row {{ font-size:.8rem; color:{INK_SOFT}; margin:.22rem 0; line-height:1.4; }}
.flow-row b {{ color:{NAVY}; font-weight:700; }}
.flow-out {{ margin-top:auto; padding-top:.6rem; }}
.flow-out span {{ display:inline-block; font-size:.72rem; font-weight:700; color:#0E6B49; background:#DDF3EA;
  border-radius:999px; padding:.15rem .55rem; }}
.flow-link {{ display:inline-block; margin-top:.5rem; font-size:.78rem; font-weight:700; color:{NAVY} !important;
  text-decoration:none !important; border-bottom:1px solid {CHAMPAGNE}; }}
.funnel-strip {{ display:flex; align-items:stretch; gap:0; margin:.4rem 0 1rem; border-radius:14px; overflow:hidden;
  border:1px solid {LINE}; }}
.funnel-strip div {{ flex:1; padding:.7rem .6rem; text-align:center; font-size:.74rem; color:{INK_SOFT};
  border-right:1px solid rgba(255,255,255,.4); }}
.funnel-strip div b {{ display:block; font-size:1.05rem; font-family:'Playfair Display',serif; }}
@media (max-width: 1100px) {{ .flow {{ grid-template-columns: repeat(3, minmax(0,1fr)); }}
  .flow-step:nth-child(3)::after {{ display:none; }} }}
@media (max-width: 640px) {{ .flow {{ grid-template-columns: 1fr; }} .flow-step::after {{ display:none; }}
  .funnel-strip {{ flex-direction:column; }} }}

/* process flow — plain rectangular boxes joined by arrows (Home › How it works) */
.pf-lanes {{ display:grid; grid-template-columns: 3fr 1fr 1fr 1fr; gap:0; margin:.5rem 0 .35rem; }}
.pf-lanes div {{ font-size:.66rem; font-weight:800; letter-spacing:.16em; text-transform:uppercase; text-align:center;
  padding:.28rem 0; border-bottom:2px solid; margin:0 .9rem; }}
.pf {{ display:flex; align-items:stretch; gap:0; margin:.2rem 0 .6rem; }}
.pf-box {{ flex:1 1 0; min-width:0; background:#FFFFFF; border:1.5px solid {NAVY}; border-radius:6px;
  padding:.75rem .75rem .7rem; text-decoration:none !important; color:{INK} !important; display:flex;
  flex-direction:column; gap:.3rem; transition:box-shadow .15s, transform .15s; }}
.pf-box:hover {{ box-shadow:0 8px 22px rgba(11,22,48,.12); transform:translateY(-2px); }}
.pf-box .pf-n {{ font-size:.66rem; font-weight:800; letter-spacing:.12em; color:{CHAMPAGNE}; }}
.pf-box .pf-t {{ font-weight:700; font-size:.95rem; line-height:1.25; color:{INK}; }}
.pf-box .pf-o {{ margin-top:auto; font-size:.74rem; line-height:1.35; color:{INK_SOFT}; border-top:1px solid {LINE};
  padding-top:.4rem; }}
.pf-arrow {{ flex:0 0 1.8rem; display:flex; align-items:center; justify-content:center; color:{CHAMPAGNE};
  font-size:1.15rem; font-weight:700; }}
.pf-end {{ display:flex; gap:.6rem; flex-wrap:wrap; margin:.1rem 0 1rem; font-size:.8rem; color:{INK_SOFT}; }}
.pf-end span {{ border:1px dashed {LINE}; border-radius:6px; padding:.3rem .6rem; background:#FFFFFF; }}
@media (max-width: 1000px) {{
  .pf-lanes {{ display:none; }}
  .pf {{ flex-direction:column; }}
  .pf-box {{ flex-direction:row; align-items:center; gap:.8rem; padding:.6rem .8rem; }}
  .pf-box .pf-n {{ flex:0 0 4.2rem; }}
  .pf-box .pf-t {{ flex:0 0 38%; }}
  .pf-box .pf-o {{ margin:0; border:0; padding:0; }}
  .pf-arrow {{ flex:0 0 1.4rem; transform:rotate(90deg); }} }}

/* stock ticker */
.ticker {{ position:relative; overflow:hidden; white-space:nowrap; background:#0B1630; border-radius:12px;
  border:1px solid rgba(194,145,62,.5); margin:-.3rem 0 1rem; height:38px; display:flex; align-items:center;
  -webkit-mask-image: linear-gradient(90deg, transparent 0, #000 70px, #000 calc(100% - 70px), transparent 100%); }}
.ticker-label {{ position:absolute; left:0; top:0; bottom:0; z-index:2; display:flex; align-items:center; gap:.4rem;
  padding:0 .9rem; background:{GOLD_GRADIENT}; color:#0B1630; font-size:.7rem; font-weight:800; letter-spacing:.12em; }}
.ticker-track {{ display:inline-flex; gap:0; animation: tick linear infinite; padding-left:100%; }}
.ticker:hover .ticker-track {{ animation-play-state: paused; }}
.ticker-item {{ display:inline-flex; align-items:baseline; gap:.45rem; padding:0 1.1rem; font-size:.84rem; color:#E9ECF5;
  border-right:1px solid rgba(255,255,255,.08); }}
.ticker-item .s {{ font-weight:800; color:#FFFFFF; letter-spacing:.02em; }}
.ticker-item .p {{ font-weight:600; }}
.ticker-item .o {{ color:#8C93A6; font-size:.74rem; }}
.ticker-item .u {{ color:#4ADE9A; font-weight:700; }}
.ticker-item .d {{ color:#FF7A8A; font-weight:700; }}
@keyframes tick {{ from {{ transform: translateX(0); }} to {{ transform: translateX(-100%); }} }}

.disclaimer {{ font-size:.76rem; color:{INK_SOFT}; border-top:1px solid {LINE}; margin-top:2.5rem;
  padding-top:.9rem; line-height:1.55; }}
.soon {{ border:1.5px dashed {GOLD_LIGHT}; border-radius:16px; padding:1.4rem;
  background: linear-gradient(135deg, #FFFFFF 0%, #FBF6EA 100%); }}

[data-testid="stDataFrame"] {{ border:1px solid {LINE}; border-radius:14px; overflow:hidden; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
[data-testid="stExpander"] details {{ border-radius:14px; border-color:{LINE}; background:{CARD}; }}
.stTabs [data-baseweb="tab-list"] {{ gap:.3rem; border-bottom:1px solid {LINE}; }}
.stTabs [aria-selected="true"] {{ color:{NAVY}; font-weight:700; }}
.stTabs [data-baseweb="tab-highlight"] {{ background:{CHAMPAGNE}; }}
@media (max-width: 640px) {{
  .page-title {{ font-size:1.7rem; }} .hero {{ padding:1.5rem; }} .hero h1 {{ font-size:2rem; }}
  .kpi-value {{ font-size:1.25rem; }}
}}
</style>
"""


def inject() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    _chart_tools()


# Every chart in the app gets TradingView-style tools in its hover toolbar: zoom, pan, draw lines,
# free-hand paths, rectangles and circles, an eraser, reset and save-as-picture. Pages that asked for no
# toolbar get it too (the user wants analysis tools on all charts); only gauges marked staticPlot stay bare.
CHART_TOOLS = {"displaylogo": False, "displayModeBar": "hover",
               "modeBarButtonsToAdd": ["drawline", "drawopenpath", "drawrect", "drawcircle", "eraseshape"],
               "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
               "toImageButtonOptions": {"format": "png", "scale": 2}}


def _chart_tools() -> None:
    from streamlit.delta_generator import DeltaGenerator

    if getattr(DeltaGenerator.plotly_chart, "_studio_tools", False):
        return
    orig = getattr(DeltaGenerator.plotly_chart, "_studio_orig", DeltaGenerator.plotly_chart)

    def plotly_chart(self, figure_or_data, *args, config=None, **kwargs):
        cfg = dict(config or {})
        if not cfg.get("staticPlot"):
            keep = {k: v for k, v in cfg.items() if k not in ("displayModeBar",)}
            cfg = {**CHART_TOOLS, **keep}
            if isinstance(figure_or_data, go.Figure):
                figure_or_data.update_layout(
                    newshape=dict(line=dict(color=CHAMPAGNE, width=2), fillcolor="rgba(194,145,62,.12)"),
                    modebar=dict(bgcolor="rgba(255,255,255,.85)", color=INK_SOFT, activecolor=NAVY))
        return orig(self, figure_or_data, *args, config=cfg, **kwargs)

    plotly_chart._studio_tools = True
    plotly_chart._studio_orig = orig
    DeltaGenerator.plotly_chart = plotly_chart
    st.plotly_chart = lambda *a, **k: plotly_chart(st._main, *a, **k)


def _plotly_template() -> None:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family="Inter, system-ui, sans-serif", color=INK, size=13),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES, hovermode="x unified",
        margin=dict(l=10, r=10, t=56, b=10),
        title=dict(x=0, xanchor="left", y=0.98, yanchor="top",
                   font=dict(family="Playfair Display, Georgia, serif", size=17, color=INK)),
        xaxis=dict(showgrid=False, linecolor=LINE, ticks="outside", tickcolor=LINE),
        yaxis=dict(gridcolor="#F0EBE0", zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=1, xanchor="right",
                    bgcolor="rgba(0,0,0,0)", font=dict(size=12)),
        hoverlabel=dict(bgcolor=CARD, bordercolor=LINE, font=dict(color=INK)),
    )
    pio.templates["studio"] = t
    pio.templates.default = "studio"


_plotly_template()
