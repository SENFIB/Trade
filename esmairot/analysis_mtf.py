"""Multi-timeframe analysis: fetch, align and reconcile several timeframes."""

from __future__ import annotations

from dataclasses import dataclass, field

from .analysis_engine import AnalysisEngine, AnalysisResult
from .data_models import MarketData
from .data_providers import CompositeProvider
from .utils_errors import DataError
from .utils_timeframes import MTF_PRESETS, normalize_timeframe


@dataclass
class MTFResult:
    symbol: str
    preset: str
    timeframes: list[str]
    per_tf: dict[str, AnalysisResult]
    alignment: str  # "aligned_bullish" | "aligned_bearish" | "mixed" | "conflicted"
    agreement_score: float  # -1..1 weighted mean of verdicts
    summary_en: str = ""
    summary_fa: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "preset": self.preset,
            "timeframes": list(self.timeframes),
            "per_tf": {k: v.to_dict() for k, v in self.per_tf.items()},
            "alignment": self.alignment,
            "agreement_score": self.agreement_score,
            "summary_en": self.summary_en,
            "summary_fa": self.summary_fa,
            "warnings": list(self.warnings),
        }


_VERDICT_NUM = {"bullish": 1.0, "neutral": 0.0, "bearish": -1.0, "insufficient": 0.0}


class MultiTimeframeAnalyzer:
    """Runs the single-TF engine on several timeframes and reconciles them."""

    def __init__(self, provider: CompositeProvider | None = None,
                 engine: AnalysisEngine | None = None):
        self.provider = provider or CompositeProvider()
        self.engine = engine or AnalysisEngine()

    def analyze_symbol(
        self,
        query: str,
        timeframes: list[str] | tuple[str, ...] | str,
        *,
        weights: dict[str, float] | None = None,
    ) -> MTFResult:
        if isinstance(timeframes, str):
            preset = timeframes if timeframes in MTF_PRESETS else "intraday"
            tfs = list(MTF_PRESETS[preset])
        else:
            preset = "custom"
            tfs = [normalize_timeframe(t) for t in timeframes]
        per_tf: dict[str, AnalysisResult] = {}
        warnings: list[str] = []
        symbol = query
        for tf in tfs:
            try:
                data = self.provider.fetch(query, tf)
                symbol = data.meta.symbol
                per_tf[tf] = self.engine.analyze(data)
            except (DataError, Exception) as exc:
                warnings.append(f"{tf}: unavailable ({exc})")
        if not per_tf:
            raise DataError(f"No timeframe returned usable data for {query!r}.")
        return self.reconcile(symbol, preset, tfs, per_tf, warnings, weights)

    def reconcile(
        self,
        symbol: str,
        preset: str,
        timeframes: list[str],
        per_tf: dict[str, AnalysisResult],
        warnings: list[str] | None = None,
        weights: dict[str, float] | None = None,
    ) -> MTFResult:
        weights = weights or {}
        total = 0.0
        wsum = 0.0
        for tf, res in per_tf.items():
            w = float(weights.get(tf, 1.0))
            total += _VERDICT_NUM.get(res.verdict, 0.0) * w * (0.5 + 0.5 * res.confidence)
            wsum += w
        agreement = total / wsum if wsum else 0.0
        verdicts = {r.verdict for r in per_tf.values() if r.verdict != "insufficient"}
        if not verdicts:
            alignment = "conflicted"
        elif verdicts == {"bullish"}:
            alignment = "aligned_bullish"
        elif verdicts == {"bearish"}:
            alignment = "aligned_bearish"
        elif verdicts <= {"bullish", "neutral"} and agreement > 0.25:
            alignment = "aligned_bullish"
        elif verdicts <= {"bearish", "neutral"} and agreement < -0.25:
            alignment = "aligned_bearish"
        elif "bullish" in verdicts and "bearish" in verdicts:
            alignment = "conflicted"
        else:
            alignment = "mixed"
        if alignment == "conflicted":
            summary_en = ("Timeframes disagree — higher-timeframe trend takes precedence; "
                          "do not trade the lower timeframe against it.")
            summary_fa = "تایم‌فریم‌ها ناهماهنگ‌اند — روند تایم بالاتر اولویت دارد."
        elif alignment == "aligned_bullish":
            summary_en = "Timeframes are aligned bullish — long bias with confirmation."
            summary_fa = "تایم‌فریم‌ها هم‌جهت صعودی‌اند."
        elif alignment == "aligned_bearish":
            summary_en = "Timeframes are aligned bearish — short bias with confirmation."
            summary_fa = "تایم‌فریم‌ها هم‌جهت نزولی‌اند."
        else:
            summary_en = "No clear multi-timeframe edge — wait for alignment."
            summary_fa = "هم‌جهتی مشخصی وجود ندارد — منتظر هماهنگی بمان."
        return MTFResult(
            symbol=symbol, preset=preset, timeframes=timeframes, per_tf=per_tf,
            alignment=alignment, agreement_score=round(agreement, 3),
            summary_en=summary_en, summary_fa=summary_fa,
            warnings=list(warnings or []),
        )


def reconcile_results(results: dict[str, AnalysisResult]) -> MTFResult:
    """Reconcile pre-computed single-TF results (pure function, test-friendly)."""
    analyzer = MultiTimeframeAnalyzer.__new__(MultiTimeframeAnalyzer)
    symbol = next(iter(results.values())).symbol if results else ""
    return analyzer.reconcile(symbol, "custom", list(results), results, [])
