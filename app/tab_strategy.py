"""Strategy Lab + Backtesting tabs."""

from __future__ import annotations

import json

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout,
                             QLabel, QPushButton, QSpinBox, QTableWidget,
                             QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState
from app.widgets_chart import SeriesPlot
from esmairot.strategy_backtest import BacktestConfig
from esmairot.strategy_library import create_strategy, list_strategies


class StrategyLabTab(QWidget):
    """Inspect strategies, tweak params, preview signals on current data."""

    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("استراتژی:"))
        self.combo = QComboBox()
        self.specs = {s["strategy_id"]: s for s in list_strategies()}
        self.combo.addItems(sorted(self.specs))
        self.combo.currentTextChanged.connect(self._on_strategy)
        preview_btn = QPushButton("👁 پیش‌نمایش سیگنال")
        preview_btn.clicked.connect(self.preview)
        bar.addWidget(self.combo)
        bar.addWidget(preview_btn)
        bar.addStretch()
        layout.addLayout(bar)

        self.desc = QLabel("")
        self.desc.setWordWrap(True)
        layout.addWidget(self.desc)
        layout.addWidget(QLabel("پارامترها (JSON):"))
        self.params_edit = QTextEdit()
        self.params_edit.setMaximumHeight(130)
        layout.addWidget(self.params_edit)
        layout.addWidget(QLabel("نتیجه پیش‌نمایش:"))
        self.result = QLabel("—")
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        layout.addStretch()
        self._on_strategy(self.combo.currentText())

    def _on_strategy(self, sid: str) -> None:
        spec = self.specs.get(sid, {})
        self.desc.setText(
            f"{sid} v{spec.get('version', '?')} — {spec.get('description', '')}")
        self.params_edit.setPlainText(
            json.dumps(spec.get("default_params", {}), ensure_ascii=False, indent=1))

    def current_params(self) -> dict:
        try:
            params = json.loads(self.params_edit.toPlainText() or "{}")
            if not isinstance(params, dict):
                raise ValueError("params must be a JSON object")
            return params
        except Exception as exc:
            self.ui.status(f"پارامتر نامعتبر: {exc}")
            return dict(self.specs[self.combo.currentText()]["default_params"])

    def preview(self) -> None:
        data = self.state.current_data()
        if data is None:
            self.ui.status("اول داده را بارگذاری کن.")
            return
        try:
            strategy = create_strategy(self.combo.currentText(), self.current_params())
            pos = strategy.generate(data.df).fillna(0).astype(int)
        except Exception as exc:
            self.ui.status(f"خطای استراتژی: {exc}")
            return
        flips = int((pos.diff().fillna(0) != 0).sum())
        long_pct = float((pos == 1).mean() * 100)
        short_pct = float((pos == -1).mean() * 100)
        self.result.setText(
            f"کندل‌ها: {len(pos)} • تغییر وضعیت: {flips} • "
            f"لانگ: {long_pct:.1f}% • شورت: {short_pct:.1f}% • وضعیت فعلی: {int(pos.iloc[-1])}\n"
            f"نسخه: {strategy.version} • {strategy.description}"
        )
        self.ui.status("پیش‌نمایش سیگنال کامل شد.")


class BacktestWorker(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, state: AppState, sid: str, params: dict, config: BacktestConfig):
        super().__init__()
        self.state = state
        self.sid = sid
        self.params = params
        self.config = config

    def run(self) -> None:
        try:
            self.done.emit(self.state.run_backtest(self.sid, self.params, self.config))
        except Exception as exc:
            self.failed.emit(str(exc))


class BacktestTab(QWidget):
    def __init__(self, state: AppState, ui, lab: StrategyLabTab):
        super().__init__()
        self.state = state
        self.ui = ui
        self.lab = lab
        self.worker: BacktestWorker | None = None
        self._result = None

        layout = QVBoxLayout(self)
        grid = QHBoxLayout()
        grid.addWidget(QLabel("سهم آموزش:"))
        self.train = QDoubleSpinBox()
        self.train.setRange(0.5, 1.0)
        self.train.setSingleStep(0.05)
        self.train.setValue(0.7)
        grid.addWidget(self.train)
        grid.addWidget(QLabel("حجم موقعیت %:"))
        self.pos_pct = QDoubleSpinBox()
        self.pos_pct.setRange(1, 100)
        self.pos_pct.setValue(100)
        grid.addWidget(self.pos_pct)
        grid.addWidget(QLabel("کارمزد bps:"))
        self.comm = QDoubleSpinBox()
        self.comm.setRange(0, 100)
        self.comm.setValue(5)
        grid.addWidget(self.comm)
        grid.addWidget(QLabel("لغزش bps:"))
        self.slip = QDoubleSpinBox()
        self.slip.setRange(0, 100)
        self.slip.setValue(2)
        grid.addWidget(self.slip)
        self.shorts = QCheckBox("شورت مجاز")
        grid.addWidget(self.shorts)
        run_btn = QPushButton("▶ اجرای بک‌تست")
        run_btn.clicked.connect(self.run)
        save_btn = QPushButton("💾 ذخیره نتیجه")
        save_btn.clicked.connect(self.save)
        grid.addWidget(run_btn)
        grid.addWidget(save_btn)
        grid.addStretch()
        layout.addLayout(grid)

        self.summary = QLabel("—")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-size:13px;")
        layout.addWidget(self.summary)

        mid = QHBoxLayout()
        self.equity_plot = SeriesPlot("Equity curve (simulated)")
        mid.addWidget(self.equity_plot)
        self.trades = QTableWidget(0, 6)
        self.trades.setHorizontalHeaderLabels(
            ["خروج", "جهت", "ورود", "خروج‌قیمت", "سود خالص", "دلیل"])
        self.trades.setEditTriggers(QTableWidget.NoEditTriggers)
        mid.addWidget(self.trades)
        layout.addLayout(mid, stretch=1)

        self.warnings = QLabel("")
        self.warnings.setWordWrap(True)
        self.warnings.setStyleSheet("color:#ffab70;")
        layout.addWidget(self.warnings)

    def run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        sid = self.lab.combo.currentText()
        params = self.lab.current_params()
        config = BacktestConfig(
            starting_balance=self.state.settings.paper.starting_balance,
            commission_bps=self.comm.value(), slippage_bps=self.slip.value(),
            position_pct=self.pos_pct.value(), allow_short=self.shorts.isChecked(),
            train_fraction=self.train.value(),
        )
        self.ui.status(f"در حال اجرای بک‌تست {sid}...")
        self.worker = BacktestWorker(self.state, sid, params, config)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(lambda e: self.ui.status(f"خطای بک‌تست: {e}"))
        self.worker.start()

    def _on_done(self, res) -> None:
        self._result = res
        full, test, bench = res.full, res.test, res.benchmark
        lines = [
            f"استراتژی: {res.strategy_id} v{res.strategy_version} • معاملات: {full.get('trades')} • "
            f"وین‌ریت: {F.fmt_num(full.get('win_rate_pct'), 1)}% • "
            f"بازده کل: {F.fmt_pct(full.get('total_return_pct'))} • "
            f"پرافیت‌فکتور: {F.fmt_num(full.get('profit_factor'))} • "
            f"حداکثر افت: {F.fmt_pct(full.get('drawdown', {}).get('max_drawdown_pct'), signed=False)}",
        ]
        if test:
            lines.append(
                f"TEST (مهم): بازده {F.fmt_pct(test.get('total_return_pct'))} • "
                f"معاملات {test.get('trades')} • وین‌ریت {F.fmt_num(test.get('win_rate_pct'), 1)}%  |  "
                f"TRAIN: بازده {F.fmt_pct(res.train.get('total_return_pct'))}"
            )
        if bench:
            lines.append(
                f"بنچمارک (buy&hold): {F.fmt_pct(bench.get('total_return_pct'))} • "
                f"اختلاف: {F.fmt_pct(full.get('excess_vs_benchmark_pct'))}"
            )
        self.summary.setText("\n".join(lines))
        self.equity_plot.set_series({"equity": res.equity_curve})
        self.trades.setRowCount(0)
        for t in res.trades[-200:]:
            r = self.trades.rowCount()
            self.trades.insertRow(r)
            self.trades.setItem(r, 0, QTableWidgetItem(str(t.get("closed_at", ""))[:16]))
            self.trades.setItem(r, 1, QTableWidgetItem(t.get("side", "")))
            self.trades.setItem(r, 2, QTableWidgetItem(F.fmt_price(t.get("filled_entry"))))
            self.trades.setItem(r, 3, QTableWidgetItem(F.fmt_price(t.get("exit_price"))))
            self.trades.setItem(r, 4, QTableWidgetItem(F.fmt_num(t.get("pnl_net"))))
            self.trades.setItem(r, 5, QTableWidgetItem(t.get("exit_reason", "")))
        self.warnings.setText("⚠️ " + " | ".join(res.warnings))
        self.ui.status("بک‌تست کامل شد — قضاوت بر اساس متریک‌های TEST.")

    def save(self) -> None:
        if not self._result:
            self.ui.status("اول بک‌تست را اجرا کن.")
            return
        path = self.state.save_backtest(self._result)
        self.ui.status(f"نتیجه بک‌تست ذخیره شد: {path.name}")
