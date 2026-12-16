"""Official macro data for Stage 02.

- RBI policy rates, reserve ratios and reference exchange rates: scraped live from the "Current Rates"
  panel on the RBI home page (https://www.rbi.org.in), cached 6 hours.
- Long history (annual CPI inflation, real GDP growth, current-account balance): World Bank Open Data
  API, which republishes MoSPI / RBI figures; cached 7 days.
- Latest monthly / quarterly releases (CPI, GDP, 10-year G-sec): `config/macro.yaml` → `official`,
  with the release, date and source link, because MoSPI publishes them as press notes, not a feed.

Every getter falls back to the last saved copy and then to the offline snapshot, and never raises.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

import pandas as pd

from core import state
from core.config import cache_dir, demo_dir

log = logging.getLogger(__name__)

RBI_URL = "https://www.rbi.org.in/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36"}
WB = {"cpi": ("FP.CPI.TOTL.ZG", "CPI inflation (%)"), "gdp": ("NY.GDP.MKTP.KD.ZG", "Real GDP growth (%)"),
      "cab": ("BN.CAB.XOKA.GD.ZS", "Current-account balance (% of GDP)")}
RBI_FIELDS = {"repo": "Policy Repo Rate", "sdf": "Standing Deposit Facility Rate",
              "msf": "Marginal Standing Facility Rate", "bank_rate": "Bank Rate", "reverse_repo": "Fixed Reverse Repo Rate",
              "crr": "CRR", "slr": "SLR"}


def _file(name: str, demo: bool = False):
    d = (demo_dir() if demo else cache_dir()) / "macro"
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def _load(name: str, max_age: timedelta | None):
    for demo in ([True] if state.demo_mode() else [False, True]):
        f = _file(name, demo)
        if f.exists():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            age = datetime.now() - datetime.fromisoformat(d.get("fetched_at", "2000-01-01T00:00:00"))
            if max_age is None or demo or age < max_age:
                d["_stale"] = max_age is not None and not demo and age >= max_age
                return d
    return None


def _save(name: str, d: dict, demo: bool = False) -> None:
    try:
        _file(name, demo).write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


# ── RBI current rates ────────────────────────────────────────────────────────

def parse_rbi(html: str) -> dict:
    text = re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " ")
    text = " ".join(text.split())
    out: dict = {"rates": {}, "ref": {}}
    for k, label in RBI_FIELDS.items():
        m = re.search(re.escape(label) + r"\s*:\s*([\d.]+)\s*%", text)
        if m:
            out["rates"][k] = float(m.group(1)) / 100
    for m in re.finditer(r"INR\s*/\s*(\d+)\s*([A-Z]{3})\*?\s*:\s*([\d.]+)", text):
        units, ccy, val = int(m.group(1)), m.group(2), float(m.group(3))
        out["ref"][ccy] = val / units
    m = re.search(r"As at\s+([^)]*?)\)", text)
    out["ref_as_of"] = m.group(1).strip() if m else ""
    return out


def rbi_current(force: bool = False) -> dict:
    if not force:
        d = _load("rbi_current.json", timedelta(hours=6))
        if d and not d.get("_stale"):
            return d
    if not state.demo_mode():
        try:
            import requests

            r = requests.get(RBI_URL, headers=UA, timeout=20)
            r.raise_for_status()
            d = parse_rbi(r.text)
            if d["rates"].get("repo"):
                d.update(fetched_at=datetime.now().isoformat(timespec="seconds"), source="Reserve Bank of India",
                         url=RBI_URL)
                _save("rbi_current.json", d)
                return d
        except Exception as e:
            log.info("RBI rates fetch failed: %s", e)
    return _load("rbi_current.json", None) or {}


# ── World Bank annual history ────────────────────────────────────────────────

def worldbank(key: str, force: bool = False) -> pd.Series:
    code, label = WB[key]
    name = f"wb_{key}.json"
    d = None if force else _load(name, timedelta(days=7))
    if (d is None or d.get("_stale")) and not state.demo_mode():
        try:
            import requests

            url = f"https://api.worldbank.org/v2/country/IND/indicator/{code}?format=json&per_page=80"
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            rows = r.json()[1]
            data = {int(x["date"]): x["value"] for x in rows if x.get("value") is not None}
            d = {"data": data, "label": label, "fetched_at": datetime.now().isoformat(timespec="seconds"),
                 "source": "World Bank Open Data", "url": f"https://data.worldbank.org/indicator/{code}?locations=IN"}
            _save(name, d)
        except Exception as e:
            log.info("World Bank %s fetch failed: %s", key, e)
            d = d or _load(name, None)
    if not d:
        return pd.Series(dtype=float, name=label)
    s = pd.Series({int(k): float(v) for k, v in d["data"].items()}, name=label).sort_index()
    s.attrs.update(source=d.get("source"), url=d.get("url"), fetched_at=d.get("fetched_at"))
    return s


def snapshot_to_demo() -> None:
    """Copy the latest live macro files into the offline snapshot."""
    for name in ["rbi_current.json"] + [f"wb_{k}.json" for k in WB]:
        f = _file(name)
        if f.exists():
            _file(name, demo=True).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")


# ── commentary ───────────────────────────────────────────────────────────────

def commentary(repo: float | None, cpi: float | None, cpi_prev: float | None, gdp: float | None,
               gsec: float | None, band: tuple[float, float] = (0.02, 0.06), target: float = 0.04) -> list[tuple[str, str]]:
    """Plain-English reading of the official numbers → [(decision chip, sentence)]."""
    out = []
    if cpi is not None:
        trend = "" if cpi_prev is None else (" and rising" if cpi > cpi_prev + 1e-4 else " and easing" if cpi < cpi_prev - 1e-4 else "")
        if cpi > band[1]:
            out.append(("reduce", f"Inflation ({cpi:.2%}) is above the RBI's {band[0]:.0%}–{band[1]:.0%} tolerance band{trend}: "
                                  "the RBI is more likely to hold or raise rates — a headwind for banks, NBFCs, real estate "
                                  "and expensive growth stocks; supportive for the rupee."))
        elif cpi > target:
            out.append(("investigate", f"Inflation ({cpi:.2%}) is inside the band but above the {target:.0%} target{trend}."))
        else:
            out.append(("proceed", f"Inflation ({cpi:.2%}) is at or below the {target:.0%} target{trend}: room for rate cuts."))
    if repo is not None and cpi is not None:
        real = repo - cpi
        out.append(("investigate" if real < 0 else "proceed",
                    f"Real policy rate is {real:+.2%} (repo {repo:.2%} minus inflation). "
                    + ("Negative real rates mean policy is still loose versus inflation — pressure to tighten."
                       if real < 0 else "Positive real rates mean policy is restrictive enough to contain inflation.")))
    if gdp is not None:
        out.append(("proceed" if gdp >= 0.065 else "investigate" if gdp >= 0.05 else "reduce",
                    f"Real GDP is growing {gdp:.1%} a year — "
                    + ("strong; supports corporate earnings, especially banks, capital goods and consumption."
                       if gdp >= 0.065 else "moderate." if gdp >= 0.05 else "weak; earnings risk.")))
    if gsec is not None and repo is not None:
        spread = gsec - repo
        out.append(("investigate" if spread > 0.012 else "proceed",
                    f"The 10-year G-sec yields {gsec:.2%}, {spread * 100:+.0f} bp over the repo rate"
                    + (" — a steep curve: bond markets expect higher rates or inflation ahead." if spread > 0.012
                       else " — a normal curve.")))
    return out
