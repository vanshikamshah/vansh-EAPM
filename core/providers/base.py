"""Common interface for all market-data providers (broker, yfinance, demo snapshot)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd


class ProviderError(Exception):
    """A provider could not serve the request (network, missing data, not connected…)."""


class TokenExpired(ProviderError):
    """The broker session token is missing or has expired — user must click Connect again."""


@dataclass
class Quote:
    symbol: str                 # NSE symbol, e.g. "RELIANCE"
    ltp: float                  # last traded price, INR
    prev_close: float | None    # previous session close, INR
    volume: float | None
    as_of: datetime             # time of the price (IST) or of the fetch if unknown
    source: str                 # "live" | "delayed" | "demo"

    @property
    def change_pct(self) -> float | None:
        if self.prev_close:
            return self.ltp / self.prev_close - 1
        return None


@dataclass
class PriceHistory:
    """Wide daily panels: index = date, columns = NSE symbols."""
    close: pd.DataFrame
    volume: pd.DataFrame = field(default_factory=pd.DataFrame)
    adjusted: bool = True       # True = dividend/split-adjusted (total-return) closes
    source: str = ""


class PriceProvider(ABC):
    kind: str = ""              # "live" | "delayed" | "demo"
    name: str = ""

    @abstractmethod
    def available(self) -> bool:
        """Cheap check: can this provider be tried right now?"""

    @abstractmethod
    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        """Latest prices. Missing symbols are simply absent from the result."""

    @abstractmethod
    def history(self, symbols: list[str], start: date, end: date) -> PriceHistory:
        """Daily closes and volumes between start and end (inclusive)."""
