"""Multi-Timeframe Analysis tab."""

from __future__ import annotations

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from app import format as F
from app.state import AppState
from esmairot.utils_timeframes import MTF_PRESETS


class MTFWorker(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, state: AppState, preset: str):
        super().__init__()
        self.state = state
        self.preset = preset

    def run(self) -> None:
        try:
            self.done.emit(self.state.analyze_mtf(self.preset))
        except Exception as exc:
            self.failed.emit(str(exc))


class MTFTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        self.worker: MTFWorker | None = None

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("پریست:"))
        self.preset = QComboBox()
        self.preset.addItems(list(MTF_PRESETS))
        self.preset.setCurrentText("intraday")
        run_btn = QPushButton("🔍 تحلیل چندتایم‌فریمه")
        run_btn.clicked.connect(self.run)
        bar.addWidget(self.preset)
        bar.addWidget(run_btn)
        bar.addStretch()
        layout.addLayout(bar)

        self.banner = QLabel("—")
        self.banner.setStyleSheet("font-size:16px; font-weight:bold;")
        self.banner.setWordWrap(True)
        layout.addWidget(self.banner)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["تایم‌فریم", "سیگنال", "امتیاز", "اطمینان", "رژیم", "قیمت"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)

        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)

    def run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.ui.status("در حال تحلیل چندتایم‌فریمه...")
        self.worker = MTFWorker(self.state, self.preset.currentText())
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(lambda e: self.ui.status(f"خطای MTF: {e}"))
        self.worker.start()

    def _on_done(self, mtf) -> None:
        fa_map = {"aligned_bullish": "🟢 هم‌جهت صعودی", "aligned_bearish": "🔴 هم‌جهت نزولی",
                  "mixed": "⚪ بدون اجماع", "conflicted": "🟡 متعارض — احتیاط"}
        self.banner.setText(
            f"{mtf.symbol} — {fa_map.get(mtf.alignment, mtf.alignment)}  "
            f"(توافق: {mtf.agreement_score:+.2f})\n{mtf.summary_fa}")
        self.table.setRowCount(0)
        for tf in mtf.timeframes:
            res = mtf.per_tf.get(tf)
            if res is None:
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(tf))
            self.table.setItem(r, 1, QTableWidgetItem(res.signal_label))
            self.table.setItem(r, 2, QTableWidgetItem(f"{res.score:+.2f}"))
            self.table.setItem(r, 3, QTableWidgetItem(f"{res.confidence:.0%}"))
            self.table.setItem(r, 4, QTableWidgetItem(F.FA_TREND.get(res.trend_regime, res.trend_regime)))
            self.table.setItem(r, 5, QTableWidgetItem(F.fmt_price(res.price)))
        warns = list(mtf.warnings)
        for tf, res in mtf.per_tf.items():
            warns += [f"{tf}: {c}" for c in res.conflicts]
        self.detail.setText("هشدارها: " + (" | ".join(warns) if warns else "—"))
        self.ui.status(f"تحلیل چندتایم‌فریمه کامل شد: {mtf.alignment}")

    def refresh_all(self) -> None:
        self.run()
