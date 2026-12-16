"""Premium PDF report engine (fpdf2 + matplotlib) in the app's "private banking" style.

Building blocks used by the three reports in ui/reports.py:
  cover page · section headings · KPI cards · tables (zebra, right-aligned numbers, coloured cells) ·
  paragraphs and bullet lists · call-out boxes · traffic-light chips · charts (matplotlib → PNG).

Fonts: DejaVu Sans / Serif, bundled with matplotlib (Unicode, so ₹, ≤, → print correctly; nothing to download).
"""
from __future__ import annotations

import io
import os
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from fpdf import FPDF  # noqa: E402
from fpdf.enums import XPos, YPos  # noqa: E402

# palette (ui/theme.py)
NAVY = (20, 48, 107)
INK = (11, 22, 48)
SOFT = (91, 100, 120)
MUTED = (140, 147, 166)
GOLD = (194, 145, 62)
GOLD_LIGHT = (233, 211, 163)
CANVAS = (251, 250, 247)
CREAM = (246, 241, 230)
LINE = (236, 230, 218)
EMERALD = (14, 147, 132)
GREEN = (18, 133, 91)
RED = (194, 54, 74)
BURGUNDY = (176, 54, 94)
SAPPHIRE = (47, 93, 184)
AMBER = (176, 120, 20)
HEX = {k: "#%02x%02x%02x" % v for k, v in dict(NAVY=NAVY, INK=INK, SOFT=SOFT, MUTED=MUTED, GOLD=GOLD,
                                                 GOLD_LIGHT=GOLD_LIGHT, EMERALD=EMERALD, GREEN=GREEN, RED=RED,
                                                 BURGUNDY=BURGUNDY, SAPPHIRE=SAPPHIRE, LINE=LINE).items()}
SERIES = [HEX["NAVY"], HEX["GOLD"], HEX["EMERALD"], HEX["BURGUNDY"], HEX["SAPPHIRE"], "#6E8B3D", "#D9703A",
          "#4A86C5", "#8A6420", "#A8AFC0", "#5B6478", "#E9A24A"]
DECISION = {"proceed": (GREEN, "Proceed"), "investigate": (AMBER, "Investigate"), "reduce": ((217, 112, 58), "Reduce"),
            "reject": (RED, "Reject")}

_FONT_DIR = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
DISCLAIMER = ("Educational project for the Equity Analysis & Portfolio Management course, SP Jain School of Global "
              "Management. Not investment advice; the authors are not SEBI-registered investment advisers or portfolio "
              "managers. Paper (simulated) trading only — no real orders are placed. Data from Yahoo Finance, Screener.in, "
              "RBI, MoSPI and the World Bank may be delayed or incomplete. Tax, NRI-limit and cost figures are simplified "
              "and must be verified before any real use. Past performance and backtests do not guarantee future results.")

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 7.4, "axes.edgecolor": "#D9D2C3", "axes.labelcolor": HEX["SOFT"],
    "axes.titlesize": 8.6, "axes.titleweight": "bold", "axes.titlecolor": HEX["INK"], "axes.titlelocation": "left",
    "axes.titlepad": 8, "xtick.labelsize": 6.8, "ytick.labelsize": 6.8, "axes.labelsize": 7,
    "xtick.color": HEX["SOFT"], "ytick.color": HEX["SOFT"], "axes.grid": True, "grid.color": "#F1ECE2",
    "grid.linewidth": .7, "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "legend.fontsize": 6.8, "figure.constrained_layout.use": True, "figure.dpi": 200, "savefig.dpi": 200, "axes.prop_cycle": plt.cycler(color=SERIES)})


class Report(FPDF):
    def __init__(self, title: str, kind: str, currency_note: str = ""):
        super().__init__(format="A4", unit="mm")
        self.title_, self.kind, self.ccy_note = title, kind, currency_note
        self.add_font("Sans", "", os.path.join(_FONT_DIR, "DejaVuSans.ttf"))
        self.add_font("Sans", "B", os.path.join(_FONT_DIR, "DejaVuSans-Bold.ttf"))
        self.add_font("Sans", "I", os.path.join(_FONT_DIR, "DejaVuSans-Oblique.ttf"))
        self.add_font("Sans", "BI", os.path.join(_FONT_DIR, "DejaVuSans-BoldOblique.ttf"))
        self.add_font("Serif", "", os.path.join(_FONT_DIR, "DejaVuSerif.ttf"))
        self.add_font("Serif", "B", os.path.join(_FONT_DIR, "DejaVuSerif-Bold.ttf"))
        self.add_font("Serif", "I", os.path.join(_FONT_DIR, "DejaVuSerif-Italic.ttf"))
        self.set_margins(16, 22, 16)
        self.set_auto_page_break(True, 20)
        self.set_title(title)
        self.set_author("NRI Portfolio Studio")
        self.set_creator("NRI Portfolio Studio")
        self._cover = False
        self._cover_pages = set()
        self._toc_page = None

    @property
    def W(self) -> float:  # noqa: N802
        return self.w - self.l_margin - self.r_margin

    # ── page furniture ──────────────────────────────────────────────────────
    def header(self):
        if self._cover:
            return
        self.set_fill_color(*NAVY)
        self.rect(0, 0, self.w, 11, "F")
        self.set_fill_color(*GOLD)
        self.rect(0, 11, self.w, .8, "F")
        self.set_xy(self.l_margin, 3.4)
        self.set_font("Serif", "B", 9)
        self.set_text_color(255, 255, 255)
        self.cell(self.W / 2, 4.5, "NRI Portfolio Studio")
        self.set_font("Sans", "", 7.5)
        self.set_text_color(*GOLD_LIGHT)
        self.cell(self.W / 2, 4.5, self.kind.upper(), align="R")
        self.set_y(18)

    def footer(self):
        if self._cover or self.page_no() in self._cover_pages:
            return
        self.set_y(-13)
        self.set_draw_color(*LINE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(1.5)
        self.set_font("Sans", "", 6.8)
        self.set_text_color(*MUTED)
        ccy = "INR" if "rupee" in self.ccy_note else "AED" if self.ccy_note else ""
        self.cell(self.W * .8, 4, f"{self.title_[:60]} · {datetime.now():%d %b %Y} · Educational use only, not "
                  f"investment advice" + (f" · Amounts in {ccy}" if ccy else ""))
        self.cell(self.W * .2, 4, f"Page {self.page_no()} of {{nb}}", align="R")

    # ── cover ───────────────────────────────────────────────────────────────
    def cover(self, title: str, subtitle: str, prepared_for: str = "", facts: list[tuple[str, str]] | None = None,
              tagline: str = "Earned in the Gulf. Compounding in India."):
        self._cover = True
        self.add_page()
        self._cover_pages.add(self.page_no())
        self.set_auto_page_break(False)
        self.set_fill_color(*NAVY)
        self.rect(0, 0, self.w, self.h, "F")
        self.set_fill_color(28, 60, 128)                     # subtle lighter band
        self.rect(0, 0, self.w, 92, "F")
        self.set_fill_color(*GOLD)
        self.rect(16, 30, 14, 14, "F")
        self.set_xy(16, 31.6)
        self.set_font("Serif", "B", 15)
        self.set_text_color(*NAVY)
        self.cell(14, 10, "N", align="C")
        self.set_xy(34, 31)
        self.set_font("Serif", "B", 13)
        self.set_text_color(255, 255, 255)
        self.cell(0, 6, "NRI Portfolio Studio")
        self.set_xy(34, 37.5)
        self.set_font("Sans", "", 7.5)
        self.set_text_color(*GOLD_LIGHT)
        self.cell(0, 5, "GULF NRI  ·  INDIA EQUITIES")
        self.set_xy(16, 112)
        self.set_font("Sans", "B", 8.5)
        self.set_text_color(*GOLD)
        self.cell(0, 6, self.kind.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_fill_color(*GOLD)
        self.rect(16, self.get_y() + 1, 28, .9, "F")
        self.ln(6)
        self.set_font("Serif", "B", 30)
        self.set_text_color(255, 255, 255)
        self.multi_cell(self.W, 13, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)
        self.set_font("Sans", "", 11.5)
        self.set_text_color(215, 222, 238)
        self.multi_cell(self.W * .85, 6.5, subtitle, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if facts:
            self.ln(10)
            y0 = self.get_y()
            n = len(facts)
            w = self.W / n
            for i, (k, v) in enumerate(facts):
                x = 16 + i * w
                self.set_draw_color(*GOLD)
                self.set_line_width(.4)
                self.line(x, y0, x, y0 + 15)
                self.set_xy(x + 3, y0)
                self.set_font("Sans", "", 7)
                self.set_text_color(*GOLD_LIGHT)
                self.cell(w - 4, 4.5, k.upper())
                self.set_xy(x + 3, y0 + 5.5)
                self.set_font("Serif", "B", 12.5)
                self.set_text_color(255, 255, 255)
                self.cell(w - 4, 7, v)
            self.set_line_width(.2)
        self.set_xy(16, self.h - 52)
        if prepared_for:
            self.set_font("Sans", "", 8)
            self.set_text_color(*GOLD_LIGHT)
            self.cell(0, 5, "PREPARED FOR", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.set_font("Serif", "B", 13)
            self.set_text_color(255, 255, 255)
            self.cell(0, 7, prepared_for, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Sans", "", 8.5)
        self.set_text_color(200, 208, 228)
        self.cell(0, 6, f"{datetime.now():%d %B %Y, %H:%M}" + (f"  ·  {self.ccy_note}" if self.ccy_note else ""),
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_xy(16, self.h - 24)
        self.set_font("Serif", "I", 10)
        self.set_text_color(*GOLD_LIGHT)
        self.cell(0, 5, tagline, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Sans", "", 6.3)
        self.set_text_color(150, 162, 190)
        self.multi_cell(self.W, 3.2, "Educational project · not investment advice · paper trading only")
        self.set_auto_page_break(True, 20)
        self._cover = False

    # ── contents page ───────────────────────────────────────────────────────
    def contents(self, intro: str = ""):
        """A contents page listing every section with its page number (filled in when the PDF is written)."""
        self._toc_intro = intro
        self.add_page()                     # the contents get their own page; the placeholder then breaks to the next
        self.insert_toc_placeholder(self._render_toc, pages=1)

    def _render_toc(self, pdf, outline):
        self.set_y(26)
        self.set_font("Sans", "B", 7)
        self.set_text_color(*GOLD)
        self.cell(0, 4, "IN THIS REPORT", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Serif", "B", 20)
        self.set_text_color(*INK)
        self.cell(0, 11, "Contents", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_fill_color(*GOLD)
        self.rect(self.l_margin, self.get_y() + .5, 16, .8, "F")
        self.ln(6)
        if getattr(self, "_toc_intro", ""):
            self.set_font("Sans", "", 9)
            self.set_text_color(*SOFT)
            self.multi_cell(self.W, 4.8, self._toc_intro, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
            self.ln(4)
        n = 0
        for sec in outline:
            if sec.level != 0:
                continue
            n += 1
            y = self.get_y()
            self.set_font("Serif", "B", 11)
            self.set_text_color(*GOLD)
            self.cell(12, 8, f"{n:02d}")
            self.set_text_color(*INK)
            self.set_font("Sans", "", 10)
            label = sec.name
            tw = self.get_string_width(label)
            self.cell(tw + 2, 8, label, link=self.add_link(page=sec.page_number))
            x0 = self.l_margin + 12 + tw + 4
            x1 = self.l_margin + self.W - 12
            self.set_draw_color(*LINE)
            self.set_dash_pattern(dash=.4, gap=1.2)
            self.line(x0, y + 5.6, x1, y + 5.6)
            self.set_dash_pattern()
            self.set_xy(x1, y)
            self.set_font("Sans", "B", 10)
            self.set_text_color(*NAVY)
            self.cell(12, 8, str(sec.page_number), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1.2)

    # ── content blocks ──────────────────────────────────────────────────────
    def new_page(self):
        self.add_page()

    def need(self, h: float):
        if self.get_y() + h > self.h - self.b_margin:
            self.add_page()

    def section(self, title: str, eyebrow: str = "", intro: str = "", keep: float = 60, new_page: bool = False):
        if new_page and self.get_y() > 40:
            self.add_page()
        else:
            self.need(keep)                 # never strand a heading at the bottom of a page
        self.start_section(title, level=0)
        self.ln(3)
        if eyebrow:
            self.set_font("Sans", "B", 7)
            self.set_text_color(*GOLD)
            self.cell(0, 4, eyebrow.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font("Serif", "B", 15)
        self.set_text_color(*INK)
        self.cell(0, 8, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_fill_color(*GOLD)
        self.rect(self.l_margin, self.get_y() + .5, 16, .8, "F")
        self.ln(3.5)
        if intro:
            self.para(intro, color=SOFT)

    def sub(self, title: str, keep: float = 22):
        self.need(keep)
        self.ln(2)
        self.set_font("Sans", "B", 9.5)
        self.set_text_color(*NAVY)
        self.cell(0, 6, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def para(self, text: str, size: float = 9, color=INK, style: str = "", lh: float = 4.6):
        self.set_font("Sans", style, size)
        self.set_text_color(*color)
        self.multi_cell(self.W, lh, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
        self.ln(1)

    def bullets(self, items: list[str], size: float = 8.8, color=None):
        for it in items:
            self.need(8)
            y = self.get_y()
            self.set_fill_color(*(color or GOLD))
            self.rect(self.l_margin + 1, y + 1.7, 1.4, 1.4, "F")
            self.set_xy(self.l_margin + 5, y)
            self.set_font("Sans", "", size)
            self.set_text_color(*INK)
            self.multi_cell(self.W - 5, 4.5, it, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
            self.ln(.6)

    def flags(self, flags: list[tuple[str, str]], size: float = 8.3):
        """Traffic-light list: coloured chip + reason."""
        for d, reason in flags:
            col, lab = DECISION.get(d, (SOFT, d.title()))
            self.need(8)
            y = self.get_y()
            self.set_fill_color(*col)
            self.set_text_color(255, 255, 255)
            self.set_font("Sans", "B", 6.5)
            self.set_xy(self.l_margin, y + .3)
            self.cell(20, 4.2, lab.upper(), align="C", fill=True)
            self.set_xy(self.l_margin + 23, y)
            self.set_font("Sans", "", size)
            self.set_text_color(*INK)
            self.multi_cell(self.W - 23, 4.6, reason, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(.8)

    def chip(self, decision: str, text: str | None = None):
        col, lab = DECISION.get(decision, (SOFT, decision.title()))
        self.set_fill_color(*col)
        self.set_text_color(255, 255, 255)
        self.set_font("Sans", "B", 8)
        w = self.get_string_width(text or lab) + 8
        self.cell(w, 6, text or lab, align="C", fill=True)

    def kpis(self, items: list[tuple[str, str, str]], cols: int = 4):
        """Cards: (label, value, sub). Wraps onto rows of `cols`."""
        gap = 3
        w = (self.W - gap * (cols - 1)) / cols
        h = 21
        for r0 in range(0, len(items), cols):
            self.need(h + 3)
            y = self.get_y()
            for i, (lab, val, sub) in enumerate(items[r0:r0 + cols]):
                x = self.l_margin + i * (w + gap)
                self.set_fill_color(255, 255, 255)
                self.set_draw_color(*LINE)
                self.rect(x, y, w, h, "DF")
                self.set_fill_color(*GOLD)
                self.rect(x, y, w, .9, "F")
                self.set_xy(x + 3, y + 2.6)
                self.set_font("Sans", "B", 6.4)
                self.set_text_color(*SOFT)
                self.cell(w - 6, 3.5, lab.upper())
                self.set_xy(x + 3, y + 7)
                self.set_font("Serif", "B", 12.5 if len(val) < 14 else 10)
                self.set_text_color(*INK)
                self.cell(w - 6, 6.5, val)
                self.set_xy(x + 3, y + 14.2)
                self.set_font("Sans", "", 6.6)
                self.set_text_color(*MUTED)
                self.cell(w - 6, 3.5, sub[:60])
            self.set_y(y + h + 3)

    def callout(self, title: str, text: str, color=GOLD, fill=CREAM):
        self.set_font("Sans", "", 8.8)
        lines = len(self.multi_cell(self.W - 12, 4.6, text, dry_run=True, output="LINES", markdown=True))
        h = 9 + lines * 4.6 + 3
        self.need(h + 2)
        y = self.get_y()
        self.set_fill_color(*fill)
        self.rect(self.l_margin, y, self.W, h, "F")
        self.set_fill_color(*color)
        self.rect(self.l_margin, y, 1.4, h, "F")
        self.set_xy(self.l_margin + 6, y + 3)
        self.set_font("Sans", "B", 8.5)
        self.set_text_color(*color if color != GOLD else NAVY)
        self.cell(0, 4.5, title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_x(self.l_margin + 6)
        self.set_font("Sans", "", 8.8)
        self.set_text_color(*INK)
        self.multi_cell(self.W - 12, 4.6, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
        self.set_y(y + h + 3)

    def table(self, header: list[str], rows: list[list], widths: list[float] | None = None,
              align: list[str] | None = None, size: float = 7.6, colors: dict | None = None, max_rows: int = 200,
              bold_rows: set | None = None, total_last: bool = False, neg_red: bool = False,
              highlight_rows: set | None = None):
        """Zebra table. `colors` maps (row, col) → RGB text colour. Numbers right-aligned by default.
        `total_last` styles the last row as a total; `neg_red` colours right-aligned negatives red;
        `highlight_rows` tints rows (e.g. the stock itself in a peer table)."""
        colors = dict(colors or {})
        bold_rows = set(bold_rows or ())
        if total_last and rows:
            bold_rows.add(len(rows) - 1)
        n = len(header)
        widths = widths or [self.W / n] * n
        s = sum(widths)
        widths = [w * self.W / s for w in widths]
        align = align or (["L"] + ["R"] * (n - 1))
        lh = size * .52

        def head():
            self.set_fill_color(*NAVY)
            self.set_text_color(255, 255, 255)
            self.set_font("Sans", "B", size - .4)
            y = self.get_y()
            hh = max(len(self.multi_cell(w - 2, lh, str(t), dry_run=True, output="LINES")) for w, t in zip(widths, header))
            hh = hh * lh + 2.6
            x = self.l_margin
            for w, t, a in zip(widths, header, align):
                self.rect(x, y, w, hh, "F")
                self.set_xy(x + 1, y + 1.3)
                self.multi_cell(w - 2, lh, str(t), align=a)
                x += w
            self.set_y(y + hh)

        self.need(16)
        head()
        for i, r in enumerate(rows[:max_rows]):
            self.set_font("Sans", "", size)
            hh = max(len(self.multi_cell(w - 2, lh, str(v), dry_run=True, output="LINES")) for w, v in zip(widths, r))
            hh = hh * lh + 2.2
            if self.get_y() + hh > self.h - self.b_margin:
                self.add_page()
                head()
                self.set_font("Sans", "", size)
            y = self.get_y()
            if highlight_rows and i in highlight_rows:
                self.set_fill_color(*CREAM)
                self.rect(self.l_margin, y, self.W, hh, "F")
            elif total_last and i == len(rows) - 1:
                self.set_fill_color(238, 241, 248)
                self.rect(self.l_margin, y, self.W, hh, "F")
                self.set_draw_color(*NAVY)
                self.line(self.l_margin, y, self.l_margin + self.W, y)
            elif i % 2:
                self.set_fill_color(*CANVAS)
                self.rect(self.l_margin, y, self.W, hh, "F")
            x = self.l_margin
            for j, (w, v, a) in enumerate(zip(widths, r, align)):
                c = colors.get((i, j))
                sv = str(v)
                if c is None and neg_red and a == "R" and sv[:1] in ("-", "−") and len(sv) > 1:
                    c = RED
                self.set_text_color(*(c or INK))
                self.set_font("Sans", "B" if (colors.get((i, j)) or i in bold_rows) else "", size)
                self.set_xy(x + 1, y + 1.1)
                self.multi_cell(w - 2, lh, str(v), align=a)
                x += w
            self.set_draw_color(*LINE)
            self.line(self.l_margin, y + hh, self.l_margin + self.W, y + hh)
            self.set_y(y + hh)
        if len(rows) > max_rows:
            self.para(f"… and {len(rows) - max_rows} more rows.", size=7, color=MUTED)
        self.ln(2.5)

    def kv(self, rows: list[tuple[str, str]], label_w: float = 58, size: float = 8.8):
        for k, v in rows:
            self.need(7)
            y = self.get_y()
            self.set_font("Sans", "", size)
            self.set_text_color(*SOFT)
            self.set_xy(self.l_margin, y)
            self.multi_cell(label_w, 4.8, k)
            y1 = self.get_y()
            self.set_xy(self.l_margin + label_w, y)
            self.set_font("Sans", "B", size)
            self.set_text_color(*INK)
            self.multi_cell(self.W - label_w, 4.8, v, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.set_y(max(y1, self.get_y()) + .6)
            self.set_draw_color(*LINE)
            self.line(self.l_margin, self.get_y() - .3, self.l_margin + self.W, self.get_y() - .3)

    @staticmethod
    def _png(fig) -> tuple[io.BytesIO, float, float]:
        """Render a figure; return the PNG and its natural size in mm (so 7-pt text prints as 7 pt)."""
        from PIL import Image

        buf = io.BytesIO()
        dpi = fig.get_dpi()
        fig.savefig(buf, format="png", bbox_inches="tight", pad_inches=.04, facecolor="white", dpi=dpi)
        plt.close(fig)
        buf.seek(0)
        with Image.open(buf) as im:
            pw, ph = im.size
        buf.seek(0)
        return buf, pw / dpi * 25.4, ph / dpi * 25.4

    def chart(self, fig, width: float | None = None, x: float | None = None, caption: str = ""):
        """Place a chart at its natural size (shrunk only if wider than `width`), centred, caption below."""
        buf, nw, nh = self._png(fig)
        w = min(width or self.W, nw)
        h = nh * w / nw
        cap_h = 0
        if caption:
            self.set_font("Sans", "I", 7)
            cap_h = 3.6 * len(self.multi_cell(self.W, 3.6, caption, dry_run=True, output="LINES")) + 1
        self.need(h + cap_h + 3)
        y = self.get_y()
        self.image(buf, x=x if x is not None else self.l_margin + (self.W - w) / 2, y=y, w=w)
        self.set_y(y + h + 1.5)
        if caption:
            self.set_font("Sans", "I", 7)
            self.set_text_color(*MUTED)
            self.multi_cell(self.W, 3.6, caption, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2.5)

    def charts_row(self, figs: list, captions: list[str] | None = None, gap: float = 6):
        """Side-by-side charts, each at natural size within its column, tops aligned."""
        n = len(figs)
        cw = (self.W - gap * (n - 1)) / n
        imgs = [self._png(f) for f in figs]
        sizes = [(min(cw, nw), nh * min(cw, nw) / nw) for _, nw, nh in imgs]
        h = max(s[1] for s in sizes)
        cap_h = 0
        if captions:
            self.set_font("Sans", "I", 7)
            cap_h = max(3.6 * len(self.multi_cell(cw, 3.6, c or "", dry_run=True, output="LINES")) for c in captions) + 1
        self.need(h + cap_h + 3)
        y = self.get_y()
        for i, ((b, _, _), (w, _)) in enumerate(zip(imgs, sizes)):
            self.image(b, x=self.l_margin + i * (cw + gap) + (cw - w) / 2, y=y, w=w)
        if captions:
            self.set_font("Sans", "I", 7)
            self.set_text_color(*MUTED)
            for i, c in enumerate(captions):
                self.set_xy(self.l_margin + i * (cw + gap), y + h + 1.5)
                self.multi_cell(cw, 3.6, c or "")
        self.set_y(y + h + 1.5 + cap_h)
        self.ln(2.5)

    def takeaways(self, title: str, items: list[str], color=NAVY):
        """Numbered key points in a tinted box."""
        self.set_font("Sans", "", 8.8)
        lines = [len(self.multi_cell(self.W - 18, 4.6, t, dry_run=True, output="LINES", markdown=True)) for t in items]
        h = 10 + sum(l_ * 4.6 + 1.6 for l_ in lines) + 2
        self.need(min(h, 120) + 2)
        y = self.get_y()
        self.set_fill_color(240, 243, 250)
        self.rect(self.l_margin, y, self.W, h, "F")
        self.set_fill_color(*color)
        self.rect(self.l_margin, y, 1.4, h, "F")
        self.set_xy(self.l_margin + 6, y + 3)
        self.set_font("Sans", "B", 8.6)
        self.set_text_color(*color)
        self.cell(0, 4.5, title.upper(), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1.5)
        for i, t in enumerate(items, 1):
            yy = self.get_y()
            self.set_xy(self.l_margin + 6, yy)
            self.set_font("Serif", "B", 9)
            self.set_text_color(*GOLD)
            self.cell(6, 4.6, f"{i}")
            self.set_xy(self.l_margin + 12, yy)
            self.set_font("Sans", "", 8.8)
            self.set_text_color(*INK)
            self.multi_cell(self.W - 18, 4.6, t, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
            self.ln(1.6)
        self.set_y(max(self.get_y(), y + h) + 3)

    def note(self, text: str, size: float = 7.2):
        self.set_font("Sans", "I", size)
        self.set_text_color(*MUTED)
        self.multi_cell(self.W, size * .5, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT, markdown=True)
        self.ln(1.5)

    def disclaimer(self, extra: list[str] | None = None):
        self.section("Important information", "Disclosures")
        self.para(DISCLAIMER, size=7.8, color=SOFT)
        if extra:
            self.bullets(extra, size=7.8)

    def output_bytes(self) -> bytes:
        self.alias_nb_pages()
        return bytes(self.output())


# ── chart helpers (matplotlib) ───────────────────────────────────────────────

def fig(w: float = 7.2, h: float = 2.8):
    return plt.subplots(figsize=(w, h))


def money_axis(ax, prefix: str, axis: str = "y"):
    import matplotlib.ticker as mt

    def f(v, _):
        a = abs(v)
        if prefix.strip() == "₹":
            s = f"{a / 1e7:,.1f} cr" if a >= 1e7 else f"{a / 1e5:,.1f} L" if a >= 1e5 else f"{a:,.0f}"
        else:
            s = f"{a / 1e6:,.1f}m" if a >= 1e6 else f"{a / 1e3:,.0f}k" if a >= 1e3 else f"{a:,.0f}"
        return ("-" if v < 0 else "") + prefix + s

    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(mt.FuncFormatter(f))


def pct_axis(ax, axis: str = "y", decimals: int = 0):
    import matplotlib.ticker as mt

    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(mt.PercentFormatter(1.0, decimals=decimals))


def donut(labels: list[str], values: list[float], title: str = "", w: float = 3.6, h: float = 3.0):
    f, ax = plt.subplots(figsize=(w, h))
    wedges, _ = ax.pie(values, colors=(SERIES * 3)[:len(values)], startangle=90, counterclock=False,
                       wedgeprops=dict(width=.36, edgecolor="white", linewidth=1.2))
    ax.set_title(title)
    tot = sum(values)
    ax.legend(wedges, [f"{l_[:22]}  {v / tot:.0%}" for l_, v in zip(labels, values)], loc="center left",
              bbox_to_anchor=(1, .5), fontsize=6.8)
    ax.axis("equal")
    return f


def hbar(labels: list[str], values: list[float], title: str = "", pct: bool = True, color=None, w: float = 3.6,
         h: float | None = None, signed: bool = False):
    h = h or max(1.6, .26 * len(labels) + .7)
    f, ax = plt.subplots(figsize=(w, h))
    cols = [(HEX["GREEN"] if v >= 0 else HEX["RED"]) for v in values] if signed else (color or HEX["NAVY"])
    ax.barh(labels[::-1], values[::-1], color=cols[::-1] if signed else cols, height=.62)
    ax.set_title(title)
    ax.grid(axis="y", visible=False)
    if pct:
        pct_axis(ax, "x")
    for i, v in enumerate(values[::-1]):
        ax.text(v, i, (f" {v:.1%}" if pct else f" {v:,.2f}") if v >= 0 else (f"{v:.1%} " if pct else f"{v:,.2f} "),
                va="center", ha="left" if v >= 0 else "right", fontsize=6.5, color=HEX["SOFT"])
    ax.tick_params(axis="y", labelsize=6.8)
    return f
