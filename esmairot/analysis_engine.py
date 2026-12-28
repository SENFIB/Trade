"""Multi-part intelligent analysis engine.

The engine never decides on a single indicator. Each module (trend, momentum,
volatility, volume, structure, patterns) contributes weighted evidence *for*
and *against* each scenario; conflicts are detected explicitly and unsuitable
conditions produce an 'insufficient / no-trade' verdict instead of fake
certainty.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .data_models import MarketData
from .ind_oscillators import cci, rsi, stochastic, williams_r
from .ind_structure import (
    candle_patterns,
    detect_bos_choch,
    detect_fvg,
    detect_order_blocks,
    fibonacci_levels,
    market_phase,
    support_resistance,
)
from .ind_trend import adx, ema, macd, sma, supertrend
from .ind_volatility import atr, atr_zscore, bollinger, rolling_volatility
from .ind_volume import cmf, mfi, obv, volume_ratio, volume_zscore, vwap
from .utils_errors import AnalysisError, InsufficientDataError

MIN_BARS_ANALYSIS = 60


@dataclass
class Evidence:
    module: str
    text_en: str
    text_fa: str
    weight: float  # >0 bullish, <0 bearish, 0 neutral
    strength: float = 0.5  # 0..1

    def to_dict(self) -> dict:
        return {
            "module": self.module,
            "text_en": self.text_en,
            "text_fa": self.text_fa,
            "weight": self.weight,
            "strength": self.strength,
        }


@dataclass
class AnalysisResult:
    symbol: str
    market: str
    timeframe: str
    price: float
    verdict: str  # "bullish" | "bearish" | "neutral" | "insufficient"
    signal_label: str
    score: float
    confidence: float  # 0..1, derived from evidence agreement (capped)
    trend_regime: str
    evidence_for: list[Evidence] = field(default_factory=list)
    evidence_against: list[Evidence] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    unsuitable: list[str] = field(default_factory=list)
    indicator_snapshot: dict = field(default_factory=dict)
    levels: dict = field(default_factory=dict)
    bars: int = 0

    @property
    def evidence(self) -> list[Evidence]:
        return [*self.evidence_for, *self.evidence_against]

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "market": self.market,
            "timeframe": self.timeframe,
            "price": self.price,
            "verdict": self.verdict,
            "signal_label": self.signal_label,
            "score": self.score,
            "confidence": self.confidence,
            "trend_regime": self.trend_regime,
            "evidence_for": [e.to_dict() for e in self.evidence_for],
            "evidence_against": [e.to_dict() for e in self.evidence_against],
            "conflicts": list(self.conflicts),
            "unsuitable": list(self.unsuitable),
            "indicator_snapshot": dict(self.indicator_snapshot),
            "levels": {k: (v if not hasattr(v, "__dict__") else v.__dict__) for k, v in self.levels.items()},
            "bars": self.bars,
        }


def _f(value, default=float("nan")) -> float:
    try:
        v = float(value)
        if v != v:  # NaN
            return default
        return v
    except (TypeError, ValueError):
        return default


class AnalysisEngine:
    """Evidence-weighted multi-module analyzer for a single timeframe."""

    def __init__(self, min_bars: int = MIN_BARS_ANALYSIS):
        self.min_bars = min_bars

    # ------------------------------------------------------------------ main
    def analyze(self, data: MarketData, market: str = "") -> AnalysisResult:
        from .data_symbols import guess_market

        df = data.df
        if df is None or len(df) < self.min_bars:
            raise InsufficientDataError(
                f"Need at least {self.min_bars} bars for analysis, got {0 if df is None else len(df)}."
            )
        price = float(df["close"].iloc[-1])
        market = market or guess_market(data.meta.symbol)

        ind = self._compute_indicators(df)
        levels = self._compute_levels(df, price)
        unsuitable = self._check_suitability(df, ind, data)

        bullish: list[Evidence] = []
        bearish: list[Evidence] = []

        self._mod_trend(df, ind, price, bullish, bearish)
        self._mod_momentum(df, ind, bullish, bearish)
        self._mod_volatility(df, ind, price, bullish, bearish)
        self._mod_volume(df, ind, bullish, bearish)
        self._mod_structure(df, ind, levels, price, bullish, bearish)
        self._mod_patterns(df, bullish, bearish)

        conflicts = self._detect_conflicts(bullish, bearish, ind)
        # Evidence weights are magnitudes; the bearish side subtracts.
        bull_w = sum(e.weight * (0.5 + 0.5 * e.strength) for e in bullish)
        bear_w = sum(e.weight * (0.5 + 0.5 * e.strength) for e in bearish)
        score = bull_w - bear_w
        total_w = sum(abs(e.weight) for e in bullish) + sum(abs(e.weight) for e in bearish)
        total_ws = bull_w + bear_w  # strength-weighted gross weight
        agreement = abs(score) / total_ws if total_ws else 0.0
        # Confidence is capped: strong agreement across modules is required.
        confidence = round(min(0.92, agreement * (0.6 + 0.4 * min(1.0, total_w / 8))), 3)

        regime = market_phase(df, ind.get("adx"))
        verdict, label = self._verdict(score, confidence, unsuitable, regime)

        if verdict == "insufficient":
            confidence = 0.0

        return AnalysisResult(
            symbol=data.meta.symbol,
            market=market,
            timeframe=data.meta.timeframe,
            price=price,
            verdict=verdict,
            signal_label=label,
            score=round(score, 3),
            confidence=confidence,
            trend_regime=regime,
            evidence_for=bullish if score >= 0 else bearish,
            evidence_against=bearish if score >= 0 else bullish,
            conflicts=conflicts,
            unsuitable=unsuitable,
            indicator_snapshot={k: round(v, 4) if isinstance(v, float) else v for k, v in ind.items()},
            levels=levels,
            bars=len(df),
        )

    # -------------------------------------------------------------- indicators
    def _compute_indicators(self, df: pd.DataFrame) -> dict:
        close = df["close"]
        out: dict = {}
        try:
            out["ema20"] = _f(ema(close, 20).iloc[-1])
            out["ema50"] = _f(ema(close, 50).iloc[-1])
            out["sma50"] = _f(sma(close, 50).iloc[-1])
            out["sma200"] = _f(sma(close, 200).iloc[-1]) if len(df) >= 200 else float("nan")
            m = macd(close)
            out["macd"] = _f(m["macd"].iloc[-1])
            out["macd_signal"] = _f(m["macd_signal"].iloc[-1])
            out["macd_hist"] = _f(m["macd_hist"].iloc[-1])
            out["macd_hist_prev"] = _f(m["macd_hist"].iloc[-2]) if len(m) > 1 else 0.0
            a = adx(df)
            out["adx"] = _f(a["adx"].iloc[-1])
            out["plus_di"] = _f(a["plus_di"].iloc[-1])
            out["minus_di"] = _f(a["minus_di"].iloc[-1])
            st = supertrend(df)
            out["st_direction"] = int(st["st_direction"].iloc[-1])
            out["rsi"] = _f(rsi(close).iloc[-1])
            out["rsi_prev"] = _f(rsi(close).iloc[-2]) if len(close) > 1 else out["rsi"]
            sp = stochastic(df)
            out["stoch_k"] = _f(sp["stoch_k"].iloc[-1])
            out["stoch_d"] = _f(sp["stoch_d"].iloc[-1])
            out["cci"] = _f(cci(df).iloc[-1])
            out["williams"] = _f(williams_r(df).iloc[-1])
            bb = bollinger(close)
            out["bb_mid"] = _f(bb["bb_mid"].iloc[-1])
            out["bb_upper"] = _f(bb["bb_upper"].iloc[-1])
            out["bb_lower"] = _f(bb["bb_lower"].iloc[-1])
            out["bb_width"] = _f(bb["bb_width"].iloc[-1])
            out["bb_pctb"] = _f(bb["bb_pctb"].iloc[-1])
            out["bb_width_pct"] = _f(
                (bb["bb_width"].rank(pct=True).iloc[-1])
            )
            out["atr"] = _f(atr(df).iloc[-1])
            out["atr_pct"] = _f(out["atr"] / float(close.iloc[-1]) * 100 if close.iloc[-1] else float("nan"))
            out["atr_z"] = _f(atr_zscore(df).iloc[-1], 0.0)
            out["volatility"] = _f(rolling_volatility(close).iloc[-1])
            out["volume_ratio"] = _f(volume_ratio(df).iloc[-1], 1.0)
            out["volume_z"] = _f(volume_zscore(df).iloc[-1], 0.0)
            out["cmf"] = _f(cmf(df).iloc[-1], 0.0)
            out["mfi"] = _f(mfi(df).iloc[-1])
            out["vwap"] = _f(vwap(df).iloc[-1])
            out["obv_slope"] = _f(
                (obv(df).iloc[-1] - obv(df).iloc[-6]) / 5 if len(df) > 6 else 0.0, 0.0
            )
        except Exception as exc:
            raise AnalysisError(f"Indicator computation failed: {exc}") from exc
        return out

    def _compute_levels(self, df: pd.DataFrame, price: float) -> dict:
        supports, resistances = support_resistance(df)
        bos = detect_bos_choch(df)
        obs = detect_order_blocks(df)
        fvg = detect_fvg(df)
        fib = fibonacci_levels(
            bos.get("last_swing_low") or float(df["low"].iloc[-60:].min()),
            bos.get("last_swing_high") or float(df["high"].iloc[-60:].max()),
        )
        return {
            "supports": [z.to_dict() for z in supports],
            "resistances": [z.to_dict() for z in resistances],
            "bos": bos,
            "bull_ob": obs["bull_ob"].to_dict() if obs["bull_ob"] else None,
            "bear_ob": obs["bear_ob"].to_dict() if obs["bear_ob"] else None,
            "bull_fvg": fvg["bull_fvg"].to_dict() if fvg["bull_fvg"] else None,
            "bear_fvg": fvg["bear_fvg"].to_dict() if fvg["bear_fvg"] else None,
            "fibonacci": fib,
            "nearest_support": supports[0].to_dict() if supports else None,
            "nearest_resistance": resistances[0].to_dict() if resistances else None,
        }

    # --------------------------------------------------------------- modules
    def _check_suitability(self, df: pd.DataFrame, ind: dict, data: MarketData) -> list[str]:
        bad: list[str] = []
        if ind.get("volume_ratio", 1) < 0.4 and df["volume"].sum() > 0:
            bad.append("liquidity: volume 60%+ below average — thin market, signals unreliable")
        if ind.get("atr_z", 0) > 3.0:
            bad.append("volatility: ATR shock (>3σ) — abnormal market, wait for normalization")
        if (ind.get("adx") or 0) < 12:
            bad.append("chop: ADX < 12 — trendless chop, breakout signals likely to fail")
        if len(df) < 100:
            bad.append(f"history: only {len(df)} bars — structure levels are provisional")
        age = data.meta.age_seconds()
        if age is not None and data.meta.timeframe != "1d" and age > 3 * 24 * 3600:
            bad.append("stale: last bar is days old — feed may be disconnected")
        return bad

    def _mod_trend(self, df, ind, price, bull, bear) -> None:
        e20, e50 = ind["ema20"], ind["ema50"]
        if e20 == e20 and e50 == e50:  # not NaN
            if e20 > e50:
                bull.append(Evidence("trend", f"EMA20 ({e20:,.2f}) above EMA50 ({e50:,.2f}) — uptrend stack",
                                     f"EMA20 بالای EMA50 است — روند صعودی", 1.0, 0.7))
            else:
                bear.append(Evidence("trend", f"EMA20 ({e20:,.2f}) below EMA50 ({e50:,.2f}) — downtrend stack",
                                     f"EMA20 پایین EMA50 است — روند نزولی", 1.0, 0.7))
        s200 = ind.get("sma200")
        if s200 == s200:
            if price > s200:
                bull.append(Evidence("trend", f"Price above SMA200 ({s200:,.2f}) — long-term uptrend",
                                     "قیمت بالای SMA200 — روند بلندمدت صعودی", 0.8, 0.6))
            else:
                bear.append(Evidence("trend", f"Price below SMA200 ({s200:,.2f}) — long-term downtrend",
                                     "قیمت پایین SMA200 — روند بلندمدت نزولی", 0.8, 0.6))
        if price > e20:
            bull.append(Evidence("trend", "Price above EMA20 — short-term momentum up",
                                 "قیمت بالای EMA20 — مومنتوم کوتاه‌مدت صعودی", 0.6, 0.5))
        else:
            bear.append(Evidence("trend", "Price below EMA20 — short-term momentum down",
                                 "قیمت پایین EMA20 — مومنتوم کوتاه‌مدت نزولی", 0.6, 0.5))
        if ind["macd_hist"] > 0:
            bull.append(Evidence("trend", f"MACD histogram positive ({ind['macd_hist']:,.4f})",
                                 "هیستوگرام MACD مثبت است", 0.9, 0.6))
        else:
            bear.append(Evidence("trend", f"MACD histogram negative ({ind['macd_hist']:,.4f})",
                                 "هیستوگرام MACD منفی است", 0.9, 0.6))
        if ind.get("macd_hist", 0) > 0 and ind.get("macd_hist_prev", 0) <= 0:
            bull.append(Evidence("trend", "Fresh MACD bullish cross", "تقاطع صعودی تازه MACD", 0.7, 0.6))
        if ind.get("macd_hist", 0) < 0 and ind.get("macd_hist_prev", 0) >= 0:
            bear.append(Evidence("trend", "Fresh MACD bearish cross", "تقاطع نزولی تازه MACD", 0.7, 0.6))
        adx_v = ind.get("adx") or 0
        if adx_v >= 25:
            side = "bullish" if (ind.get("plus_di", 0) > ind.get("minus_di", 0)) else "bearish"
            (bull if side == "bullish" else bear).append(
                Evidence("trend", f"ADX {adx_v:.1f} — strong {side} trend",
                         f"ADX برابر {adx_v:.1f} — روند قدرتمند", 0.8, min(0.9, adx_v / 50)))
        elif adx_v < 18:
            bull.append(Evidence("trend", f"ADX {adx_v:.1f} — no tradable trend (chop)",
                                 f"ADX برابر {adx_v:.1f} — بازار رنج", 0.0, 0.5))
        if ind.get("st_direction") == 1:
            bull.append(Evidence("trend", "Supertrend bullish", "سوپرترند صعودی", 0.9, 0.7))
        else:
            bear.append(Evidence("trend", "Supertrend bearish", "سوپرترند نزولی", 0.9, 0.7))

    def _mod_momentum(self, df, ind, bull, bear) -> None:
        r = ind.get("rsi")
        adx_v = ind.get("adx") or 0
        strong_up = adx_v > 25 and (ind.get("plus_di", 0) > ind.get("minus_di", 0))
        strong_dn = adx_v > 25 and (ind.get("minus_di", 0) > ind.get("plus_di", 0))
        if r == r:
            if r < 30:
                if strong_dn:
                    # Oversold inside a strong downtrend: continuation, not a bounce.
                    bear.append(Evidence("momentum", f"RSI {r:.1f} — oversold but trend-dominated (continuation)",
                                         f"RSI برابر {r:.1f} — اشباع فروش در روند قدرتمند نزولی", 0.6, 0.6))
                else:
                    bull.append(Evidence("momentum", f"RSI {r:.1f} — oversold bounce zone",
                                         f"RSI برابر {r:.1f} — اشباع فروش", 0.8, 0.6))
            elif r > 70:
                if strong_up:
                    bull.append(Evidence("momentum", f"RSI {r:.1f} — overbought but trend-dominated (continuation)",
                                         f"RSI برابر {r:.1f} — اشباع خرید در روند قدرتمند صعودی", 0.6, 0.6))
                else:
                    bear.append(Evidence("momentum", f"RSI {r:.1f} — overbought exhaustion zone",
                                         f"RSI برابر {r:.1f} — اشباع خرید", 0.8, 0.6))
            elif r > 55:
                bull.append(Evidence("momentum", f"RSI {r:.1f} — bullish momentum zone",
                                     f"RSI برابر {r:.1f} — مومنتوم صعودی", 0.6, 0.5))
            elif r < 45:
                bear.append(Evidence("momentum", f"RSI {r:.1f} — bearish momentum zone",
                                     f"RSI برابر {r:.1f} — مومنتوم نزولی", 0.6, 0.5))
            else:
                bull.append(Evidence("momentum", f"RSI {r:.1f} — neutral", f"RSI خنثی ({r:.1f})", 0.0, 0.4))
        k, d = ind.get("stoch_k"), ind.get("stoch_d")
        if k == k and d == d:
            if k < 20 and d < 20 and k > d:
                bull.append(Evidence("momentum", "Stochastic bullish cross from oversold",
                                     "کراس صعودی استوکاستیک از اشباع فروش", 0.6, 0.5))
            elif k > 80 and d > 80 and k < d:
                bear.append(Evidence("momentum", "Stochastic bearish cross from overbought",
                                     "کراس نزولی استوکاستیک از اشباع خرید", 0.6, 0.5))
        c = ind.get("cci")
        if c == c:
            if c > 100:
                bull.append(Evidence("momentum", f"CCI {c:.0f} — strong upside push",
                                     f"CCI برابر {c:.0f} — فشار صعودی", 0.5, 0.5))
            elif c < -100:
                bear.append(Evidence("momentum", f"CCI {c:.0f} — strong downside push",
                                     f"CCI برابر {c:.0f} — فشار نزولی", 0.5, 0.5))
        mfi_v = ind.get("mfi")
        if mfi_v == mfi_v:
            if mfi_v < 20:
                bull.append(Evidence("momentum", f"MFI {mfi_v:.1f} — money-flow oversold",
                                     f"MFI برابر {mfi_v:.1f} — اشباع فروش", 0.5, 0.5))
            elif mfi_v > 80:
                bear.append(Evidence("momentum", f"MFI {mfi_v:.1f} — money-flow overbought",
                                     f"MFI برابر {mfi_v:.1f} — اشباع خرید", 0.5, 0.5))

    def _mod_volatility(self, df, ind, price, bull, bear) -> None:
        pctb = ind.get("bb_pctb")
        if pctb == pctb:
            if pctb > 1.0:
                bear.append(Evidence("volatility", "Price above upper Bollinger Band — stretched",
                                     "قیمت بالای باند بولینگر — کشیدگی صعودی", 0.5, 0.5))
            elif pctb < 0.0:
                bull.append(Evidence("volatility", "Price below lower Bollinger Band — stretched",
                                     "قیمت پایین باند بولینگر — کشیدگی نزولی", 0.5, 0.5))
        width_pct = ind.get("bb_width_pct")
        if width_pct == width_pct:
            if width_pct < 0.1:
                bull.append(Evidence("volatility", "Bollinger squeeze — expansion coming, direction unknown",
                                     "فشردگی بولینگر — انفجار نوسان نزدیک است", 0.0, 0.6))
            elif width_pct > 0.95:
                bull.append(Evidence("volatility", "Volatility extreme — avoid fresh entries",
                                     "نوسان در اوج — از ورود جدید خودداری کن", 0.0, 0.6))

    def _mod_volume(self, df, ind, bull, bear) -> None:
        if df["volume"].sum() <= 0:
            bull.append(Evidence("volume", "No volume data for this symbol — volume checks skipped",
                                 "داده حجم موجود نیست — بررسی حجم رد شد", 0.0, 0.3))
            return
        vr = ind.get("volume_ratio", 1.0)
        last_up = bool(df["close"].iloc[-1] > df["open"].iloc[-1])
        if vr >= 1.5:
            (bull if last_up else bear).append(
                Evidence("volume", f"Volume {vr:.1f}x average on a {'up' if last_up else 'down'} candle — conviction",
                         f"حجم {vr:.1f} برابر میانگین — قدرت حرکت", 0.7, 0.6))
        elif vr < 0.6:
            bull.append(Evidence("volume", f"Volume {vr:.1f}x average — weak participation",
                                 f"حجم {vr:.1f} برابر میانگین — مشارکت ضعیف", 0.0, 0.5))
        cmf_v = ind.get("cmf", 0) or 0
        if cmf_v > 0.1:
            bull.append(Evidence("volume", f"CMF {cmf_v:+.2f} — accumulation",
                                 f"CMF برابر {cmf_v:+.2f} — انباشت", 0.6, 0.5))
        elif cmf_v < -0.1:
            bear.append(Evidence("volume", f"CMF {cmf_v:+.2f} — distribution",
                                 f"CMF برابر {cmf_v:+.2f} — توزیع", 0.6, 0.5))
        slope = ind.get("obv_slope", 0) or 0
        if slope > 0:
            bull.append(Evidence("volume", "OBV rising — volume confirms upside",
                                 "OBV صعودی — تأیید حجمی", 0.4, 0.4))
        elif slope < 0:
            bear.append(Evidence("volume", "OBV falling — volume confirms downside",
                                 "OBV نزولی — تأیید حجمی", 0.4, 0.4))

    def _mod_structure(self, df, ind, levels, price, bull, bear) -> None:
        bos = levels.get("bos", {})
        bos_w = 0.7 if bos.get("provisional") else 1.2
        if bos.get("break") == "bullish":
            bull.append(Evidence("structure",
                                 f"Bullish BOS above {bos['broken_level']:,.2f}" + (" + CHoCH" if bos.get("choch") else ""),
                                 "شکست صعودی ساختار (BOS)", bos_w, 0.7))
        elif bos.get("break") == "bearish":
            bear.append(Evidence("structure",
                                 f"Bearish BOS below {bos['broken_level']:,.2f}" + (" + CHoCH" if bos.get("choch") else ""),
                                 "شکست نزولی ساختار (BOS)", bos_w, 0.7))
        # Fakeout guard: break on weak volume / extreme stretch is suspect.
        if bos.get("break") and (ind.get("volume_ratio", 1) < 0.7 or ind.get("atr_z", 0) > 2.5):
            bull.append(Evidence("structure", "Breakout quality suspect (weak volume or volatility shock) — fakeout risk",
                                 "کیفیت شکست مشکوک است — ریسک شکست نامعتبر", 0.0, 0.6))
        for key, is_bull, label_en, label_fa in (
            ("bull_ob", True, "Bullish Order Block", "اردربلاک صعودی"),
            ("bear_ob", False, "Bearish Order Block", "اردربلاک نزولی"),
            ("bull_fvg", True, "Bullish FVG", "FVG صعودی"),
            ("bear_fvg", False, "Bearish FVG", "FVG نزولی"),
        ):
            zone = levels.get(key)
            if not zone:
                continue
            inside = zone["low"] <= price <= zone["high"]
            target = bull if is_bull else bear
            if inside:
                target.append(Evidence("structure", f"Price inside {label_en} {zone['low']:,.2f}-{zone['high']:,.2f} — reaction zone",
                                       f"قیمت داخل {label_fa} — ناحیه واکنش", 0.8, 0.6))
            else:
                target.append(Evidence("structure", f"{label_en} at {zone['low']:,.2f}-{zone['high']:,.2f}",
                                       f"{label_fa} در محدوده مشخص", 0.4, 0.4))
        fib = levels.get("fibonacci", {}) or {}
        fib618 = fib.get(0.618)
        if fib618 and abs(price - fib618) / price < 0.015:
            bull.append(Evidence("structure", f"Price near Fibonacci 0.618 ({fib618:,.2f}) — key reaction",
                                 "قیمت نزدیک فیبوناچی ۰٫۶۱۸", 0.6, 0.5))
        sup = levels.get("nearest_support")
        res = levels.get("nearest_resistance")
        if sup and abs(price - sup["mid"]) / price < 0.01:
            w = max(0.2, 0.6 * sup.get("strength", 0.5))
            bull.append(Evidence("structure", f"Testing support {sup['mid']:,.2f} ({sup['touches']} touches)",
                                 "تست حمایت نزدیک", w, 0.5))
        if res and abs(price - res["mid"]) / price < 0.01:
            w = max(0.2, 0.6 * res.get("strength", 0.5))
            bear.append(Evidence("structure", f"Testing resistance {res['mid']:,.2f} ({res['touches']} touches)",
                                 "تست مقاومت نزدیک", w, 0.5))

    def _mod_patterns(self, df, bull, bear) -> None:
        for pat in candle_patterns(df):
            bias = pat.get("bias", "neutral")
            want_bull = bias == "bullish"
            want_bear = bias == "bearish"
            ev = Evidence("patterns", f"Candle: {pat['name'].replace('_', ' ')} ({bias})",
                          f"کندل: {pat['name']}", 0.5 if bias != "neutral" else 0.0, pat.get("strength", 0.5))
            if want_bull:
                bull.append(ev)
            elif want_bear:
                bear.append(ev)
            else:
                bull.append(ev)

    # ---------------------------------------------------------------- verdict
    def _detect_conflicts(self, bull, bear, ind) -> list[str]:
        conflicts: list[str] = []
        bull_w = sum(e.weight for e in bull)
        bear_w = sum(e.weight for e in bear)
        minority = min(bull_w, bear_w)
        majority = max(bull_w, bear_w)
        # A real conflict needs a *substantial* opposing camp, not just the
        # routine counter-evidence that is always reported.
        if minority >= 2.0 and majority > 0 and minority / majority >= 0.45:
            conflicts.append(
                f"Signal conflict: {bull_w:.1f} bullish vs {bear_w:.1f} bearish weight — wait for confirmation"
            )
        per_module: dict[str, list[float]] = {}
        for e in bull:
            per_module.setdefault(e.module, [0.0, 0.0])[0] += e.weight
        for e in bear:
            per_module.setdefault(e.module, [0.0, 0.0])[1] += e.weight
        for module in sorted(per_module):
            w_bull, w_bear = per_module[module]
            if w_bull >= 1.0 and w_bear >= 1.0:
                conflicts.append(f"Internal conflict inside '{module}' module — mixed readings")
        r = ind.get("rsi")
        if r == r and ((r > 70 and bull_w > bear_w) or (r < 30 and bear_w > bull_w)):
            conflicts.append("Momentum extreme opposes the dominant direction — exhaustion risk")
        return conflicts

    def _verdict(self, score, confidence, unsuitable, regime) -> tuple[str, str]:
        if unsuitable and ("stale" in " ".join(unsuitable) or "liquidity" in " ".join(unsuitable)):
            pass  # noted, but only critical blocks below flip the verdict
        critical = [u for u in unsuitable if u.startswith("stale")]
        if critical:
            return "insufficient", "⚪ No valid analysis — stale data"
        if regime == "volatile" and abs(score) < 3:
            return "neutral", "⚪ Neutral — abnormal volatility, stand aside"
        if score >= 4:
            return "bullish", "🟢 Strong Buy" if confidence >= 0.6 else "🟢 Buy"
        if score >= 2:
            return "bullish", "🟢 Buy"
        if score <= -4:
            return "bearish", "🔴 Strong Sell" if confidence >= 0.6 else "🔴 Sell"
        if score <= -2:
            return "bearish", "🔴 Sell"
        if not unsuitable and confidence >= 0.35:
            return "neutral", "⚪ Neutral — wait for confirmation"
        return "neutral", "⚪ Neutral — no edge detected"
