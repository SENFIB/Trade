"""Binance feed, rate limiter, retry/backoff (mocked HTTP, offline)."""

from __future__ import annotations

import time

import pytest

from esmairot.data_binance import (SUPPORTED_BASES, BinanceProvider,
                                   to_binance_symbol)
from esmairot.data_net import RateLimiter, http_get_json
from esmairot.utils_errors import DataError


def fake_klines(n: int = 300, start_price: float = 60000.0,
                interval_ms: int = 15 * 60 * 1000) -> list:
    now_ms = int(time.time() * 1000)
    base = now_ms - n * interval_ms
    out = []
    px = start_price
    for i in range(n):
        o = px
        c = px * 1.0005
        h = max(o, c) * 1.0008
        low = min(o, c) * 0.9992
        out.append([base + i * interval_ms, f"{o:.2f}", f"{h:.2f}",
                    f"{low:.2f}", f"{c:.2f}", "12.5", base + (i + 1) * interval_ms])
        px = c
    return out


class TestBinanceMapping:
    def test_majors_mapped(self):
        assert to_binance_symbol("BTC-USD") == "BTCUSDT"
        assert to_binance_symbol("ETH-USD") == "ETHUSDT"
        assert to_binance_symbol("SOL-USD") == "SOLUSDT"

    def test_unsupported(self):
        assert to_binance_symbol("AAPL") is None
        assert to_binance_symbol("EURUSD=X") is None
        assert to_binance_symbol("WEIRDCOIN-USD") is None

    def test_supports(self):
        provider = BinanceProvider()
        assert provider.supports("BTC-USD", "15m")
        assert provider.supports("ETH-USD", "1d")
        assert not provider.supports("AAPL", "1d")
        assert not provider.supports("BTC-USD", "bogus")

    def test_supported_bases_sane(self):
        assert len(SUPPORTED_BASES) >= 20


class TestBinanceFetch:
    def test_fetch_parses_klines(self, monkeypatch):
        klines = fake_klines()
        monkeypatch.setattr("esmairot.data_binance.http_get_json",
                            lambda *a, **k: (klines, 123.4))
        data = BinanceProvider().fetch("BTC", "15m")
        assert data.meta.provider == "binance"
        assert data.meta.symbol == "BTC-USD"
        assert len(data.df) == len(klines) - 1  # forming kline dropped
        assert list(data.df.columns) == ["open", "high", "low", "close", "volume"]
        assert data.meta.is_delayed is False
        assert "real-time" in data.meta.delay_note
        assert data.meta.extra["latency_ms"] == 123.4
        assert data.meta.extra["pair"] == "BTCUSDT"

    def test_fetch_unsupported_raises(self):
        with pytest.raises(DataError):
            BinanceProvider().fetch("AAPL", "1d")

    def test_fetch_empty_raises(self, monkeypatch):
        monkeypatch.setattr("esmairot.data_binance.http_get_json",
                            lambda *a, **k: ([], 5.0))
        with pytest.raises(DataError):
            BinanceProvider().fetch("BTC", "15m")

    def test_fetch_http_error_wrapped(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("418")
        monkeypatch.setattr("esmairot.data_binance.http_get_json", boom)
        with pytest.raises(DataError, match="Binance klines failed"):
            BinanceProvider().fetch("BTC", "15m")


class TestRateLimiter:
    def test_first_call_no_wait(self):
        now = [1000.0]
        slept = []
        limiter = RateLimiter(min_interval=2.0, clock=lambda: now[0],
                              sleeper=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
        assert limiter.wait("k") == 0.0

    def test_second_call_waits(self):
        now = [1000.0]
        slept = []

        def sleep(s):
            slept.append(s)
            now[0] += s

        limiter = RateLimiter(min_interval=2.0, clock=lambda: now[0], sleeper=sleep)
        limiter.wait("k")
        now[0] += 0.5
        waited = limiter.wait("k")
        assert waited == pytest.approx(1.5)
        assert slept == [pytest.approx(1.5)]

    def test_keys_independent(self):
        now = [1000.0]
        limiter = RateLimiter(min_interval=5.0, clock=lambda: now[0],
                              sleeper=lambda s: None)
        limiter.wait("a")
        assert limiter.wait("b") == 0.0

    def test_zero_interval_never_waits(self):
        limiter = RateLimiter(min_interval=0)
        assert limiter.wait("k") == 0.0


class TestRetry:
    def test_retries_then_succeeds(self, monkeypatch):
        calls = []

        class Resp:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"ok": True}

        def fake_get(*a, **k):
            calls.append(1)
            if len(calls) < 3:
                raise ConnectionError("down")
            return Resp()

        monkeypatch.setattr("requests.get", fake_get)
        monkeypatch.setattr("esmairot.data_net.time.sleep", lambda s: None)
        payload, latency = http_get_json("https://example.invalid/x", tries=3)
        assert payload == {"ok": True}
        assert len(calls) == 3

    def test_retries_on_429(self, monkeypatch):
        calls = []

        class Resp429:
            status_code = 429

            def raise_for_status(self):  # pragma: no cover
                pass

            def json(self):  # pragma: no cover
                return {}

        class RespOk:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return [1]

        def fake_get(*a, **k):
            calls.append(1)
            return Resp429() if len(calls) == 1 else RespOk()

        monkeypatch.setattr("requests.get", fake_get)
        monkeypatch.setattr("esmairot.data_net.time.sleep", lambda s: None)
        payload, _ = http_get_json("https://example.invalid/x", tries=2)
        assert payload == [1]

    def test_gives_up_after_tries(self, monkeypatch):
        def fake_get(*a, **k):
            raise TimeoutError("slow")

        monkeypatch.setattr("requests.get", fake_get)
        monkeypatch.setattr("esmairot.data_net.time.sleep", lambda s: None)
        with pytest.raises(TimeoutError):
            http_get_json("https://example.invalid/x", tries=2)
