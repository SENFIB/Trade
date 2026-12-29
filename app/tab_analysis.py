"""AI Analysis tab: the structured 10-section decision report."""

from __future__ import annotations

import json

from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QPushButton,
                             QSplitter, QTextEdit, QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState
from esmairot.analysis_report import report_to_markdown


class AnalysisTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        self._report: dict | None = None

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.headline = QLabel("تحلیل هوشمند — هنوز اجرا نشده")
        self.headline.setStyleSheet("font-size:16px; font-weight:bold;")
        run_btn = QPushButton("🧠 اجرای تحلیل")
        run_btn.clicked.connect(self.run_analysis)
        save_btn = QPushButton("💾 ذخیره گزارش")
        save_btn.clicked.connect(self.save_report)
        bar.addWidget(self.headline, stretch=2)
        bar.addWidget(run_btn)
        bar.addWidget(save_btn)
        layout.addLayout(bar)

        splitter = QSplitter()
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("شواهد موافق:"))
        self.list_for = QListWidget()
        left_layout.addWidget(self.list_for)
        left_layout.addWidget(QLabel("شواهد مخالف / احتیاط:"))
        self.list_against = QListWidget()
        left_layout.addWidget(self.list_against)
        left_layout.addWidget(QLabel("تعارض‌ها و شرایط نامناسب:"))
        self.list_warn = QListWidget()
        left_layout.addWidget(self.list_warn)
        splitter.addWidget(left)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        splitter.addWidget(self.text)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, stretch=1)

    def run_analysis(self) -> None:
        try:
            result, report = self.state.analyze_current()
        except Exception as exc:
            self.ui.status(f"تحلیل ناموفق: {exc}")
            self.headline.setText(f"⚪ عدم امکان تحلیل معتبر: {exc}")
            self.text.setPlainText(
                "تحلیل معتبر ممکن نیست.\n\n"
                f"علت: {exc}\n\n"
                "سیستم به‌جای حدس‌زدن، توقف را اعلام می‌کند. نماد/تایم‌فریم یا اتصال داده را بررسی کن."
            )
            return
        self._report = report
        self.headline.setText(
            f"{report['symbol']} ({report['market']}) — {report['signal']}  •  "
            f"رژیم: {F.FA_TREND.get(report['trend_regime'], report['trend_regime'])}  •  "
            f"اطمینان توافقی: {report['confidence']:.0%}"
        )
        self.list_for.clear()
        self.list_for.addItems(F.evidence_lines(report["evidence_for"]))
        self.list_against.clear()
        self.list_against.addItems(F.evidence_lines(report["evidence_against"]))
        self.list_warn.clear()
        self.list_warn.addItems(report.get("conflicts", []) + report.get("unsuitable_conditions", []))
        self.text.setPlainText(report_to_markdown(report))
        self.ui.status(f"تحلیل کامل شد: {report['symbol']} ({', '.join(report['timeframes'])})")

    def save_report(self) -> None:
        if not self._report:
            self.ui.status("اول تحلیل را اجرا کن.")
            return
        path = self.state.save_report(self._report["report_id"])
        (path.with_suffix(".md")).write_text(
            report_to_markdown(self._report), encoding="utf-8")
        self.ui.status(f"گزارش ذخیره شد: {path.name}")

    def refresh_all(self) -> None:
        self.run_analysis()
