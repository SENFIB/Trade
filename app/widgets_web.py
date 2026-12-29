"""TradingView widget viewer: embedded browser when available, else fallback."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PyQt5.QtCore import QUrl
from PyQt5.QtWidgets import (QLabel, QPushButton, QVBoxLayout, QWidget)

try:
    from PyQt5.QtWebEngineWidgets import QWebEngineView

    HAS_WEBENGINE = True
except ImportError:
    QWebEngineView = None  # type: ignore
    HAS_WEBENGINE = False


class TradingViewWidget(QWidget):
    """Shows an official TradingView widget page.

    If QtWebEngine is installed the page renders inside the app; otherwise a
    fallback panel explains the situation and opens the page in the system
    browser (equally official — widgets are web embeds by design).
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._html = ""
        self._tmp: Path | None = None
        if HAS_WEBENGINE:
            self.view = QWebEngineView(self)
            layout.addWidget(self.view)
            self.fallback_label = None
            self.open_btn = None
        else:
            self.view = None
            self.fallback_label = QLabel(self)
            self.fallback_label.setWordWrap(True)
            self.fallback_label.setText(
                "نمایش داخلی TradingView نیازمند نصب PyQtWebEngine است.\n"
                "صفحه رسمی ویجت را در مرورگر سیستم باز کن — همان نمودار رسمی TradingView است.\n\n"
                "The embedded view needs PyQtWebEngine (pip install PyQtWebEngine).\n"
                "Open the official widget page in your browser instead."
            )
            self.open_btn = QPushButton("🌐 باز کردن در مرورگر / Open in browser", self)
            self.open_btn.clicked.connect(self.open_in_browser)
            layout.addWidget(self.fallback_label)
            layout.addWidget(self.open_btn)
            layout.addStretch()

    def set_html(self, html: str) -> None:
        self._html = html
        if self.view is not None:
            self.view.setHtml(html, QUrl("https://www.tradingview.com/"))

    def open_in_browser(self) -> None:
        import webbrowser

        if self._tmp is None:
            fd, name = tempfile.mkstemp(prefix="esmairo-tv-", suffix=".html")
            self._tmp = Path(name)
        self._tmp.write_text(self._html or "<html></html>", encoding="utf-8")
        webbrowser.open(self._tmp.as_uri())
