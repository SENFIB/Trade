"""Structured decision reports (10 required sections, EN+FA, JSON/Markdown)."""

from __future__ import annotations

from datetime import datetime, timezone

from . import BRAND
from .analysis_engine import AnalysisResult
from .analysis_mtf import MTFResult
from .analysis_scenarios import build_scenarios
from .data_models import DataMeta


def build_report(
    result: AnalysisResult,
    meta: DataMeta,
    mtf: MTFResult | None = None,
) -> dict:
    """Assemble the 10-section structured report dict."""
    bullish, bearish = build_scenarios(result)
    analyzed_at = datetime.now(timezone.utc)
    levels = result.levels or {}
    zones = []
    for z in (levels.get("supports", []) or []) + (levels.get("resistances", []) or []):
        zones.append({"low": z["low"], "high": z["high"], "kind": z["kind"],
                      "touches": z.get("touches", 1)})
    key_zones = sorted(zones, key=lambda z: abs((z["low"] + z["high"]) / 2 - result.price))[:6]

    if result.verdict == "insufficient":
        risks = ["Insufficient or unreliable data — no valid analysis possible.",
                 *result.unsuitable]
        risks_fa = ["داده کافی یا معتبر نیست — تحلیل معتبر ممکن نیست."]
    else:
        risks = [
            "Signals can conflict; this report lists both sides instead of hiding them.",
            "Levels are probabilistic reaction zones, not guarantees.",
            "News shocks, gaps and liquidity droughts can invalidate any technical setup.",
            *result.unsuitable,
            *result.conflicts,
        ]
        risks_fa = [
            "سیگنال‌ها ممکن است متعارض باشند؛ هر دو سمت گزارش شده است.",
            "سطوح، نواحی احتمالی واکنش‌اند نه تضمین.",
            "اخبار ناگهانی و کمبود نقدشوندگی هر تحلیلی را باطل می‌کند.",
        ]

    return {
        "product": BRAND["product"],
        "version": BRAND["version"],
        # 1. symbol & market
        "symbol": result.symbol,
        "market": result.market,
        # 2. timeframes
        "timeframes": mtf.timeframes if mtf else [result.timeframe],
        "mtf_alignment": mtf.alignment if mtf else None,
        "mtf_agreement": mtf.agreement_score if mtf else None,
        # 3. trend state
        "trend_regime": result.trend_regime,
        "verdict": result.verdict,
        "signal": result.signal_label,
        "score": result.score,
        "confidence": result.confidence,  # agreement-derived, capped — not a win rate
        # 4. key evidence
        "evidence_for": [e.to_dict() for e in result.evidence_for],
        "evidence_against": [e.to_dict() for e in result.evidence_against],
        # 5-6. scenarios
        "bullish_scenario": bullish.to_dict(),
        "bearish_scenario": bearish.to_dict(),
        # 7. key price zones
        "key_zones": key_zones,
        "supports": levels.get("supports", []),
        "resistances": levels.get("resistances", []),
        # 8. confirm / invalidate
        "confirmation_rules": [
            "Scenario triggers only on the stated break/hold with volume confirmation.",
            "Invalidation is decisive: exit the idea when the level fails, do not average down.",
        ],
        # 9. risks & unknowns
        "risks": risks,
        "risks_fa": risks_fa,
        "conflicts": list(result.conflicts),
        "unsuitable_conditions": list(result.unsuitable),
        # 10. time & validity
        "analyzed_at": analyzed_at.isoformat(),
        "data_source": meta.provider,
        "data_fetched_at": meta.fetched_at.isoformat(),
        "last_bar_at": meta.last_bar_at.isoformat() if meta.last_bar_at else None,
        "bars": meta.bars,
        "data_delay_note": meta.delay_note,
        "price_at_analysis": result.price,
        "disclaimer_en": BRAND["disclaimer_en"],
        "disclaimer_fa": BRAND["disclaimer_fa"],
        "indicator_snapshot": dict(result.indicator_snapshot),
    }


def report_to_markdown(report: dict) -> str:
    """Render the report as readable Markdown (EN with FA summary)."""
    L: list[str] = []
    L.append(f"# {report['product']} — Analysis Report")
    L.append("")
    L.append(f"**Symbol:** `{report['symbol']}` ({report['market']})  |  "
             f"**Timeframes:** {', '.join(report['timeframes'])}")
    L.append(f"**Verdict:** {report['signal']}  |  **Regime:** `{report['trend_regime']}`  |  "
             f"**Score:** {report['score']}  |  **Confidence:** {report['confidence']:.0%} "
             f"(agreement-based, not a win rate)")
    if report.get("mtf_alignment"):
        L.append(f"**MTF:** {report['mtf_alignment']} (agreement {report['mtf_agreement']:+.2f})")
    L.append("")
    L.append("## Key evidence (for)")
    for e in report["evidence_for"][:12]:
        L.append(f"- [{e['module']}] {e['text_en']}")
    L.append("")
    L.append("## Evidence against / counterpoints")
    for e in report["evidence_against"][:12]:
        L.append(f"- [{e['module']}] {e['text_en']}")
    L.append("")
    for key in ("bullish_scenario", "bearish_scenario"):
        s = report[key]
        L.append(f"## {s['title_en']} (weight: {s['probability']})")
        L.append(f"- **Trigger:** {s['trigger_en']}")
        L.append(f"- **Targets:** {', '.join(f'{t:,.2f}' for t in s['targets'])}")
        L.append(f"- **Invalidation:** {s['invalidation']}")
        for n in s["notes_en"]:
            L.append(f"- _{n}_")
        L.append("")
    L.append("## Key price zones")
    for z in report["key_zones"]:
        L.append(f"- {z['kind']}: {z['low']:,.2f} – {z['high']:,.2f} (touches: {z['touches']})")
    L.append("")
    L.append("## Risks & unknowns")
    for r in report["risks"]:
        L.append(f"- ⚠️ {r}")
    L.append("")
    L.append("## Data provenance & validity")
    L.append(f"- Source: `{report['data_source']}` | fetched: {report['data_fetched_at']} | "
             f"last bar: {report['last_bar_at']} | bars: {report['bars']}")
    L.append(f"- Note: {report['data_delay_note']}")
    L.append(f"- Analyzed at (UTC): {report['analyzed_at']} | price: {report['price_at_analysis']:,.4f}")
    L.append("")
    L.append(f"> {report['disclaimer_en']}")
    L.append(f"> {report['disclaimer_fa']}")
    return "\n".join(L) + "\n"
