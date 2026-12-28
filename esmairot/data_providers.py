"""Market-data providers with provenance tracking and graceful fallback.

Official TradingView REST access to OHLC data does not exist as a public,
documented API, so ESMAIRO Trade fetches OHLCV from reputable free feeds
(Yahoo Finance, Stooq) and embeds TradingView's *official widgets* for
interactive charts (see :mod:`esmairot.tradingview_widgets`).

Provider chain: primary -> fallback -> local cache. Every fetch records its
attempt trail in :class:`DataMeta` so the UI can show exactly where the data
came from. No unofficial scraping or fragile endpoints are used.
"""

from __future__ import annotations

import io
import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .config import DataSettings
from .data_models import DataMeta, MarketData
from .data_net import RateLimiter, http_get_json, http_get_text
from .data_store import DiskCache
from .data_symbols import resolve_symbol, sanitize_query, to_stooq
from .data_validators import check_freshness, validate_ohlcv
from .utils_errors import DataError
from .utils_timeframes import normalize_timeframe, resample_ohlcv

log = logging.getLogger("esmairot.data")

#: Yahoo Finance (period, interval) per canonical timeframe.
YAHOO_WINDOWS = {
    "1m": ("7d", "1m"),
    "5m": ("60d", "5m"),
    "15m": ("60d", "15m"),
    "30m": ("60d", "30m"),
    "1h": ("730d", "60m"),
    "4h": ("730d", "60m"),
    "1d": ("5y", "1d"),
}


class BaseProvider(ABC):
    name: str = "base"

    @abstractmethod
    def fetch(self, query: str, timeframe: str, **kwargs) -> MarketData:
        """Fetch and validate OHLCV data for *query* / *timeframe*."""

    def supports(self, symbol: str, timeframe: str) -> bool:
        """Whether this provider can serve (*symbol*, *timeframe*)."""
        return True


class YahooProvider(BaseProvider):
    """Yahoo Finance via the ``yfinance`` package (free public feed).

    Coverage: all asset classes; intraday 1m (~7d) → 1h (~2y); daily 5y+.
    Free Yahoo quotes are DELAYED (~15 min on most exchanges) — always
    labelled as such, never as live.
    """

    name = "yahoo"

    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.limiter = RateLimiter(min_interval=1.0)

    def fetch(self, query: str, timeframe: str, **kwargs) -> MarketData:
        try:
            import yfinance as yf
        except ImportError as exc:
            raise DataError(
                "The 'yfinance' package is not installed; cannot use Yahoo provider."
            ) from exc
        timeframe = normalize_timeframe(timeframe)
        display = sanitize_query(query)
        symbol = resolve_symbol(display)
        period, interval = YAHOO_WINDOWS[timeframe]
        log.info("Yahoo fetch %s %s (%s/%s)", symbol, timeframe, period, interval)
        started = time.monotonic()
        self.limiter.wait(self.name)
        try:
            df = yf.download(
                symbol,
                period=period,
                interval=interval,
                progress=False,
                auto_adjust=False,
                timeout=self.timeout,
            )
        except Exception as exc:
            raise DataError(f"Yahoo download failed for {symbol}: {exc}") from exc
        if df is None or getattr(df, "empty", True):
            # One retry via Yahoo search (helps plain company names).
            alt = self._yahoo_search(display)
            if alt and alt != symbol:
                log.info("Yahoo search mapped %r -> %s", display, alt)
                symbol = alt
                try:
                    df = yf.download(
                        symbol, period=period, interval=interval,
                        progress=False, auto_adjust=False, timeout=self.timeout,
                    )
                except Exception as exc:
                    raise DataError(f"Yahoo download failed for {symbol}: {exc}") from exc
        if df is None or getattr(df, "empty", True):
            raise DataError(
                f"No data for {display!r} on Yahoo Finance "
                f"(tried {symbol}, {timeframe}). Check the symbol or try '1d'."
            )
        df = validate_ohlcv(df)
        if timeframe == "4h":
            df = resample_ohlcv(df, "4h")
            df = validate_ohlcv(df, min_bars=60)
        check_freshness(df, timeframe)
        fetched_at = datetime.now(timezone.utc)
        latency_ms = (time.monotonic() - started) * 1000
        meta = DataMeta(
            provider=self.name,
            symbol=symbol,
            display_symbol=display,
            timeframe=timeframe,
            fetched_at=fetched_at,
            last_bar_at=df.index[-1].to_pydatetime()
            if hasattr(df.index[-1], "to_pydatetime") else df.index[-1],
            bars=len(df),
            is_delayed=True,
            delay_note="Delayed Yahoo Finance free feed (~15 min on most venues).",
            attempts=[f"{self.name}:{symbol}"],
        )
        meta.extra["latency_ms"] = round(latency_ms, 1)
        return MarketData(df=df, meta=meta)

    def _yahoo_search(self, query: str) -> str | None:
        try:
            data, _ = http_get_json(
                "https://query2.finance.yahoo.com/v1/finance/search",
                {"q": query}, timeout=self.timeout, tries=2,
                limiter=self.limiter, limit_key=self.name,
            )
            quotes = (data.get("quotes") if isinstance(data, dict) else None) or []
            if quotes and quotes[0].get("symbol"):
                return str(quotes[0]["symbol"])
        except Exception as exc:  # best effort only
            log.debug("Yahoo search failed: %s", exc)
        return None


class StooqProvider(BaseProvider):
    """Stooq free CSV feed (daily bars; intraday not offered publicly).

    Used as an automatic fallback for ``1d`` when Yahoo is unreachable.
    End-of-day data — labelled as such, never as intraday/live.
    """

    name = "stooq"

    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self.limiter = RateLimiter(min_interval=1.5)

    def supports(self, symbol: str, timeframe: str) -> bool:  # noqa: D102
        if timeframe != "1d":
            return False
        try:
            to_stooq(symbol)
            return True
        except Exception:
            return False

    def fetch(self, query: str, timeframe: str, **kwargs) -> MarketData:
        timeframe = normalize_timeframe(timeframe)
        if timeframe != "1d":
            raise DataError("Stooq free CSV only supports daily ('1d') bars.")
        display = sanitize_query(query)
        symbol = resolve_symbol(display)
        stooq_key = to_stooq(symbol)
        url = "https://stooq.com/q/d/l/"
        params = {"s": stooq_key, "d1": "20000101", "d2": "21000101", "q": "d", "i": "d"}
        log.info("Stooq fetch %s (%s)", symbol, stooq_key)
        try:
            text, latency_ms = http_get_text(
                url, params, timeout=self.timeout, tries=3,
                limiter=self.limiter, limit_key=self.name,
            )
            first_line = (text.strip().splitlines() or [""])[0].lower()
            if "date" not in first_line or "close" not in first_line:
                # Stooq answers over-limit/unknown symbols with HTTP 200 +
                # a plain-text message instead of CSV.
                snippet = text.strip().replace("\n", " ")[:160]
                raise DataError(f"Stooq rejected the request ({stooq_key}): {snippet!r}")
            df = pd.read_csv(io.StringIO(text), parse_dates=["Date"], index_col="Date")
        except DataError:
            raise
        except Exception as exc:
            raise DataError(f"Stooq download failed for {symbol}: {exc}") from exc
        df = df.rename(columns={c: c.lower() for c in df.columns})
        df = validate_ohlcv(df)
        check_freshness(df, timeframe)
        fetched_at = datetime.now(timezone.utc)
        meta = DataMeta(
            provider=self.name,
            symbol=symbol,
            display_symbol=display,
            timeframe=timeframe,
            fetched_at=fetched_at,
            last_bar_at=df.index[-1].to_pydatetime()
            if hasattr(df.index[-1], "to_pydatetime") else df.index[-1],
            bars=len(df),
            is_delayed=True,
            delay_note="End-of-day daily bars (Stooq free feed).",
            attempts=[f"{self.name}:{stooq_key}"],
        )
        meta.extra["latency_ms"] = round(latency_ms, 1)
        return MarketData(df=df, meta=meta)


class CsvProvider(BaseProvider):
    """Local CSV files (offline backtests, vendored samples).

    Expected columns: datetime index or a ``date``/``datetime`` column plus
    open/high/low/close and optional volume.
    """

    name = "csv"

    def __init__(self, base_dir: str | Path):
        self.base_dir = Path(base_dir)

    def fetch(self, query: str, timeframe: str, **kwargs) -> MarketData:
        timeframe = normalize_timeframe(timeframe)
        # For local files the "query" is a file stem; still sanitize it to
        # block path traversal.
        display = sanitize_query(query)
        if "/" in display or "\\" in display or ".." in display:
            raise DataError(f"Invalid local dataset name: {display!r}")
        path = (self.base_dir / f"{display}.csv").resolve()
        if self.base_dir.resolve() not in path.parents and path.parent != self.base_dir.resolve():
            raise DataError("Path traversal blocked.")
        if not path.exists():
            raise DataError(f"Local dataset not found: {path.name}")
        df = pd.read_csv(path)
        date_col = next((c for c in ("datetime", "date", "time", "timestamp") if c in df.columns), None)
        if date_col is None:
            df.index = pd.to_datetime(df.iloc[:, 0])
            df = df.iloc[:, 1:]
        else:
            df.index = pd.to_datetime(df[date_col])
            df = df.drop(columns=[date_col])
        df = validate_ohlcv(df)
        fetched_at = datetime.now(timezone.utc)
        meta = DataMeta(
            provider=self.name,
            symbol=display.upper(),
            display_symbol=display,
            timeframe=timeframe,
            fetched_at=fetched_at,
            last_bar_at=df.index[-1].to_pydatetime()
            if hasattr(df.index[-1], "to_pydatetime") else df.index[-1],
            bars=len(df),
            is_delayed=True,
            delay_note="Local CSV dataset (offline).",
            attempts=[f"{self.name}:{path.name}"],
        )
        return MarketData(df=df, meta=meta)


class CompositeProvider(BaseProvider):
    """Smart-routed provider chain with disk caching and full attempt trail.

    Routing: providers that cannot serve (symbol, timeframe) are skipped
    transparently (recorded in the trail); for supported crypto, the fresher
    Binance feed is preferred automatically, otherwise the configured
    primary -> fallback order is kept.
    """

    name = "composite"

    def __init__(self, settings: DataSettings | None = None):
        self.settings = settings or DataSettings()
        self.cache = DiskCache(
            self.settings.cache_dir, ttl_seconds=self.settings.cache_ttl_seconds
        )
        from .data_binance import BinanceProvider

        self._registry: dict[str, BaseProvider] = {
            "yahoo": YahooProvider(timeout=self.settings.request_timeout),
            "stooq": StooqProvider(timeout=self.settings.request_timeout),
            "csv": CsvProvider(self.settings.cache_dir / "csv"),
            "binance": BinanceProvider(timeout=self.settings.request_timeout),
        }

    @property
    def chain(self) -> list[str]:
        chain = [self.settings.primary_provider]
        if self.settings.fallback_provider not in chain:
            chain.append(self.settings.fallback_provider)
        # Binance is always available as a crypto candidate; routing decides.
        if "binance" not in chain:
            chain.append("binance")
        return [c for c in chain if c in self._registry]

    def route(self, symbol: str, timeframe: str) -> tuple[list[str], list[str]]:
        """Order providers for (*symbol*, *timeframe*). Returns (ordered, skipped)."""
        ordered = [n for n in self.chain if self._registry[n].supports(symbol, timeframe)]
        skipped = [n for n in self.chain if n not in ordered]
        # Freshest free crypto feed first (Binance klines are near real-time).
        if "binance" in ordered:
            ordered.remove("binance")
            ordered.insert(0, "binance")
        return ordered, skipped

    def fetch(
        self, query: str, timeframe: str, *, use_cache: bool = True, **kwargs
    ) -> MarketData:
        timeframe = normalize_timeframe(timeframe)
        display = sanitize_query(query)
        attempts: list[str] = []
        if use_cache:
            cached = self.cache.get(display, timeframe)
            if cached is not None:
                df, meta = cached
                meta.attempts.append("cache:hit")
                return MarketData(df=df, meta=meta)
        try:
            symbol = resolve_symbol(display)
        except DataError:
            symbol = display.upper()
        ordered, skipped = self.route(symbol, timeframe)
        attempts += [f"{n}:skip" for n in skipped]
        errors: list[str] = []
        for name in ordered:
            provider = self._registry[name]
            try:
                data = provider.fetch(display, timeframe, **kwargs)
                data.meta.attempts = attempts + data.meta.attempts
                self.cache.put(display, timeframe, data.df, data.meta)
                return data
            except DataError as exc:
                attempts.append(f"{name}:fail")
                errors.append(f"{name}: {exc}")
                log.warning("Provider %s failed: %s", name, exc)
        raise DataError(
            "All data providers failed for "
            f"{display!r} ({timeframe}): " + " | ".join(errors)
        )
