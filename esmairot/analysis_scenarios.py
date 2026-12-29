"""Bullish / bearish scenario builder with confirm & invalidate conditions."""

from __future__ import annotations

from dataclasses import dataclass

from .analysis_engine import AnalysisResult


@dataclass
class Scenario:
    name: str            # "bullish" | "bearish"
    title_en: str
    title_fa: str
    trigger_en: str      # what must happen for the scenario to activate
    trigger_fa: str
    targets: list[float]
    invalidation: str    # price/condition that kills the scenario
    invalidation_fa: str
    probability: str     # qualitative: "higher" | "lower" | "even" (never a fake %)
    probability_fa: str
    notes_en: list[str]
    notes_fa: list[str]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "title_en": self.title_en,
            "title_fa": self.title_fa,
            "trigger_en": self.trigger_en,
            "trigger_fa": self.trigger_fa,
            "targets": list(self.targets),
            "invalidation": self.invalidation,
            "invalidation_fa": self.invalidation_fa,
            "probability": self.probability,
            "probability_fa": self.probability_fa,
            "notes_en": list(self.notes_en),
            "notes_fa": list(self.notes_fa),
        }


def build_scenarios(result: AnalysisResult) -> tuple[Scenario, Scenario]:
    price = result.price
    levels = result.levels or {}
    resistances = [z["mid"] for z in levels.get("resistances", []) if z.get("mid", 0) > price]
    supports = [z["mid"] for z in levels.get("supports", []) if 0 < z.get("mid", 0) < price]
    resistances = sorted(resistances)[:3]
    supports = sorted(supports, reverse=True)[:3]
    atr_v = (result.indicator_snapshot.get("atr") or price * 0.01) or price * 0.01

    if not resistances:
        resistances = [round(price + atr_v * m, 4) for m in (1.5, 3.0, 5.0)]
    if not supports:
        supports = [round(price - atr_v * m, 4) for m in (1.5, 3.0, 5.0)]

    bull_first, bear_first = resistances[0], supports[0]
    near_res = (bull_first - price) / price
    near_sup = (price - bear_first) / price

    if result.verdict == "bullish":
        bull_p, bear_p = "higher", "lower"
        bull_p_fa, bear_p_fa = "بیشتر", "کمتر"
    elif result.verdict == "bearish":
        bull_p, bear_p = "lower", "higher"
        bull_p_fa, bear_p_fa = "کمتر", "بیشتر"
    else:
        bull_p = bear_p = "even"
        bull_p_fa = bear_p_fa = "برابر"

    bullish = Scenario(
        name="bullish",
        title_en="Bullish continuation / reversal scenario",
        title_fa="سناریوی صعودی",
        trigger_en=(f"Hold above {bear_first:,.2f} and break {bull_first:,.2f} with volume; "
                    "a retest of the broken level strengthens the case."),
        trigger_fa=f"تثبیت بالای {bear_first:,.2f} و شکست {bull_first:,.2f} با حجم مناسب.",
        targets=[round(t, 4) for t in resistances],
        invalidation=f"30-min+ close below {bear_first:,.2f} invalidates the bullish path.",
        invalidation_fa=f"بسته‌شدن پایدار زیر {bear_first:,.2f} سناریوی صعودی را باطل می‌کند.",
        probability=bull_p,
        probability_fa=bull_p_fa,
        notes_en=_bull_notes(result, near_res),
        notes_fa=_bull_notes_fa(result, near_res),
    )
    bearish = Scenario(
        name="bearish",
        title_en="Bearish continuation / reversal scenario",
        title_fa="سناریوی نزولی",
        trigger_en=(f"Lose {bear_first:,.2f} with expanding volume; a rejection at "
                    f"{bull_first:,.2f} strengthens the case."),
        trigger_fa=f"از دست رفتن {bear_first:,.2f} با حجم فزاینده.",
        targets=[round(t, 4) for t in supports],
        invalidation=f"30-min+ close above {bull_first:,.2f} invalidates the bearish path.",
        invalidation_fa=f"بسته‌شدن پایدار بالای {bull_first:,.2f} سناریوی نزولی را باطل می‌کند.",
        probability=bear_p,
        probability_fa=bear_p_fa,
        notes_en=_bear_notes(result, near_sup),
        notes_fa=_bear_notes_fa(result, near_sup),
    )
    return bullish, bearish


def _bull_notes(result: AnalysisResult, near_res: float) -> list[str]:
    notes = []
    if near_res < 0.01:
        notes.append("Price is pressing resistance — prefer a confirmed break over chasing.")
    if result.indicator_snapshot.get("rsi", 50) > 70:
        notes.append("RSI overbought — upside may be limited without a pullback.")
    if result.indicator_snapshot.get("volume_ratio", 1) < 0.7:
        notes.append("Weak volume — rallies on thin volume often fail.")
    notes.append("Size the position from the invalidation level, not from the target.")
    return notes


def _bear_notes(result: AnalysisResult, near_sup: float) -> list[str]:
    notes = []
    if near_sup < 0.01:
        notes.append("Price is pressing support — prefer a confirmed breakdown over shorting into support.")
    if result.indicator_snapshot.get("rsi", 50) < 30:
        notes.append("RSI oversold — downside may be limited without a bounce.")
    if result.indicator_snapshot.get("volume_ratio", 1) < 0.7:
        notes.append("Weak volume — selloffs on thin volume often reverse.")
    notes.append("Size the position from the invalidation level, not from the target.")
    return notes


def _bull_notes_fa(result: AnalysisResult, near_res: float) -> list[str]:
    notes = []
    if near_res < 0.01:
        notes.append("قیمت به مقاومت چسبیده — شکست تأییدشده بهتر از تعقیب قیمت است.")
    if result.indicator_snapshot.get("rsi", 50) > 70:
        notes.append("اشباع خرید RSI — بدون اصلاح، رشد محدود می‌شود.")
    if result.indicator_snapshot.get("volume_ratio", 1) < 0.7:
        notes.append("حجم ضعیف — رشد با حجم کم معمولاً ناپایدار است.")
    notes.append("حجم موقعیت را بر اساس حد ابطال تعیین کن، نه هدف قیمتی.")
    return notes


def _bear_notes_fa(result: AnalysisResult, near_sup: float) -> list[str]:
    notes = []
    if near_sup < 0.01:
        notes.append("قیمت به حمایت چسبیده — شکست تأییدشده بهتر از فروش روی حمایت است.")
    if result.indicator_snapshot.get("rsi", 50) < 30:
        notes.append("اشباع فروش RSI — بدون برگشت، ریزش محدود می‌شود.")
    if result.indicator_snapshot.get("volume_ratio", 1) < 0.7:
        notes.append("حجم ضعیف — ریزش با حجم کم معمولاً برمی‌گردد.")
    notes.append("حجم موقعیت را بر اساس حد ابطال تعیین کن، نه هدف قیمتی.")
    return notes
