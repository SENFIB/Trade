"""Trend indicators: SMA/EMA, MACD, ADX, Supertrend, Parabolic SAR."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .ind_volatility import atr as _atr


def sma(close: pd.Series, period: int) -> pd.Series:
    return close.rolling(period, min_periods=period).mean().rename(f"sma{period}")


def ema(close: pd.Series, period: int) -> pd.Series:
    return close.ewm(span=period, adjust=False, min_periods=period).mean().rename(f"ema{period}")


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    fast_e = close.ewm(span=fast, adjust=False).mean()
    slow_e = close.ewm(span=slow, adjust=False).mean()
    line = (fast_e - slow_e).rename("macd")
    sig = line.ewm(span=signal, adjust=False).mean().rename("macd_signal")
    hist = (line - sig).rename("macd_hist")
    return pd.concat([line, sig, hist], axis=1)


def adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Wilder's ADX with +DI / -DI."""
    high, low, close = df["high"], df["low"], df["close"]
    up = high.diff()
    dn = -low.diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = pd.concat(
        [(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()],
        axis=1,
    ).max(axis=1)
    atr_s = tr.ewm(alpha=1 / period, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr_s.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1 / period, adjust=False).mean() / atr_s.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_v = dx.ewm(alpha=1 / period, adjust=False).mean().rename("adx")
    return pd.concat(
        [adx_v, plus_di.rename("plus_di"), minus_di.rename("minus_di")], axis=1
    )


def supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    high, low, close = df["high"], df["low"], df["close"]
    atr_v = _atr(df, period)
    hl2 = (high + low) / 2
    upper = hl2 + multiplier * atr_v
    lower = hl2 - multiplier * atr_v
    direction = pd.Series(1, index=df.index, dtype=int)
    st = pd.Series(np.nan, index=df.index, dtype=float)
    for i in range(1, len(df)):
        prev_upper = upper.iloc[i - 1]
        prev_lower = lower.iloc[i - 1]
        prev_close = close.iloc[i - 1]
        # TradingView-compatible band logic: the band only resets when price
        # closed beyond it, otherwise it trails (never widens against the trend).
        cur_upper = upper.iloc[i] if prev_close > prev_upper else min(upper.iloc[i], prev_upper)
        cur_lower = lower.iloc[i] if prev_close < prev_lower else max(lower.iloc[i], prev_lower)
        upper.iloc[i] = cur_upper
        lower.iloc[i] = cur_lower
        prev_dir = direction.iloc[i - 1]
        if prev_dir == 1:
            direction.iloc[i] = -1 if close.iloc[i] < cur_lower else 1
        else:
            direction.iloc[i] = 1 if close.iloc[i] > cur_upper else -1
        st.iloc[i] = cur_lower if direction.iloc[i] == 1 else cur_upper
    return pd.DataFrame(
        {"supertrend": st, "st_direction": direction}, index=df.index
    )


def parabolic_sar(df: pd.DataFrame, step: float = 0.02, maximum: float = 0.2) -> pd.Series:
    high = df["high"].to_numpy()
    low = df["low"].to_numpy()
    n = len(df)
    sar = np.full(n, np.nan)
    if n < 2:
        return pd.Series(sar, index=df.index, name="sar")
    rising = True
    sar[0] = low[0]
    ep = high[0]
    af = step
    for i in range(1, n):
        prev = sar[i - 1]
        sar[i] = prev + af * (ep - prev)
        if rising:
            sar[i] = min(sar[i], low[i - 1], low[i] if i < n else low[i - 1])
            if low[i] < sar[i]:
                rising = False
                sar[i] = ep
                ep = low[i]
                af = step
            else:
                if high[i] > ep:
                    ep = high[i]
                    af = min(af + step, maximum)
        else:
            sar[i] = max(sar[i], high[i - 1], high[i] if i < n else high[i - 1])
            if high[i] > sar[i]:
                rising = True
                sar[i] = ep
                ep = high[i]
                af = step
            else:
                if low[i] < ep:
                    ep = low[i]
                    af = min(af + step, maximum)
    return pd.Series(sar, index=df.index, name="sar")
