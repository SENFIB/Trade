"""Qt-free UI formatting helpers (numbers, tables, bilingual labels)."""

from __future__ import annotations

from esmairot import BRAND

FA_TREND = {
    "trend_up": "صعودی",
    "trend_down": "نزولی",
    "range": "رنج / خنثی",
    "volatile": "پرنوسان غیرعادی",
    "unknown": "نامشخص",
}

FA_VERDICT = {
    "bullish": "صعودی",
    "bearish": "نزولی",
    "neutral": "خنثی",
    "insufficient": "عدم امکان تحلیل معتبر",
}


def fmt_price(value: float | None) -> str:
    if value is None:
        return "-"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "-"
    if v != v:  # NaN
        return "-"
    av = abs(v)
    if av >= 1000:
        return f"{v:,.2f}"
    if av >= 1:
        return f"{v:,.4f}".rstrip("0").rstrip(".")
    return f"{v:.6f}"


def fmt_pct(value: float | None, signed: bool = True) -> str:
    if value is None:
        return "-"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "-"
    if v != v:
        return "-"
    sign = "+" if (signed and v > 0) else ""
    return f"{sign}{v:.2f}%"


def fmt_num(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "-"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "-"
    if v != v:
        return "-"
    if v == float("inf"):
        return "∞"
    return f"{v:,.{digits}f}"


def verdict_banner(verdict: str, signal: str) -> str:
    return f"{signal}  •  {FA_VERDICT.get(verdict, verdict)}"


def product_title(suffix: str = "") -> str:
    base = f"{BRAND['product']} v{BRAND['version']}"
    return f"{base} — {suffix}" if suffix else base


def evidence_lines(evidence: list[dict], fa: bool = True) -> list[str]:
    lines = []
    for e in evidence:
        text = e.get("text_fa") or e.get("text_en", "")
        if not fa:
            text = e.get("text_en", "")
        lines.append(f"[{e.get('module', '?')}] {text}")
    return lines


def provenance_line(meta: dict) -> str:
    return (
        f"منبع: {meta.get('provider', '?')}  •  دریافت: {str(meta.get('fetched_at', '?'))[:19]}  •  "
        f"آخرین کندل: {str(meta.get('last_bar_at', '?'))[:19]}  •  کندل‌ها: {meta.get('bars', '?')}  •  "
        f"{meta.get('delay_note', '')}"
    )
