"""TradingView Charts tab: official widgets for the current symbol."""

from __future__ import annotations

from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                             QWidget)

from app.state import AppState
from app.widgets_web import TradingViewWidget
from esmairot.tradingview_widgets import (advanced_chart_html,
                                          market_overview_html, screener_html,
                                          to_tradingview_symbol)


class TVChartsTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        self.mode = "chart"

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.info = QLabel("")
        chart_btn = QPushButton("📈 نمودار پیشرفته")
        overview_btn = QPushButton("🧭 نمای بازار")
        screener_btn = QPushButton("🔎 غربالگر")
        browser_btn = QPushButton("🌐 باز در مرورگر")
        chart_btn.clicked.connect(lambda: self.show("chart"))
        overview_btn.clicked.connect(lambda: self.show("overview"))
        screener_btn.clicked.connect(lambda: self.show("screener"))
        browser_btn.clicked.connect(self.view_open_browser)
        bar.addWidget(self.info, stretch=2)
        bar.addWidget(chart_btn)
        bar.addWidget(overview_btn)
        bar.addWidget(screener_btn)
        bar.addWidget(browser_btn)
        layout.addLayout(bar)

        note = QLabel(
            "ویجت‌های رسمی TradingView — برای کار در کنار TradingView Web/Desktop. "
            "داده نمایشی متعلق به فید TradingView است و ورودی موتور تحلیل ما نیست؛ "
            "موتور تحلیل از فیدهای OHLCV معتبر (Yahoo/Stooq) استفاده می‌کند."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#8b949e; font-size:11px;")
        layout.addWidget(note)

        self.viewer = TradingViewWidget()
        layout.addWidget(self.viewer, stretch=1)

    def view_open_browser(self) -> None:
        self.show(self.mode)
        self.viewer.open_in_browser()

    def show(self, mode: str) -> None:
        self.mode = mode
        data = self.state.current_data()
        symbol = data.meta.symbol if data else self.state.symbol_query
        tf = self.state.timeframe
        tv_symbol = to_tradingview_symbol(symbol)
        self.info.setText(f"نماد TradingView: {tv_symbol}  •  تایم‌فریم: {tf}")
        try:
            if mode == "chart":
                self.viewer.set_html(advanced_chart_html(symbol, tf))
            elif mode == "overview":
                self.viewer.set_html(market_overview_html())
            else:
                self.viewer.set_html(screener_html())
        except Exception as exc:
            self.ui.status(f"خطا در ساخت ویجت TradingView: {exc}")

    def refresh_all(self) -> None:
        self.show(self.mode)
