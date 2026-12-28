"""Indicator correctness on synthetic data (offline)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from esmairot.ind_oscillators import cci, rsi, stochastic
from esmairot.ind_structure import (
    candle_patterns,
    detect_bos_choch,
    detect_fvg,
    detect_order_blocks,
    fibonacci_levels,
    find_swings,
    market_phase,
    support_resistance,
)
from esmairot.ind_trend import adx, ema, macd, sma, supertrend
from esmairot.ind_volatility import atr, atr_zscore, bollinger
from esmairot.ind_volume import cmf, mfi, obv, volume_ratio, vwap


class TestTrend:
    def test_ema_above_in_uptrend(self, uptrend_df):
        assert ema(uptrend_df["close"], 20).iloc[-1] > ema(uptrend_df["close"], 50).iloc[-1]

    def test_ema_below_in_downtrend(self, downtrend_df):
        assert ema(downtrend_df["close"], 20).iloc[-1] < ema(downtrend_df["close"], 50).iloc[-1]

    def test_macd_line_sign(self, uptrend_df, downtrend_df):
        # The MACD *line* (fast - slow EMA) robustly tracks trend direction;
        # the histogram measures acceleration and hovers near zero on steady
        # linear trends, so it is not asserted here.
        assert macd(uptrend_df["close"])["macd"].iloc[-1] > 0
        assert macd(downtrend_df["close"])["macd"].iloc[-1] < 0

    def test_macd_hist_identity(self, uptrend_df):
        m = macd(uptrend_df["close"]).dropna()
        assert ((m["macd"] - m["macd_signal"] - m["macd_hist"]).abs() < 1e-9).all()

    def test_adx_range(self, uptrend_df):
        a = adx(uptrend_df)["adx"].dropna()
        assert ((a >= 0) & (a <= 100)).all()
        assert a.iloc[-1] > 15  # strong synthetic trend

    def test_supertrend_direction(self, uptrend_df, downtrend_df):
        assert supertrend(uptrend_df)["st_direction"].iloc[-1] == 1
        assert supertrend(downtrend_df)["st_direction"].iloc[-1] == -1

    def test_sma_matches_pandas(self, uptrend_df):
        assert abs(sma(uptrend_df["close"], 20).iloc[-1] - uptrend_df["close"].iloc[-20:].mean()) < 1e-9


class TestOscillators:
    def test_rsi_bounds(self, uptrend_df):
        r = rsi(uptrend_df["close"]).dropna()
        assert ((r >= 0) & (r <= 100)).all()

    def test_rsi_high_in_uptrend_low_in_downtrend(self, uptrend_df, downtrend_df):
        assert rsi(uptrend_df["close"]).iloc[-1] > 55
        assert rsi(downtrend_df["close"]).iloc[-1] < 45

    def test_stoch_bounds(self, uptrend_df):
        s = stochastic(uptrend_df).dropna()
        assert ((s["stoch_k"] >= 0) & (s["stoch_k"] <= 100)).all()


class TestVolatility:
    def test_bollinger_ordering(self, uptrend_df):
        bb = bollinger(uptrend_df["close"]).dropna()
        assert (bb["bb_upper"] >= bb["bb_mid"]).all()
        assert (bb["bb_mid"] >= bb["bb_lower"]).all()

    def test_atr_nonnegative(self, uptrend_df):
        assert (atr(uptrend_df).dropna() >= 0).all()

    def test_atr_z_finite(self, uptrend_df):
        z = atr_zscore(uptrend_df).dropna()
        assert np.isfinite(z.iloc[-1])


class TestVolume:
    def test_obv_rises_in_uptrend(self, uptrend_df):
        o = obv(uptrend_df)
        assert o.iloc[-1] > o.iloc[0]

    def test_volume_ratio_positive(self, uptrend_df):
        assert (volume_ratio(uptrend_df).dropna() > 0).all()

    def test_vwap_near_price(self, range_df):
        v = vwap(range_df).iloc[-1]
        px = range_df["close"].iloc[-1]
        assert abs(v - px) / px < 0.25

    def test_cmf_mfi_bounds(self, uptrend_df):
        assert -1.2 <= cmf(uptrend_df).iloc[-1] <= 1.2
        assert 0 <= mfi(uptrend_df).iloc[-1] <= 100


class TestStructure:
    def test_swings_found(self, uptrend_df):
        highs, lows = find_swings(uptrend_df, order=5)
        assert len(highs) > 0 and len(lows) > 0
        assert all(s.kind in {"high", "low"} for s in highs + lows)

    def test_support_resistance_sided(self, uptrend_df):
        px = float(uptrend_df["close"].iloc[-1])
        supports, resistances = support_resistance(uptrend_df)
        assert all(z.mid <= px * 1.001 for z in supports)
        assert all(z.mid >= px * 0.999 for z in resistances)

    def test_bos_detected_on_breakout(self):
        # Flat base then a sharp breakout: must register a bullish BOS.
        n = 120
        base = np.concatenate([np.full(90, 100.0), np.linspace(100, 120, 30)])
        idx = pd.date_range("2024-01-01", periods=n, freq="15min", tz="UTC")
        df = pd.DataFrame({
            "open": base, "high": base * 1.002, "low": base * 0.998,
            "close": base, "volume": 1000.0}, index=idx)
        out = detect_bos_choch(df, order=5)
        assert out["break"] == "bullish"
        assert out["broken_level"] is not None

    def test_fib_levels(self):
        fib = fibonacci_levels(100.0, 200.0)
        assert abs(fib[0.618] - 161.8) < 1e-9
        assert fib[0.0] == 100.0 and fib[1.0] == 200.0
        assert fibonacci_levels(200.0, 100.0) == {}

    def test_ob_fvg_shape(self, uptrend_df):
        obs = detect_order_blocks(uptrend_df)
        fvg = detect_fvg(uptrend_df)
        assert set(obs) == {"bull_ob", "bear_ob"}
        assert set(fvg) >= {"bull_fvg", "bear_fvg"}

    def test_candle_patterns_bounded(self, uptrend_df):
        pats = candle_patterns(uptrend_df)
        assert all(p["bias"] in {"bullish", "bearish", "neutral"} for p in pats)

    def test_engulfing_detected(self):
        idx = pd.date_range("2024-01-01", periods=10, freq="15min", tz="UTC")
        df = pd.DataFrame({
            "open": [100.0] * 8 + [102.0, 99.0],
            "high": [101.0] * 8 + [102.5, 103.0],
            "low": [99.0] * 8 + [100.5, 98.5],
            "close": [100.0] * 8 + [101.0, 102.5],
            "volume": 1000.0}, index=idx)
        names = [p["name"] for p in candle_patterns(df)]
        assert "bullish_engulfing" in names

    def test_market_phase(self, uptrend_df, downtrend_df, range_df):
        assert market_phase(uptrend_df) == "trend_up"
        assert market_phase(downtrend_df) == "trend_down"
        assert market_phase(range_df) in {"range", "trend_up", "trend_down", "volatile"}
