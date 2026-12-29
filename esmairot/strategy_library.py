"""Built-in versioned strategies (each usable in Strategy Lab & backtests)."""

from __future__ import annotations

import pandas as pd

from .ind_oscillators import rsi
from .ind_structure import find_swings
from .ind_trend import adx, ema, macd
from .ind_volatility import atr, bollinger
from .strategy_base import Strategy, register


@register
class EmaCrossStrategy(Strategy):
    strategy_id = "ema_cross"
    version = "1.0.0"
    description = "Go long when EMA(fast) > EMA(slow), short/flat otherwise."
    default_params = {"fast": 20, "slow": 50, "allow_short": False,
                      "stop_pct": 0.03, "target_pct": 0.06}

    def validate_params(self) -> None:
        if self.params["fast"] >= self.params["slow"]:
            raise ValueError("fast must be < slow")

    def generate(self, df: pd.DataFrame) -> pd.Series:
        fast = ema(df["close"], int(self.params["fast"]))
        slow = ema(df["close"], int(self.params["slow"]))
        long = fast > slow
        if self.params.get("allow_short"):
            pos = pd.Series(0, index=df.index)
            pos[long] = 1
            pos[~long] = -1
        else:
            pos = long.astype(int)
        return pos.rename("position")


@register
class RsiMeanReversionStrategy(Strategy):
    strategy_id = "rsi_mean_reversion"
    version = "1.0.0"
    description = "Long on RSI < oversold, exit on RSI > exit_level (long-only)."
    default_params = {"period": 14, "oversold": 30, "exit_level": 55,
                      "stop_pct": 0.04, "target_pct": 0.05}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        r = rsi(df["close"], int(self.params["period"]))
        pos = pd.Series(0, index=df.index)
        holding = False
        for i in range(len(df)):
            v = r.iloc[i]
            if pd.isna(v):
                pos.iloc[i] = 1 if holding else 0
                continue
            if not holding and v < self.params["oversold"]:
                holding = True
            elif holding and v > self.params["exit_level"]:
                holding = False
            pos.iloc[i] = 1 if holding else 0
        return pos.rename("position")


@register
class MacdTrendStrategy(Strategy):
    strategy_id = "macd_trend"
    version = "1.0.0"
    description = "MACD histogram + EMA stack + ADX filter; optional shorts."
    default_params = {"allow_short": False, "adx_min": 15,
                      "stop_pct": 0.035, "target_pct": 0.07}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        m = macd(df["close"])
        e20 = ema(df["close"], 20)
        e50 = ema(df["close"], 50)
        a = adx(df)["adx"].fillna(0)
        long = (m["macd_hist"] > 0) & (e20 > e50) & (a > self.params["adx_min"])
        short = (m["macd_hist"] < 0) & (e20 < e50) & (a > self.params["adx_min"])
        pos = pd.Series(0, index=df.index)
        pos[long] = 1
        if self.params.get("allow_short"):
            pos[short] = -1
        return pos.rename("position")


@register
class BreakoutStrategy(Strategy):
    strategy_id = "donchian_breakout"
    version = "1.0.0"
    description = "Donchian channel breakout with ATR stop and Bollinger squeeze filter."
    default_params = {"channel": 20, "allow_short": True, "atr_stop_mult": 2.0,
                      "stop_pct": None, "target_pct": 0.08}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        n = int(self.params["channel"])
        upper = df["high"].shift(1).rolling(n).max()
        lower = df["low"].shift(1).rolling(n).min()
        pos = pd.Series(0, index=df.index)
        state = 0
        for i in range(len(df)):
            c = df["close"].iloc[i]
            if pd.isna(upper.iloc[i]):
                pos.iloc[i] = state
                continue
            if c > upper.iloc[i]:
                state = 1
            elif self.params.get("allow_short") and c < lower.iloc[i]:
                state = -1
            elif state == 1 and c < df["close"].iloc[max(0, i - n):i].mean():
                state = 0
            elif state == -1 and c > df["close"].iloc[max(0, i - n):i].mean():
                state = 0
            pos.iloc[i] = state
        return pos.rename("position")


@register
class BollingerMeanReversionStrategy(Strategy):
    strategy_id = "bollinger_reversion"
    version = "1.0.0"
    description = "Fade Bollinger extremes back toward the middle band (long-only)."
    default_params = {"period": 20, "std": 2.0, "stop_pct": 0.04, "target_pct": 0.04}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        bb = bollinger(df["close"], int(self.params["period"]), float(self.params["std"]))
        pos = pd.Series(0, index=df.index)
        holding = False
        for i in range(len(df)):
            c = df["close"].iloc[i]
            if pd.isna(bb["bb_lower"].iloc[i]):
                pos.iloc[i] = 1 if holding else 0
                continue
            if not holding and c < bb["bb_lower"].iloc[i]:
                holding = True
            elif holding and c >= bb["bb_mid"].iloc[i]:
                holding = False
            pos.iloc[i] = 1 if holding else 0
        return pos.rename("position")


@register
class SwingBreakStrategy(Strategy):
    strategy_id = "swing_break"
    version = "1.0.0"
    description = "Smart-money style: trade confirmed breaks of fractal swing points."
    default_params = {"order": 5, "allow_short": True, "stop_pct": 0.03, "target_pct": 0.06}

    def generate(self, df: pd.DataFrame) -> pd.Series:
        order = int(self.params["order"])
        highs, lows = find_swings(df, order=order)
        last_high = {s.index: s.price for s in highs}
        last_low = {s.index: s.price for s in lows}
        pos = pd.Series(0, index=df.index)
        state = 0
        cur_high: float | None = None
        cur_low: float | None = None
        for i in range(len(df)):
            # Swings confirm with `order` bars of delay — causal by construction.
            if i - order in last_high:
                cur_high = last_high[i - order]
            if i - order in last_low:
                cur_low = last_low[i - order]
            c = df["close"].iloc[i]
            if cur_high is not None and c > cur_high:
                state = 1
            elif self.params.get("allow_short") and cur_low is not None and c < cur_low:
                state = -1
            pos.iloc[i] = state
        return pos.rename("position")


def list_strategies() -> list[dict]:
    from .strategy_base import REGISTRY

    return [
        {"strategy_id": sid, "version": cls.version, "description": cls.description,
         "default_params": dict(cls.default_params)}
        for sid, cls in sorted(REGISTRY.items())
    ]


def create_strategy(strategy_id: str, params: dict | None = None) -> Strategy:
    from .strategy_base import REGISTRY

    cls = REGISTRY.get(strategy_id)
    if cls is None:
        raise ValueError(f"Unknown strategy: {strategy_id!r}. Available: {sorted(REGISTRY)}")
    return cls(params or {})
