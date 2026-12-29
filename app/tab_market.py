"""Market Overview tab: watchlist scanner + TradingView ticker tape."""

from __future__ import annotations

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout,
                             QWidget)

from app import format as F
from app.state import AppState
from app.widgets_web import TradingViewWidget
from esmairot.tradingview_widgets import ticker_tape_html as _tape_html  # noqa: F401


class ScanWorker(QThread):
    row_ready = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, state: AppState, symbols: list[str]):
        super().__init__()
        self.state = state
        self.symbols = symbols

    def run(self) -> None:
        for query in self.symbols:
            try:
                data = self.state.provider.fetch(query, "1d")
                result = self.state.engine.analyze(data)
                day_chg = (data.df["close"].iloc[-1] / data.df["close"].iloc[-2] - 1) * 100
                self.row_ready.emit({
                    "query": query, "symbol": data.meta.symbol,
                    "price": result.price, "change": day_chg,
                    "rsi": result.indicator_snapshot.get("rsi"),
                    "verdict": result.verdict, "signal": result.signal_label,
                    "score": result.score, "source": data.meta.provider,
                })
            except Exception as exc:
                self.row_ready.emit({"query": query, "error": str(exc)})
        self.finished.emit()


class MarketTab(QWidget):
    COLUMNS = ["نماد", "قیمت", "تغییر روزانه", "RSI", "سیگنال", "امتیاز", "منبع"]

    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        self.worker: ScanWorker | None = None

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("افزودن نماد به واچ‌لیست (Enter)")
        self.input.returnPressed.connect(self._add_symbol)
        add_btn = QPushButton("➕ افزودن")
        add_btn.clicked.connect(self._add_symbol)
        scan_btn = QPushButton("🔄 اسکن بازار (روزانه)")
        scan_btn.clicked.connect(self.scan)
        open_btn = QPushButton("↗️ باز کردن نماد منتخب در داشبورد")
        open_btn.clicked.connect(self._open_selected)
        bar.addWidget(self.input)
        bar.addWidget(add_btn)
        bar.addWidget(scan_btn)
        bar.addWidget(open_btn)
        layout.addLayout(bar)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(self.COLUMNS)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, stretch=3)

        layout.addWidget(QLabel("نوار زنده TradingView (فید رسمی TradingView):"))
        self.tape = TradingViewWidget()
        self.tape.setMinimumHeight(110)
        self.tape.setMaximumHeight(150)
        layout.addWidget(self.tape, stretch=1)
        self._load_tape()

    def _load_tape(self) -> None:
        from esmairot.tradingview_widgets import ticker_tape_html as tape_html

        try:
            self.tape.set_html(tape_html())
        except Exception:
            pass

    def _add_symbol(self) -> None:
        query = self.input.text().strip()
        if query and query not in self.state.watchlist:
            self.state.watchlist.append(query)
            self.input.clear()
            self.ui.status(f"به واچ‌لیست اضافه شد: {query}")

    def _open_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item:
            self.state.symbol_query = item.data(Qt.UserRole) or item.text()
            self.ui.reload_data()
            self.ui.goto_tab(0)

    def scan(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.table.setRowCount(0)
        self.ui.status("در حال اسکن واچ‌لیست (داده روزانه)...")
        self.worker = ScanWorker(self.state, list(self.state.watchlist))
        self.worker.row_ready.connect(self._on_row)
        self.worker.finished.connect(lambda: self.ui.status("اسکن کامل شد."))
        self.worker.start()

    def _on_row(self, row: dict) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        if "error" in row:
            self.table.setItem(r, 0, QTableWidgetItem(row["query"]))
            self.table.setItem(r, 1, QTableWidgetItem(f"خطا: {row['error'][:60]}"))
            return
        q = QTableWidgetItem(row["query"])
        q.setData(Qt.UserRole, row["query"])
        self.table.setItem(r, 0, q)
        self.table.setItem(r, 1, QTableWidgetItem(F.fmt_price(row["price"])))
        self.table.setItem(r, 2, QTableWidgetItem(F.fmt_pct(row["change"])))
        self.table.setItem(r, 3, QTableWidgetItem(F.fmt_num(row["rsi"], 1)))
        self.table.setItem(r, 4, QTableWidgetItem(row["signal"]))
        self.table.setItem(r, 5, QTableWidgetItem(f"{row['score']:+.2f}"))
        self.table.setItem(r, 6, QTableWidgetItem(row["source"]))
