"""Timeframe helpers shared by data, analysis and backtest layers."""

from __future__ import annotations

import pandas as pd

from .utils_errors import DataError

#: Canonical intraday + daily timeframes supported by the engine.
TIMEFRAMES = ("1m", "5m", "15m", "30m", "1h", "4h", "1d")

#: Pandas resample rules for derived timeframes.
RESAMPLE_RULES = {
    "1m": "1min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "60min",
    "4h": "4h",
    "1d": "1D",
}

#: Approximate bar span in minutes (used for staleness checks).
TF_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}

#: Sensible multi-timeframe triads: (trend_tf, base_tf, trigger_tf).
MTF_PRESETS = {
    "scalp": ("15m", "5m", "1m"),
    "intraday": ("1h", "15m", "5m"),
    "swing": ("1d", "4h", "1h"),
    "position": ("1d", "1d", "4h"),
}


def normalize_timeframe(tf: str) -> str:
    tf = (tf or "").strip().lower()
    aliases = {"60m": "1h", "240m": "4h", "1w": "1d", "d": "1d", "h": "1h"}
    tf = aliases.get(tf, tf)
    if tf not in TIMEFRAMES:
        raise DataError(f"Unsupported timeframe: {tf!r}. Supported: {list(TIMEFRAMES)}")
    return tf


def resample_ohlcv(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Resample OHLCV bars up to a higher timeframe (no look-ahead)."""
    timeframe = normalize_timeframe(timeframe)
    rule = RESAMPLE_RULES[timeframe]
    out = df.resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    return out.dropna(subset=["open", "high", "low", "close"])
