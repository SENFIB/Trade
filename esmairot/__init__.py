"""ESMAIRO Trade — independent intelligent market-analysis & paper-trading platform.

This package is fully standalone. It has no shared code, services, accounts,
databases or dependencies with ESMAIRO Assistant or any other project.
"""

from __future__ import annotations

__version__ = "1.0.0"
__product__ = "ESMAIRO Trade"
__slug__ = "esmairo-trade"

BRAND = {
    "product": __product__,
    "slug": __slug__,
    "version": __version__,
    # TradingView(R) is a third-party trademark of TradingView, Inc.
    # ESMAIRO Trade only embeds TradingView's official public widgets and
    # is not affiliated with or endorsed by TradingView.
    "disclaimer_en": (
        "ESMAIRO Trade is an analytical and simulation tool. It is not "
        "financial advice. Paper-trading results are hypothetical and do not "
        "guarantee future performance."
    ),
    "disclaimer_fa": (
        "اسمایرو ترید فقط یک ابزار تحلیلی و شبیه‌سازی است و توصیه مالی محسوب "
        "نمی‌شود. نتایج معاملات آزمایشی فرضی هستند و سود آینده را تضمین نمی‌کنند."
    ),
}
