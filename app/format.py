"""Qt-free UI formatting helpers (numbers, tables, bilingual labels).

Persian display (fa digits + Jalali dates) is enabled with
:func:`set_persian_display` — the main window wires it to ``ESMAIRO_LANG``.
"""

from __future__ import annotations

from datetime import datetime

from esmairot import BRAND

try:
    import jdatetime  # type: ignore

    HAS_JDATETIME = True
except ImportError:  # pragma: no cover
    jdatetime = None  # type: ignore
    HAS_JDATETIME = False

_FA_DIGITS_TABLE = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_EN_DIGITS_TABLE = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")

_persian_display = False


def set_persian_display(enabled: bool) -> None:
    """Enable/disable Persian digits + Jalali dates in formatted output."""
    global _persian_display
    _persian_display = bool(enabled)


def persian_display_enabled() -> bool:
    return _persian_display


def to_fa_digits(text: str) -> str:
    return str(text).translate(_FA_DIGITS_TABLE)


def to_en_digits(text: str) -> str:
    return str(text).translate(_EN_DIGITS_TABLE)


def _localize(text: str) -> str:
    return to_fa_digits(text) if _persian_display else text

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
        out = f"{v:,.2f}"
    elif av >= 1:
        out = f"{v:,.4f}".rstrip("0").rstrip(".")
    else:
        out = f"{v:.6f}"
    return _localize(out)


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
    return _localize(f"{sign}{v:.2f}%")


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
    return _localize(f"{v:,.{digits}f}")


def fmt_datetime(iso: str | datetime | None, *, with_time: bool = True) -> str:
    """Format an ISO timestamp for display (Jalali when Persian display is on)."""
    if iso is None:
        return "-"
    try:
        dt = iso if isinstance(iso, datetime) else datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return str(iso)[:19]
    if _persian_display and HAS_JDATETIME:
        try:
            naive = dt.replace(tzinfo=None)
            jd = jdatetime.datetime.fromgregorian(datetime=naive)
            pattern = "%Y/%m/%d %H:%M" if with_time else "%Y/%m/%d"
            return to_fa_digits(jd.strftime(pattern))
        except Exception:
            pass
    pattern = "%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d"
    return _localize(dt.strftime(pattern))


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
        f"منبع: {meta.get('provider', '?')}  •  دریافت: {fmt_datetime(meta.get('fetched_at'))}  •  "
        f"آخرین کندل: {fmt_datetime(meta.get('last_bar_at'))}  •  "
        f"کندل‌ها: {_localize(str(meta.get('bars', '?')))}  •  "
        f"{meta.get('delay_note', '')}"
    )
