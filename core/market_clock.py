"""NSE market clock (IST): trading hours 09:15–15:30 on weekdays that are not exchange holidays.

Holidays live in data/nse_holidays.csv (column `date`, YYYY-MM-DD) so they can be updated
each year without touching code.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd

from core.config import ROOT, app_cfg

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    return datetime.now(IST)


def _hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


@lru_cache(maxsize=1)
def holidays() -> frozenset[date]:
    f = ROOT / app_cfg()["market"]["holidays_file"]
    try:
        df = pd.read_csv(f, comment="#")
        return frozenset(pd.to_datetime(df["date"]).dt.date)
    except Exception:
        return frozenset()


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays()


def is_market_open(at: datetime | None = None) -> bool:
    at = (at or now_ist()).astimezone(IST)
    m = app_cfg()["market"]
    return is_trading_day(at.date()) and _hhmm(m["open"]) <= at.time() <= _hhmm(m["close"])


def last_trading_day(at: datetime | None = None) -> date:
    """Most recent day whose session has at least started (today if open/closed after open)."""
    at = (at or now_ist()).astimezone(IST)
    d = at.date()
    if not (is_trading_day(d) and at.time() >= _hhmm(app_cfg()["market"]["open"])):
        d -= timedelta(days=1)
        while not is_trading_day(d):
            d -= timedelta(days=1)
    return d


def market_status_text(at: datetime | None = None) -> str:
    at = (at or now_ist()).astimezone(IST)
    if is_market_open(at):
        return "NSE open"
    return f"NSE closed · last session {last_trading_day(at):%a %d %b}"
