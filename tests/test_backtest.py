"""Backtester: execution model, no-lookahead, splits, benchmark (offline)."""

from __future__ import annotations

import pandas as pd
import pytest

from esmairot.strategy_backtest import BacktestConfig, Backtester
from esmairot.strategy_library import create_strategy, list_strategies
from esmairot.utils_errors import BacktestError
from tests.conftest import make_ohlcv


@pytest.fixture()
def df() -> pd.DataFrame:
    return make_ohlcv(n=400, seed=11, drift=0.0012, vol=0.008)


class TestBacktester:
    def test_ema_cross_runs(self, df):
        bt = Backtester(BacktestConfig(train_fraction=0.7))
        res = bt.run(create_strategy("ema_cross"), df)
        assert res.strategy_id == "ema_cross"
        assert res.full["trades"] >= 1
        assert len(res.equity_curve) >= len(df)
        assert res.split["split_idx"] == int(400 * 0.7)
        assert res.test  # test metrics present
        assert res.benchmark["name"] == "buy_and_hold"
        assert "excess_vs_benchmark_pct" in res.full

    def test_next_open_execution_no_lookahead(self):
        # Step-price series: flat 100, then jumps to 110 at bar 60 and stays.
        # A breakout strategy must fill at/after the jump bar's NEXT open,
        # never at the pre-jump price.
        n = 120
        px = [100.0] * 60 + [110.0] * 60
        idx = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
        df = pd.DataFrame({"open": px, "high": [p * 1.001 for p in px],
                           "low": [p * 0.999 for p in px], "close": px,
                           "volume": 1000.0}, index=idx)
        bt = Backtester(BacktestConfig(train_fraction=1.0, slippage_bps=0.0,
                                       commission_bps=0.0, position_pct=100.0))
        res = bt.run(create_strategy("donchian_breakout", {"channel": 10}), df)
        assert res.trades, "breakout should trigger at least one trade"
        first = res.trades[0]
        assert first["filled_entry"] >= 110.0 - 1e-9  # next-open fill, no peeking

    def test_short_disabled_by_default(self, df):
        bt = Backtester(BacktestConfig(allow_short=False))
        res = bt.run(create_strategy("macd_trend", {"allow_short": True}), df)
        assert all(t["side"] == "long" for t in res.trades)

    def test_insufficient_bars(self):
        with pytest.raises(BacktestError):
            Backtester().run(create_strategy("ema_cross"), make_ohlcv(n=30))

    def test_thin_sample_warns(self, df):
        bt = Backtester()
        res = bt.run(create_strategy("rsi_mean_reversion"), df)
        if res.full["trades"] < 30:
            assert any("thin" in w for w in res.warnings)

    def test_all_library_strategies_run(self, df):
        bt = Backtester(BacktestConfig(train_fraction=1.0))
        for spec in list_strategies():
            res = bt.run(create_strategy(spec["strategy_id"]), df)
            assert res.full["trades"] >= 0
            assert res.equity_curve

    def test_train_test_split_accounting(self, df):
        bt = Backtester(BacktestConfig(train_fraction=0.5))
        res = bt.run(create_strategy("ema_cross"), df)
        total = res.train.get("trades", 0) + res.test.get("trades", 0)
        assert total == res.full["trades"]

    def test_invalid_config(self):
        with pytest.raises(BacktestError):
            Backtester(BacktestConfig(position_pct=0))
        with pytest.raises(BacktestError):
            Backtester(BacktestConfig(train_fraction=0.2))
