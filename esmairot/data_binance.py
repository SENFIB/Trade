"""Binance public klines provider (crypto, free, no API key).

Endpoint: ``GET https://api.binance.com/api/v3/klines`` — Binance's free
public market-data API (no authentication). Spot klines are near real-time
(typically seconds old), 24/7. This is the freshest free crypto feed in the
default chain; non-crypto symbols automatically fall through to Yahoo/Stooq.

Honesty note: availability depends on Binance's public API status and local
network restrictions. Failures fall back to the next provider in the chain.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from .data_models import DataMeta, MarketData
from .data_net import RateLimiter, http_get_json
from .data_providers import BaseProvider
from .data_symbols import resolve_symbol, sanitize_query
from .data_validators import check_freshness, validate_ohlcv
from .utils_errors import DataError
from .utils_timeframes import normalize_timeframe

log = logging.getLogger("esmairot.data")

#: Public kline hosts tried in order. api.binance.com geo-blocks some regions
#: (HTTP 451); api.binance.us serves US users with the same response format.
API_HOSTS = ("https://api.binance.com", "https://api.binance.us")
API_PATH = "/api/v3/klines"

TF_TO_BINANCE = {
    "1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m",
    "1h": "1h", "4h": "4h", "1d": "1d",
}

#: Major USDT spot pairs (suffix USDT). Exotics fall back to Yahoo.
SUPPORTED_BASES = frozenset({
    "BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "TRX", "AVAX", "LINK",
    "DOT", "TON", "LTC", "BCH", "NEAR", "UNI", "ATOM", "APT", "ARB", "OP",
    "INJ", "SUI", "SEI", "PEPE", "SHIB", "FET", "RNDR", "FIL", "AAVE", "MKR",
    "GRT", "SAND", "MANA", "AXS", "LDO", "CRV", "SNX", "COMP", "ALGO", "VET",
    "ICP", "KAS", "TIA", "JUP", "WIF", "BONK", "FLOKI", "NOT", "DOGS",
})


def to_binance_symbol(canonical: str) -> str | None:
    """Map canonical symbol to a Binance USDT pair, or None if unsupported."""
    s = (canonical or "").strip().upper()
    if not s.endswith("-USD"):
        return None
    base = s[:-4]
    if base not in SUPPORTED_BASES:
        return None
    return f"{base}USDT"


class BinanceProvider(BaseProvider):
    """Binance spot klines: 1000 latest bars per timeframe, no key needed."""

    name = "binance"

    def __init__(self, timeout: int = 15, min_interval: float = 1.0):
        self.timeout = timeout
        self.limiter = RateLimiter(min_interval=min_interval)

    def supports(self, symbol: str, timeframe: str) -> bool:  # noqa: D102
        try:
            timeframe = normalize_timeframe(timeframe)
        except DataError:
            return False
        return timeframe in TF_TO_BINANCE and to_binance_symbol(symbol) is not None

    def fetch(self, query: str, timeframe: str, **kwargs) -> MarketData:
        timeframe = normalize_timeframe(timeframe)
        display = sanitize_query(query)
        symbol = resolve_symbol(display)
        pair = to_binance_symbol(symbol)
        if pair is None or timeframe not in TF_TO_BINANCE:
            raise DataError(f"Binance has no free klines for {display!r} ({timeframe}).")
        interval = TF_TO_BINANCE[timeframe]
        log.info("Binance fetch %s %s", pair, interval)
        payload: object = []
        latency_ms = 0.0
        used_host = ""
        host_errors: list[str] = []
        for host in API_HOSTS:
            try:
                payload, latency_ms = http_get_json(
                    host + API_PATH,
                    {"symbol": pair, "interval": interval, "limit": 1000},
                    timeout=self.timeout, tries=2,
                    limiter=self.limiter, limit_key=self.name,
                )
                if isinstance(payload, list) and payload:
                    used_host = host
                    break
                host_errors.append(f"{host}: empty response")
                payload = []
            except Exception as exc:
                host_errors.append(f"{host}: {exc}")
                continue
        if not used_host:
            raise DataError(f"Binance klines failed for {pair}: " + " | ".join(host_errors))
        try:
            rows = [
                {"datetime": pd.to_datetime(k[0], unit="ms", utc=True),
                 "open": float(k[1]), "high": float(k[2]), "low": float(k[3]),
                 "close": float(k[4]), "volume": float(k[5])}
                for k in payload
            ]
        except (IndexError, TypeError, ValueError) as exc:
            raise DataError(f"Binance kline parse error for {pair}: {exc}") from exc
        df = pd.DataFrame(rows).set_index("datetime").sort_index()
        df = df[~df.index.duplicated(keep="last")]
        # Drop the still-forming current kline for honesty (it mutates).
        df = df.iloc[:-1]
        df = validate_ohlcv(df)
        check_freshness(df, timeframe)
        fetched_at = datetime.now(timezone.utc)
        last = df.index[-1]
        meta = DataMeta(
            provider=self.name,
            symbol=symbol,
            display_symbol=display,
            timeframe=timeframe,
            fetched_at=fetched_at,
            last_bar_at=last.to_pydatetime() if hasattr(last, "to_pydatetime") else last,
            bars=len(df),
            is_delayed=False,
            delay_note="Near real-time Binance spot klines (public API, typically seconds old).",
            attempts=[f"{self.name}:{pair}/{interval}"],
        )
        meta.extra["latency_ms"] = round(latency_ms, 1)
        meta.extra["pair"] = pair
        meta.extra["host"] = used_host
        return MarketData(df=df, meta=meta)
