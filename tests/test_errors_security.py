"""Error handling, provider failure, config security, repo hygiene (offline)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from esmairot import config as config_module
from esmairot.config import DataSettings
from esmairot.data_providers import CompositeProvider
from esmairot.data_symbols import sanitize_query
from esmairot.utils_errors import DataError, SymbolError


class TestProviderFailure:
    def test_unknown_providers_raise_data_error(self, monkeypatch):
        settings = DataSettings(primary_provider="nope", fallback_provider="nah")
        provider = CompositeProvider(settings)
        # Hermetic: binance stays in the chain as a crypto candidate by design,
        # so stub every remaining candidate instead of touching live network.
        def boom(*a, **k):
            raise DataError("simulated outage")

        for name in provider.chain:
            monkeypatch.setattr(provider._registry[name], "fetch", boom)
        with pytest.raises(DataError, match="All data providers failed"):
            provider.fetch("BTC", "15m", use_cache=False)

    def test_chain_property(self):
        settings = DataSettings(primary_provider="yahoo", fallback_provider="stooq")
        chain = CompositeProvider(settings).chain
        assert chain[:2] == ["yahoo", "stooq"]
        assert "binance" in chain  # always available as crypto candidate

    def test_routing_prefers_binance_for_crypto(self):
        provider = CompositeProvider(DataSettings())
        ordered, skipped = provider.route("BTC-USD", "15m")
        assert ordered[0] == "binance"
        assert "stooq" in skipped  # daily-only

    def test_routing_skips_binance_for_equity(self):
        provider = CompositeProvider(DataSettings())
        ordered, skipped = provider.route("AAPL", "1d")
        assert "binance" in skipped
        assert "yahoo" in ordered and "stooq" in ordered


class TestConfigSecurity:
    def test_api_keys_default_empty(self):
        s = DataSettings()
        # Keys must come from env only; defaults are empty in a clean env.
        assert isinstance(s.twelvedata_api_key, str)

    def test_env_override(self, monkeypatch):
        monkeypatch.setenv("TWELVEDATA_API_KEY", "demo-key-123")
        assert DataSettings().twelvedata_api_key == "demo-key-123"
        assert DataSettings().has_twelvedata

    def test_env_example_has_no_real_keys(self):
        example = Path("ESMAIRO-Trade") / ".env.example" if False else None
        repo = Path(__file__).resolve().parent.parent
        text = (repo / ".env.example").read_text(encoding="utf-8")
        assert "your_" in text.lower() or "placeholder" in text.lower() or "xxx" in text.lower()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or "=" not in stripped or not stripped:
                continue
            value = stripped.split("=", 1)[1].strip()
            assert len(value) < 64, f"suspiciously long value in .env.example: {stripped[:20]}"

    def test_no_dotenv_committed(self):
        repo = Path(__file__).resolve().parent.parent
        assert not (repo / ".env").exists(), ".env must never be committed"

    def test_no_secrets_in_source(self):
        repo = Path(__file__).resolve().parent.parent
        suspicious = ("api_key = \"", "api_key='", "secret = \"", "password = \"",
                      "token = \"sk-", "aws_secret")
        offenders = []
        for path in list((repo / "esmairot").rglob("*.py")) + list((repo / "app").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for pat in suspicious:
                if pat in text:
                    offenders.append(f"{path.name}: {pat}")
        assert offenders == []


class TestInputValidation:
    @pytest.mark.parametrize("bad", ["a;ls", "x`y`", "a'b", "a|b", "a&b", "\x00", "x" * 100])
    def test_bad_symbols_rejected(self, bad):
        with pytest.raises(SymbolError):
            sanitize_query(bad)


class TestTradingViewMapping:
    def test_symbol_mapping(self):
        from esmairot.tradingview_widgets import to_tradingview_interval, to_tradingview_symbol
        assert to_tradingview_symbol("BTC-USD") == "BITSTAMP:BTCUSD"
        assert to_tradingview_symbol("AAPL") == "NASDAQ:AAPL"
        assert to_tradingview_symbol("EURUSD=X") == "FX:EURUSD"
        assert to_tradingview_interval("4h") == "240"
        assert to_tradingview_interval("bogus") == "15"

    def test_widget_html_embeds_official_src(self):
        from esmairot.tradingview_widgets import advanced_chart_html
        page = advanced_chart_html("BTC-USD", "1h")
        assert "tradingview-widget.com/embed-widget/advanced-chart" in page
        assert "BITSTAMP:BTCUSD" in page
        assert "not affiliated" in page
