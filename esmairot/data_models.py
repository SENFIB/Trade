"""Market-data models: OHLCV frame + provenance metadata.

Every dataset returned by a provider is accompanied by a :class:`DataMeta`
record so the UI and reports can always show *source, fetch time and validity*
— live data is never claimed without provenance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import pandas as pd

OHLCV_COLUMNS = ("open", "high", "low", "close", "volume")


@dataclass
class DataMeta:
    provider: str                    # e.g. "yahoo", "stooq", "csv"
    symbol: str                      # resolved market symbol, e.g. "BTC-USD"
    display_symbol: str              # what the user typed, e.g. "BTC"
    timeframe: str                   # canonical timeframe, e.g. "15m"
    fetched_at: datetime             # UTC fetch time
    last_bar_at: datetime | None     # timestamp of the newest bar (UTC, tz-naive ok)
    bars: int                        # number of validated bars
    is_delayed: bool = True          # free feeds are delayed / indicative
    delay_note: str = "Delayed / indicative data from a free public feed."
    attempts: list[str] = field(default_factory=list)  # provider fallback trail
    warnings: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def age_seconds(self, now: datetime | None = None) -> float | None:
        if self.last_bar_at is None:
            return None
        now = now or datetime.now(timezone.utc)
        last = self.last_bar_at
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        return max(0.0, (now - last).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "symbol": self.symbol,
            "display_symbol": self.display_symbol,
            "timeframe": self.timeframe,
            "fetched_at": self.fetched_at.isoformat(),
            "last_bar_at": self.last_bar_at.isoformat() if self.last_bar_at else None,
            "bars": self.bars,
            "is_delayed": self.is_delayed,
            "delay_note": self.delay_note,
            "attempts": list(self.attempts),
            "warnings": list(self.warnings),
        }


@dataclass
class MarketData:
    """Validated OHLCV dataframe bundled with its provenance metadata."""

    df: pd.DataFrame
    meta: DataMeta

    @property
    def close(self) -> pd.Series:
        return self.df["close"]

    @property
    def last_price(self) -> float:
        return float(self.df["close"].iloc[-1])

    def tail(self, n: int) -> "MarketData":
        return MarketData(df=self.df.tail(n).copy(), meta=self.meta)
