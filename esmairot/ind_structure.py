"""Market-structure tools: swings, S/R zones, BOS/CHoCH, OB, FVG, Fib, candles.

All detectors are deterministic, causal (no look-ahead beyond the confirmed
pivot) and operate on validated OHLCV frames.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .ind_volatility import atr as _atr_for_margin

FIB_LEVELS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.705, 0.786, 1.0)


@dataclass
class Swing:
    index: int
    timestamp: pd.Timestamp
    price: float
    kind: str  # "high" | "low"


@dataclass
class Zone:
    low: float
    high: float
    kind: str  # "support" | "resistance" | "bull_ob" | "bear_ob" | "bull_fvg" | "bear_fvg"
    touches: int = 1
    strength: float = 0.5  # 0..1 heuristic

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2

    def to_dict(self) -> dict:
        return {"low": self.low, "high": self.high, "kind": self.kind,
                "touches": self.touches, "strength": self.strength, "mid": self.mid}


def find_swings(df: pd.DataFrame, order: int = 5) -> tuple[list[Swing], list[Swing]]:
    """Fractal swings: bar i is a swing if it is the extreme of [i-order, i+order]."""
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    swing_highs: list[Swing] = []
    swing_lows: list[Swing] = []
    n = len(df)
    for i in range(order, n - order):
        window_h = highs[i - order : i + order + 1]
        window_l = lows[i - order : i + order + 1]
        if highs[i] == window_h.max() and (window_h == highs[i]).sum() == 1:
            swing_highs.append(Swing(i, df.index[i], float(highs[i]), "high"))
        if lows[i] == window_l.min() and (window_l == lows[i]).sum() == 1:
            swing_lows.append(Swing(i, df.index[i], float(lows[i]), "low"))
    return swing_highs, swing_lows


def support_resistance(
    df: pd.DataFrame, order: int = 5, tolerance_pct: float = 0.4, max_zones: int = 6
) -> tuple[list[Zone], list[Zone]]:
    """Cluster swing points into support / resistance zones."""
    price = float(df["close"].iloc[-1])
    tol = price * tolerance_pct / 100.0
    highs, lows = find_swings(df, order=order)
    supports = _cluster([s.price for s in lows], tol, "support", price, below=True)
    resistances = _cluster([s.price for s in highs], tol, "resistance", price, below=False)
    supports.sort(key=lambda z: abs(z.mid - price))
    resistances.sort(key=lambda z: abs(z.mid - price))
    return supports[:max_zones], resistances[:max_zones]


def _cluster(
    points: list[float], tol: float, kind: str, price: float, below: bool
) -> list[Zone]:
    if not points:
        return []
    points = sorted(points)
    groups: list[list[float]] = [[points[0]]]
    for p in points[1:]:
        if abs(p - sum(groups[-1]) / len(groups[-1])) <= tol:
            groups[-1].append(p)
        else:
            groups.append([p])
    zones: list[Zone] = []
    for g in groups:
        mid = sum(g) / len(g)
        if below and mid > price * 1.001:
            continue
        if not below and mid < price * 0.999:
            continue
        half = max(tol / 2, (max(g) - min(g)) / 2)
        touches = len(g)
        zones.append(
            Zone(
                low=mid - half,
                high=mid + half,
                kind=kind,
                touches=touches,
                strength=min(1.0, 0.3 + 0.2 * touches),
            )
        )
    return zones


def detect_bos_choch(
    df: pd.DataFrame, order: int = 5, lookback_breaks: int = 3
) -> dict:
    """Break-of-structure / change-of-character vs the most recent swings.

    Returns dict with last swing high/low, break direction and whether the
    break opposes the prior EMA-stack trend (CHoCH).
    """
    price = float(df["close"].iloc[-1])
    highs, lows = find_swings(df, order=order)
    provisional = False
    if highs:
        last_high: float | None = highs[-1].price
    else:
        # Fallback for flat/grinding tapes with no fractal swing: use the
        # recent range extreme (excluding the forming bars) as a provisional level.
        last_high = float(df["high"].iloc[-120:-5].max()) if len(df) > 10 else None
        provisional = True
    if lows:
        last_low: float | None = lows[-1].price
    else:
        last_low = float(df["low"].iloc[-120:-5].min()) if len(df) > 10 else None
        provisional = True
    ema20 = df["close"].ewm(span=20).mean()
    ema50 = df["close"].ewm(span=50).mean()
    prev_up = bool(len(df) > 10 and ema20.iloc[-10] > ema50.iloc[-10])
    out: dict = {
        "last_swing_high": last_high,
        "last_swing_low": last_low,
        "provisional": provisional,
        "break": None,          # "bullish" | "bearish" | None
        "choch": False,
        "broken_level": None,
    }
    try:
        vol = float(_atr_for_margin(df, 14).iloc[-1])
    except Exception:
        vol = float("nan")
    if not vol or vol != vol:
        vol = price * 0.01 or 0.01
    # Provisional (non-fractal) levels need a decisive margin to count as a
    # break; real swing breaks only need to clear wick noise.
    margin = (0.5 if provisional else 0.05) * vol
    if last_high is not None and price > last_high + margin:
        # Confirm the break happened recently (not months ago).
        recent_high = float(df["high"].iloc[-lookback_breaks:].max())
        if recent_high > last_high + margin:
            out["break"] = "bullish"
            out["broken_level"] = last_high
            out["choch"] = not prev_up
    if last_low is not None and price < last_low - margin:
        recent_low = float(df["low"].iloc[-lookback_breaks:].min())
        if recent_low < last_low - margin:
            # If both broke (range expansion), keep the most recent one.
            out["break"] = "bearish"
            out["broken_level"] = last_low
            out["choch"] = prev_up
    return out


def detect_order_blocks(df: pd.DataFrame, lookback: int = 60, max_age: int = 40) -> dict:
    """Most recent bullish / bearish order block still in force.

    Only blocks confirmed within the last *max_age* bars are returned —
    ancient, already-mitigated blocks must not inflate the score.
    """
    opens = df["open"].to_numpy()
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    closes = df["close"].to_numpy()
    start = max(0, len(df) - lookback)
    fresh_after = len(df) - max_age
    bull: Zone | None = None
    bear: Zone | None = None
    for i in range(start, len(df) - 3):
        if i + 3 < fresh_after:
            continue
        body = abs(closes[i] - opens[i])
        displacement = abs(closes[i + 3] - closes[i])
        if closes[i] < opens[i] and closes[i + 3] > highs[i] and displacement > body:
            bull = Zone(float(lows[i]), float(highs[i]), "bull_ob", strength=0.6)
        if closes[i] > opens[i] and closes[i + 3] < lows[i] and displacement > body:
            bear = Zone(float(lows[i]), float(highs[i]), "bear_ob", strength=0.6)
    return {"bull_ob": bull, "bear_ob": bear}


def detect_fvg(df: pd.DataFrame, max_age: int = 40) -> dict:
    """Most recent bullish / bearish fair-value gap (3-candle imbalance).

    Only gaps formed within the last *max_age* bars are returned.
    """
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()
    fresh_after = len(df) - max_age
    bull: Zone | None = None
    bear: Zone | None = None
    for i in range(2, len(df)):
        if i < fresh_after:
            continue
        if lows[i] > highs[i - 2]:
            bull = Zone(float(highs[i - 2]), float(lows[i]), "bull_fvg", strength=0.5)
        if highs[i] < lows[i - 2]:
            bear = Zone(float(highs[i]), float(lows[i - 2]), "bear_fvg", strength=0.5)
    price = float(df["close"].iloc[-1])
    return {"bull_fvg": bull, "bear_fvg": bear, "price": price}


def fibonacci_levels(swing_low: float, swing_high: float) -> dict[float, float]:
    if not (swing_high and swing_low) or swing_high <= swing_low:
        return {}
    span = swing_high - swing_low
    return {lvl: swing_low + lvl * span for lvl in FIB_LEVELS}


def candle_patterns(df: pd.DataFrame) -> list[dict]:
    """Simple, rule-based candlestick patterns on the last two closed bars."""
    if len(df) < 3:
        return []
    out: list[dict] = []
    o = df["open"].to_numpy()
    h = df["high"].to_numpy()
    l = df["low"].to_numpy()
    c = df["close"].to_numpy()
    i = len(df) - 1
    body = abs(c[i] - o[i])
    rng = h[i] - l[i]
    if rng <= 0:
        return out
    avg_range = float((h[-15:-1] - l[-15:-1]).mean()) if len(df) > 15 else rng
    upper_wick = h[i] - max(o[i], c[i])
    lower_wick = min(o[i], c[i]) - l[i]
    bullish = c[i] > o[i]

    if body <= rng * 0.1:
        out.append({"name": "doji", "bias": "neutral", "strength": 0.4})
    if lower_wick >= body * 2 and upper_wick <= body * 0.5 and rng >= avg_range * 0.7:
        out.append({"name": "hammer" if bullish else "hanging_man",
                    "bias": "bullish" if bullish else "bearish", "strength": 0.6})
    if upper_wick >= body * 2 and lower_wick <= body * 0.5 and rng >= avg_range * 0.7:
        out.append({"name": "shooting_star" if bullish else "inverted_hammer",
                    "bias": "bearish" if bullish else "bullish", "strength": 0.6})
    # Engulfing (needs previous bar).
    prev_bull = c[i - 1] > o[i - 1]
    if bullish and not prev_bull and c[i] >= o[i - 1] and o[i] <= c[i - 1]:
        out.append({"name": "bullish_engulfing", "bias": "bullish", "strength": 0.7})
    if not bullish and prev_bull and c[i] <= o[i - 1] and o[i] >= c[i - 1]:
        out.append({"name": "bearish_engulfing", "bias": "bearish", "strength": 0.7})
    if body >= avg_range * 1.8:
        out.append({"name": "marubozu_like", "bias": "bullish" if bullish else "bearish",
                    "strength": 0.5})
    return out


def market_phase(df: pd.DataFrame, adx_value: float | None = None) -> str:
    """Classify regime: 'trend_up' | 'trend_down' | 'range' | 'volatile' | 'unknown'."""
    if len(df) < 60:
        return "unknown"
    ema20 = df["close"].ewm(span=20).mean()
    ema50 = df["close"].ewm(span=50).mean()
    if adx_value is None:
        from .ind_trend import adx as _adx

        series = _adx(df)["adx"]
        adx_value = float(series.iloc[-1]) if not pd.isna(series.iloc[-1]) else 0.0
    up = bool(ema20.iloc[-1] > ema50.iloc[-1])
    slope = (ema20.iloc[-1] - ema20.iloc[-10]) / ema20.iloc[-10] if ema20.iloc[-10] else 0.0
    logret = np.log(df["close"] / df["close"].shift(1)).iloc[-20:]
    vol = float(logret.std()) if len(logret) else 0.0
    hist_vol = float(np.log(df["close"] / df["close"].shift(1)).iloc[-100:-20].std() or vol or 1e-9)
    if vol > hist_vol * 2.5:
        return "volatile"
    if adx_value is not None and adx_value < 18 and abs(slope) < 0.002:
        return "range"
    if up and slope > 0:
        return "trend_up"
    if not up and slope < 0:
        return "trend_down"
    return "range"
