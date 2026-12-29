"""Data validation, freshness, symbols, cache (offline)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from esmairot.data_models import DataMeta
from esmairot.data_providers import CsvProvider
from esmairot.data_store import DiskCache
from esmairot.data_symbols import guess_market, resolve_symbol, sanitize_query, to_stooq
from esmairot.data_validators import check_freshness, validate_ohlcv
from esmairot.utils_errors import DataError, InsufficientDataError, StaleDataError, SymbolError
from tests.conftest import make_meta, make_ohlcv


class TestValidateOhlcv:
    def test_valid_frame_passes(self):
        df = validate_ohlcv(make_ohlcv())
        assert list(df.columns) == ["open", "high", "low", "close", "volume"]
        assert len(df) == 300

    def test_empty_raises(self):
        with pytest.raises(InsufficientDataError):
            validate_ohlcv(pd.DataFrame())

    def test_too_few_bars_raises(self):
        with pytest.raises(InsufficientDataError):
            validate_ohlcv(make_ohlcv(n=10))

    def test_missing_columns_raise(self):
        with pytest.raises(DataError):
            validate_ohlcv(pd.DataFrame({"a": [1.0] * 100}))

    def test_broken_candles_dropped(self):
        df = make_ohlcv()
        df.iloc[5, df.columns.get_loc("high")] = 0.01  # high below open/close
        out = validate_ohlcv(df, min_bars=10)
        assert len(out) == len(df) - 1

    def test_negative_prices_dropped(self):
        df = make_ohlcv()
        df.iloc[3, df.columns.get_loc("close")] = -5
        out = validate_ohlcv(df, min_bars=10)
        assert (out[["open", "high", "low", "close"]] > 0).all().all()

    def test_multiindex_columns_flattened(self):
        df = make_ohlcv()
        df.columns = pd.MultiIndex.from_product([df.columns, ["X"]])
        out = validate_ohlcv(df)
        assert "close" in out.columns

    def test_missing_volume_filled(self):
        df = make_ohlcv().drop(columns=["volume"])
        out = validate_ohlcv(df)
        assert (out["volume"] == 0).all()

    def test_duplicate_index_deduped(self):
        df = make_ohlcv(n=100)
        df = pd.concat([df, df.iloc[[50]]])
        out = validate_ohlcv(df, min_bars=10)
        assert out.index.is_unique


class TestFreshness:
    def test_fresh_ok(self):
        now = datetime.now(timezone.utc)
        idx = pd.date_range(now - timedelta(minutes=30), periods=100, freq="15min", tz="UTC")
        df = make_ohlcv(n=100)
        df.index = idx
        check_freshness(df, "15m", now=now)

    def test_stale_raises(self):
        now = datetime.now(timezone.utc)
        idx = pd.date_range(now - timedelta(days=30), periods=100, freq="15min", tz="UTC")
        df = make_ohlcv(n=100)
        df.index = idx
        with pytest.raises(StaleDataError):
            check_freshness(df, "15m", now=now)

    def test_daily_weekend_tolerated(self):
        now = datetime(2024, 6, 3, 12, tzinfo=timezone.utc)  # a Monday
        idx = pd.date_range(now - timedelta(days=3), periods=100, freq="D", tz="UTC")
        df = make_ohlcv(n=100)
        df.index = idx
        check_freshness(df, "1d", now=now)


class TestSymbols:
    def test_quick_map(self):
        assert resolve_symbol("BTC") == "BTC-USD"
        assert resolve_symbol("طلا") == "GC=F"

    def test_pair_syntax(self):
        assert resolve_symbol("BTC/USDT") == "BTC-USD"
        assert resolve_symbol("EUR/USD") == "EURUSD=X"

    def test_plain_ticker_uppercased(self):
        assert resolve_symbol("aapl") == "AAPL"

    def test_injection_rejected(self):
        for bad in ["AAPL; rm", "x$(y)", "a'b", "a\"b", "`x`", "a|b", "", "   "]:
            with pytest.raises(SymbolError):
                sanitize_query(bad)

    def test_guess_market(self):
        assert guess_market("BTC-USD") == "crypto"
        assert guess_market("EURUSD=X") == "forex"
        assert guess_market("GC=F") == "futures"
        assert guess_market("^GSPC") == "index"
        assert guess_market("AAPL") == "equity"

    def test_stooq_mapping(self):
        assert to_stooq("BTC-USD") == "btcusd"
        assert to_stooq("AAPL") == "aapl.us"
        with pytest.raises(SymbolError):
            to_stooq("WEIRD^=X")


class TestCache:
    def test_put_get_roundtrip(self, tmp_path):
        cache = DiskCache(tmp_path, ttl_seconds=60)
        df = make_ohlcv(n=100)
        cache.put("BTC", "15m", df, make_meta(df=df))
        got = cache.get("BTC", "15m")
        assert got is not None
        assert len(got[0]) == 100

    def test_expired_is_miss(self, tmp_path):
        cache = DiskCache(tmp_path, ttl_seconds=0)
        df = make_ohlcv(n=100)
        cache.put("BTC", "15m", df, make_meta(df=df))
        assert cache.get("BTC", "15m") is None


class TestCsvProvider:
    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(DataError):
            CsvProvider(tmp_path).fetch("nope", "1d")

    def test_path_traversal_blocked(self, tmp_path):
        with pytest.raises(DataError):
            CsvProvider(tmp_path).fetch("../secret", "1d")

    def test_roundtrip(self, tmp_path):
        df = make_ohlcv(n=120)
        df.to_csv(tmp_path / "SAMPLE.csv", index_label="datetime")
        data = CsvProvider(tmp_path).fetch("SAMPLE", "1d")
        assert data.meta.provider == "csv"
        assert len(data.df) == 120
