"""Shared fixtures: deterministic synthetic OHLCV series (no network)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from esmairot.data_models import DataMeta, MarketData


def make_ohlcv(n: int = 300, seed: int = 7, drift: float = 0.0008,
               vol: float = 0.008, start: float = 100.0,
               freq: str = "15min", mode: str = "geo") -> pd.DataFrame:
    """Synthetic OHLCV ending at *now* (fresh timestamps, no stale flags).

    mode="geo": geometric random walk (drift/vol as fractions).
    mode="arith": arithmetic walk with constant absolute momentum (drift/vol
    in price points) — keeps trend signals decisive at the series end.
    """
    import pandas as _pd

    rng = np.random.default_rng(seed)
    if mode == "arith":
        close = start + np.cumsum(rng.normal(drift, vol, n))
        close = np.maximum(close, 1.0)
        tick = abs(vol)
        spread = np.abs(rng.normal(0, tick / 2, n))
        body = rng.normal(0, tick / 3, n)
    else:
        rets = rng.normal(drift, vol, n)
        close = start * np.exp(np.cumsum(rets))
        spread = np.abs(rng.normal(0, vol / 2, n)) * close
        body = rng.normal(0, vol / 3, n) * close
    open_ = close - body
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    low = np.maximum(low, 0.01)
    volume = rng.integers(500, 2000, n).astype(float)
    idx = _pd.date_range(end=_pd.Timestamp.now(tz="UTC").floor(freq),
                         periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low,
                         "close": close, "volume": volume}, index=idx)


def make_meta(symbol: str = "TEST-USD", timeframe: str = "15m",
              df: pd.DataFrame | None = None) -> DataMeta:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    return DataMeta(
        provider="synthetic-test", symbol=symbol, display_symbol="TEST",
        timeframe=timeframe, fetched_at=now,
        last_bar_at=df.index[-1] if df is not None else now,
        bars=len(df) if df is not None else 0,
        is_delayed=True, delay_note="Synthetic fixture (tests only).",
    )


@pytest.fixture()
def uptrend_df() -> pd.DataFrame:
    return make_ohlcv(drift=0.30, vol=0.60, start=150.0, mode="arith")


@pytest.fixture()
def downtrend_df() -> pd.DataFrame:
    return make_ohlcv(drift=-0.30, vol=0.60, start=150.0, mode="arith")


@pytest.fixture()
def range_df() -> pd.DataFrame:
    return make_ohlcv(drift=0.0, vol=0.004)


@pytest.fixture()
def uptrend_data(uptrend_df) -> MarketData:
    return MarketData(df=uptrend_df, meta=make_meta(df=uptrend_df))


@pytest.fixture()
def downtrend_data(downtrend_df) -> MarketData:
    return MarketData(df=downtrend_df, meta=make_meta(df=downtrend_df))


@pytest.fixture()
def range_data(range_df) -> MarketData:
    return MarketData(df=range_df, meta=make_meta(df=range_df))
