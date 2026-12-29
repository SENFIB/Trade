"""Oscillators: RSI (Wilder), Stochastic, CCI, Williams %R, ROC."""

from __future__ import annotations

import pandas as pd


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    out = 100 - 100 / (1 + rs)
    out = out.fillna(100.0 * (avg_gain > 0).astype(float))
    return out.rename(f"rsi{period}")


def stochastic(df: pd.DataFrame, k: int = 14, d: int = 3) -> pd.DataFrame:
    lowest = df["low"].rolling(k, min_periods=k).min()
    highest = df["high"].rolling(k, min_periods=k).max()
    rng = (highest - lowest).replace(0, float("nan"))
    pct_k = 100 * (df["close"] - lowest) / rng
    pct_d = pct_k.rolling(d, min_periods=d).mean()
    return pd.DataFrame({"stoch_k": pct_k, "stoch_d": pct_d}, index=df.index)


def cci(df: pd.DataFrame, period: int = 20) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3
    ma = tp.rolling(period, min_periods=period).mean()
    md = (tp - ma).abs().rolling(period, min_periods=period).mean()
    return (tp - ma) / (0.015 * md.replace(0, float("nan"))).rename(f"cci{period}")


def williams_r(df: pd.DataFrame, period: int = 14) -> pd.Series:
    highest = df["high"].rolling(period, min_periods=period).max()
    lowest = df["low"].rolling(period, min_periods=period).min()
    rng = (highest - lowest).replace(0, float("nan"))
    return (-100 * (highest - df["close"]) / rng).rename(f"williams{period}")


def roc(close: pd.Series, period: int = 12) -> pd.Series:
    return (100 * (close - close.shift(period)) / close.shift(period)).rename(f"roc{period}")
