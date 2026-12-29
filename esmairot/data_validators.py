"""OHLCV validation: shape, sanity and freshness checks."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from .data_models import OHLCV_COLUMNS
from .utils_errors import DataError, InsufficientDataError, StaleDataError
from .utils_timeframes import TF_MINUTES, normalize_timeframe

MIN_BARS_DEFAULT = 60


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Flatten MultiIndex columns and lowercase names (yfinance compat)."""
    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = out.columns.get_level_values(0)
    out.columns = [str(c).strip().lower().replace("adj close", "adj_close") for c in out.columns]
    return out


def validate_ohlcv(
    df: pd.DataFrame,
    *,
    min_bars: int = MIN_BARS_DEFAULT,
    require_volume: bool = False,
) -> pd.DataFrame:
    """Validate and clean a raw OHLCV frame. Raises :class:`DataError`."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        raise InsufficientDataError("Empty dataset: no bars returned by the provider.")
    df = normalize_columns(df)

    missing = [c for c in ("open", "high", "low", "close") if c not in df.columns]
    if missing:
        raise DataError(f"Missing OHLC columns: {missing}")
    if "volume" not in df.columns:
        if require_volume:
            raise DataError("Missing 'volume' column.")
        df["volume"] = 0.0

    df = df.loc[:, ["open", "high", "low", "close", "volume"]].copy()
    for col in OHLCV_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"])
    # Negative / zero prices are never valid.
    df = df[(df[["open", "high", "low", "close"]] > 0).all(axis=1)]
    # Candle logic: high >= max(o,c) and low <= min(o,c). Tolerate tiny
    # float noise but drop structurally broken bars.
    ok_high = df["high"] + 1e-9 >= df[["open", "close"]].max(axis=1)
    ok_low = df["low"] - 1e-9 <= df[["open", "close"]].min(axis=1)
    df = df[ok_high & ok_low]
    df["volume"] = df["volume"].fillna(0.0).clip(lower=0.0)

    # Monotonic, duplicate-free datetime index.
    if not isinstance(df.index, pd.DatetimeIndex):
        try:
            df.index = pd.to_datetime(df.index)
        except Exception as exc:  # pragma: no cover - defensive
            raise DataError(f"Non-datetime index that cannot be parsed: {exc}") from exc
    df = df[~df.index.duplicated(keep="last")].sort_index()

    if len(df) < min_bars:
        raise InsufficientDataError(
            f"Only {len(df)} valid bars, at least {min_bars} are required for analysis."
        )
    return df


def check_freshness(
    df: pd.DataFrame,
    timeframe: str,
    *,
    now: datetime | None = None,
    max_lag_bars: float = 5.0,
) -> datetime:
    """Ensure the last bar is not too stale for *timeframe*.

    Returns the last bar timestamp. Raises :class:`StaleDataError` when the
    feed looks disconnected. Weekends are tolerated for daily bars (markets
    are closed): up to 4 days of lag is accepted on ``1d``.
    """
    timeframe = normalize_timeframe(timeframe)
    now = now or datetime.now(timezone.utc)
    last = df.index[-1]
    last_utc = last.to_pydatetime() if hasattr(last, "to_pydatetime") else last
    if getattr(last_utc, "tzinfo", None) is None:
        last_utc = last_utc.replace(tzinfo=timezone.utc)
    age_min = max(0.0, (now - last_utc).total_seconds() / 60.0)
    span = TF_MINUTES[timeframe]
    if timeframe == "1d":
        allowed = max(span * max_lag_bars, 4 * 24 * 60)  # weekend tolerance
    else:
        allowed = span * max_lag_bars
    if age_min > allowed:
        raise StaleDataError(
            f"Last bar is {age_min:.0f} min old on {timeframe} (allowed: {allowed:.0f} min). "
            "The feed may be disconnected; refusing to analyse stale data."
        )
    return df.index[-1]
