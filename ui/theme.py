"""Visual identity — "Electric Fintech": vivid indigo → violet → pink gradients, cyan highlights,
crisp cool-white canvas. One primary colour (indigo) leads; gradients and highlights add energy.
Traffic-light colours are reserved for decisions.
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ── palette ──────────────────────────────────────────────────────────────────
INK = "#111437"          # headings & numbers
INK_SOFT = "#5A6080"     # secondary text
CANVAS = "#F7F8FF"       # page background (cool white)
CARD = "#FFFFFF"
LINE = "#E6E8FA"         # hairlines & borders
INDIGO = "#4F46E5"       # primary
VIOLET = "#7C3AED"
PINK = "#EC4899"
CYAN = "#06B6D4"
AMBER = "#F59E0B"
LIME = "#84CC16"
SKY = "#0EA5E9"
MUTED = "#A3A9C9"        # neutral series (e.g. "in ₹" comparison lines)
ACCENT = INDIGO
ACCENT_SOFT = "#EEF0FF"
GOLD = AMBER             # legacy name: warm highlight colour
GREEN, ORANGE, RED = "#10B981", "#F97316", "#EF4444"
GRADIENT = f"linear-gradient(120deg, {INDIGO} 0%, {VIOLET} 55%, {PINK} 100%)"
SERIES = [INDIGO, CYAN, PINK, AMBER, VIOLET, LIME, SKY, ORANGE]


def ramp(n: int) -> list[str]:
    """n colours blending cyan → indigo → violet → pink (for funnels, sequences)."""
    stops = [(6, 182, 212), (79, 70, 229), (124, 58, 237), (236, 72, 153)]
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
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@600;700;800&family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;
  font-feature-settings: "tnum" 1;
}}
h1, h2, h3, .display {{ font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important; color: {INK};
  letter-spacing: -0.02em; }}
h3 {{ font-weight: 800 !important; }}

/* canvas with soft colour glows */
[data-testid="stAppViewContainer"] {{
  background:
    radial-gradient(900px 420px at 100% -10%, rgba(124,58,237,.10), transparent 60%),
    radial-gradient(700px 380px at -10% 0%, rgba(6,182,212,.10), transparent 60%),
    radial-gradient(800px 500px at 50% 120%, rgba(236,72,153,.06), transparent 60%),
    {CANVAS};
}}
[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1240px; }}

/* sidebar */
[data-testid="stSidebar"] {{ background: linear-gradient(180deg, #FFFFFF 0%, #F3F2FF 55%, #FDF2F8 100%);
  border-right: 1px solid {LINE}; }}
[data-testid="stSidebarNav"] a {{ border-radius: 10px; }}
[data-testid="stSidebarNav"] a[aria-current="page"] {{ background: {ACCENT_SOFT}; }}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{ color: {INDIGO}; font-weight: 700; }}

/* buttons */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 999px; padding: .5rem 1.2rem; font-weight: 600; border: 1px solid {LINE};
  background: {CARD}; color: {INK}; transition: all .15s ease; }}
.stButton > button:hover, .stDownloadButton > button:hover {{ border-color: {INDIGO}; color: {INDIGO};
  transform: translateY(-1px); box-shadow: 0 6px 16px rgba(79,70,229,.15); }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"] {{
  background: {GRADIENT}; border: 0; color: #FFFFFF;
  box-shadow: 0 8px 20px rgba(124,58,237,.30); }}
.stButton > button[kind="primary"]:hover {{ color: #FFFFFF; filter: brightness(1.06);
  box-shadow: 0 10px 26px rgba(124,58,237,.40); }}

/* page header */
.page-head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:1rem;
  flex-wrap:wrap; margin-bottom: 1.1rem; }}
.eyebrow {{ font-size:.74rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase;
  color:{VIOLET}; margin-bottom:.3rem; }}
.page-title {{ font-family:'Plus Jakarta Sans',sans-serif; font-size:2.25rem; font-weight:800;
  line-height:1.12; margin:0; letter-spacing:-0.03em;
  background:{GRADIENT}; -webkit-background-clip:text; background-clip:text;
  color:transparent !important; -webkit-text-fill-color:transparent; display:inline-block;
  padding-bottom:.08em; }}
.page-title span {{ color:transparent !important; -webkit-text-fill-color:transparent; }}
[data-testid="stHeaderActionElements"], .page-title a {{ display:none !important; }}
.page-sub {{ color:{INK_SOFT}; font-size:1rem; margin-top:.4rem; max-width: 720px; }}

/* status badge */
.badge {{ display:inline-flex; align-items:center; gap:.45rem; padding:.34rem .8rem;
  border-radius:999px; font-size:.78rem; font-weight:700; border:1px solid {LINE};
  background:{CARD}; color:{INK}; white-space:nowrap; box-shadow:0 4px 12px rgba(79,70,229,.08); }}
.badge .dot {{ width:8px; height:8px; border-radius:50%; }}
.badge.live .dot {{ background:{GREEN}; animation: pulse 1.6s infinite; }}
.badge.delayed .dot {{ background:{AMBER}; }}
.badge.demo .dot {{ background:{VIOLET}; }}
.badge .when {{ color:{INK_SOFT}; font-weight:500; }}
@keyframes pulse {{ 0% {{ box-shadow:0 0 0 0 rgba(16,185,129,.55); }}
  70% {{ box-shadow:0 0 0 7px rgba(16,185,129,0); }} 100% {{ box-shadow:0 0 0 0 rgba(16,185,129,0); }} }}

/* cards & KPIs */
.card {{ background:{CARD}; border:1px solid {LINE}; border-radius:18px; padding:1.1rem 1.2rem;
  box-shadow: 0 10px 30px rgba(79,70,229,.07); height:100%; transition: transform .15s ease, box-shadow .15s ease; }}
.card:hover {{ transform: translateY(-2px); box-shadow: 0 14px 34px rgba(79,70,229,.12); }}
.kpi {{ position:relative; overflow:hidden; }}
.kpi::before {{ content:""; position:absolute; left:0; top:0; right:0; height:4px; background:{GRADIENT}; }}
.kpi-label {{ font-size:.8rem; color:{INK_SOFT}; font-weight:600; display:flex; gap:.3rem;
  align-items:center; letter-spacing:.01em; }}
.kpi-value {{ font-family:'Plus Jakarta Sans',sans-serif; font-size:clamp(1rem, 1.45vw, 1.5rem);
  font-weight:800; color:{INK}; margin-top:.2rem; letter-spacing:-0.02em; white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis; }}
.kpi-sub {{ overflow-wrap:break-word; }}
.kpi-sub {{ font-size:.8rem; color:{INK_SOFT}; margin-top:.15rem; }}
.up {{ color:{GREEN}; font-weight:700; }} .down {{ color:{RED}; font-weight:700; }}
.tip {{ display:inline-flex; width:15px; height:15px; border-radius:50%; background:{ACCENT_SOFT};
  color:{INDIGO}; font-size:.62rem; font-weight:700; align-items:center; justify-content:center;
  cursor:help; text-transform:none; }}

/* chips */
.chip {{ display:inline-flex; align-items:center; gap:.3rem; padding:.18rem .65rem;
  border-radius:999px; font-size:.76rem; font-weight:700; }}
.chip.proceed {{ background:#D1FAE5; color:#047857; }}
.chip.investigate {{ background:#FEF3C7; color:#B45309; }}
.chip.reduce {{ background:#FFEDD5; color:#C2410C; }}
.chip.reject {{ background:#FEE2E2; color:#B91C1C; }}
.chip.neutral {{ background:{ACCENT_SOFT}; color:{INDIGO}; }}

/* journey steps */
.step {{ display:flex; gap:.8rem; align-items:flex-start; }}
.step-n {{ flex:0 0 32px; height:32px; border-radius:10px; background:{GRADIENT}; color:#FFFFFF;
  font-weight:800; display:flex; align-items:center; justify-content:center; font-size:.88rem;
  box-shadow:0 6px 14px rgba(124,58,237,.30); }}
.step-t {{ font-weight:700; color:{INK}; }}
.step-d {{ font-size:.86rem; color:{INK_SOFT}; margin-top:.15rem; }}

/* hero */
.hero {{ position:relative; overflow:hidden; background:{GRADIENT}; border-radius: 26px;
  padding: 2.4rem 2.4rem 2.2rem; color: #FFFFFF; margin-bottom: 1.4rem;
  box-shadow: 0 24px 60px rgba(124,58,237,.35); }}
.hero::before {{ content:""; position:absolute; width:420px; height:420px; right:-120px; top:-160px;
  border-radius:50%; background: radial-gradient(circle, rgba(6,182,212,.55), transparent 65%); }}
.hero::after {{ content:""; position:absolute; width:300px; height:300px; left:35%; bottom:-190px;
  border-radius:50%; background: radial-gradient(circle, rgba(255,255,255,.22), transparent 65%); }}
.hero > * {{ position:relative; z-index:1; }}
.hero h1 {{ color:#FFFFFF !important; font-size:2.6rem; font-weight:800 !important; margin:0 0 .6rem;
  line-height:1.08; letter-spacing:-0.03em; }}
.hero p {{ color:rgba(255,255,255,.90); font-size:1.06rem; max-width:660px; margin:0; }}
.hero .eyebrow {{ color:#A5F3FC; }}
.hero em {{ font-style:normal; background:rgba(255,255,255,.18); padding:0 .35rem; border-radius:6px; }}

.disclaimer {{ font-size:.76rem; color:{INK_SOFT}; border-top:1px solid {LINE}; margin-top:2.5rem;
  padding-top:.9rem; line-height:1.55; }}
.soon {{ border:1.5px dashed #C7CBF3; border-radius:18px; padding:1.4rem;
  background: linear-gradient(135deg, #FFFFFF 0%, #F5F3FF 100%); }}

[data-testid="stDataFrame"] {{ border:1px solid {LINE}; border-radius:14px; overflow:hidden; }}
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:18px; }}
[data-testid="stExpander"] details {{ border-radius:14px; border-color:{LINE}; background:{CARD}; }}
.stTabs [data-baseweb="tab-list"] {{ gap:.3rem; }}
.stTabs [aria-selected="true"] {{ color:{INDIGO}; }}
@media (max-width: 640px) {{
  .page-title {{ font-size:1.7rem; }} .hero {{ padding:1.5rem; }} .hero h1 {{ font-size:1.8rem; }}
  .kpi-value {{ font-size:1.25rem; }}
}}
</style>
"""


def inject() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def _plotly_template() -> None:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family="Inter, system-ui, sans-serif", color=INK, size=13),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES, hovermode="x unified",
        margin=dict(l=10, r=10, t=56, b=10),
        title=dict(x=0, xanchor="left", y=0.98, yanchor="top",
                   font=dict(family="Plus Jakarta Sans, Inter, sans-serif", size=16, color=INK)),
        xaxis=dict(showgrid=False, linecolor=LINE, ticks="outside", tickcolor=LINE),
        yaxis=dict(gridcolor="#ECEEF8", zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=1, xanchor="right",
                    bgcolor="rgba(0,0,0,0)", font=dict(size=12)),
        hoverlabel=dict(bgcolor=CARD, bordercolor=LINE, font=dict(color=INK)),
    )
    pio.templates["studio"] = t
    pio.templates.default = "studio"


_plotly_template()
