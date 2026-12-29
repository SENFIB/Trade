"""Volatility indicators: Bollinger Bands, ATR, Keltner, volatility stats."""

from __future__ import annotations

import numpy as np
import pandas as pd


def bollinger(close: pd.Series, period: int = 20, std: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(period, min_periods=period).mean()
    sd = close.rolling(period, min_periods=period).std()
    upper = mid + std * sd
    lower = mid - std * sd
    width = (upper - lower) / mid.replace(0, np.nan)
    pct_b = (close - lower) / (upper - lower).replace(0, np.nan)
    return pd.DataFrame(
        {"bb_mid": mid, "bb_upper": upper, "bb_lower": lower,
         "bb_width": width, "bb_pctb": pct_b},
        index=close.index,
    )


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat(
        [(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean().rename(f"atr{period}")


def keltner(df: pd.DataFrame, period: int = 20, mult: float = 2.0) -> pd.DataFrame:
    mid = df["close"].ewm(span=period, adjust=False).mean()
    a = atr(df, period)
    return pd.DataFrame(
        {"kc_mid": mid, "kc_upper": mid + mult * a, "kc_lower": mid - mult * a},
        index=df.index,
    )


def rolling_volatility(close: pd.Series, period: int = 20) -> pd.Series:
    """Annualized-ish realized volatility proxy (std of log returns)."""
    logret = np.log(close / close.shift(1))
    return logret.rolling(period, min_periods=period).std().rename("volatility")


def atr_zscore(df: pd.DataFrame, period: int = 14, lookback: int = 100) -> pd.Series:
    """How stretched is current ATR vs its own history (regime detector)."""
    a = atr(df, period)
    mean = a.rolling(lookback, min_periods=min(20, lookback)).mean()
    std = a.rolling(lookback, min_periods=min(20, lookback)).std().replace(0, np.nan)
    return ((a - mean) / std).rename("atr_z")
