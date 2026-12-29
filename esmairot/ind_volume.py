"""Volume indicators: OBV, VWAP, volume ratios, CMF, MFI."""

from __future__ import annotations

import numpy as np
import pandas as pd


def obv(df: pd.DataFrame) -> pd.Series:
    direction = np.sign(df["close"].diff()).fillna(0.0)
    return (direction * df["volume"]).cumsum().rename("obv")


def vwap(df: pd.DataFrame, window: int | None = None) -> pd.Series:
    """Session-anchored VWAP (or rolling window when *window* is given)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"]
    if window is None:
        cum_pv = pv.cumsum()
        cum_v = df["volume"].cumsum().replace(0, np.nan)
        return (cum_pv / cum_v).rename("vwap")
    return (
        pv.rolling(window, min_periods=window).sum()
        / df["volume"].rolling(window, min_periods=window).sum().replace(0, np.nan)
    ).rename("vwap")


def volume_ratio(df: pd.DataFrame, period: int = 20) -> pd.Series:
    avg = df["volume"].rolling(period, min_periods=period).mean().replace(0, np.nan)
    return (df["volume"] / avg).rename("volume_ratio")


def volume_zscore(df: pd.DataFrame, lookback: int = 50) -> pd.Series:
    mean = df["volume"].rolling(lookback, min_periods=min(10, lookback)).mean()
    std = df["volume"].rolling(lookback, min_periods=min(10, lookback)).std().replace(0, np.nan)
    return ((df["volume"] - mean) / std).rename("volume_z")


def cmf(df: pd.DataFrame, period: int = 20) -> pd.Series:
    mfm = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / (
        (df["high"] - df["low"]).replace(0, np.nan)
    )
    mfv = mfm * df["volume"]
    return (
        mfv.rolling(period, min_periods=period).sum()
        / df["volume"].rolling(period, min_periods=period).sum().replace(0, np.nan)
    ).rename("cmf")


def mfi(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3
    flow = tp * df["volume"]
    up = flow.where(tp > tp.shift(1), 0.0)
    dn = flow.where(tp < tp.shift(1), 0.0)
    up_sum = up.rolling(period, min_periods=period).sum()
    dn_sum = dn.rolling(period, min_periods=period).sum().replace(0, np.nan)
    return (100 - 100 / (1 + up_sum / dn_sum)).rename("mfi")
