"""Indicators tab: value table + RSI/MACD/volume subplots."""

from __future__ import annotations

from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QSplitter, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState
from app.widgets_chart import SeriesPlot
from esmairot.ind_oscillators import rsi
from esmairot.ind_trend import macd
from esmairot.ind_volatility import bollinger

GROUPS = [
    ("روند / Trend", ["ema20", "ema50", "sma50", "sma200", "macd", "macd_signal",
                      "macd_hist", "adx", "plus_di", "minus_di", "st_direction"]),
    ("مومنتوم / Momentum", ["rsi", "stoch_k", "stoch_d", "cci", "williams", "mfi"]),
    ("نوسان / Volatility", ["bb_mid", "bb_upper", "bb_lower", "bb_width", "bb_pctb",
                            "atr", "atr_pct", "atr_z", "volatility"]),
    ("حجم / Volume", ["volume_ratio", "volume_z", "cmf", "vwap", "obv_slope"]),
]


class IndicatorsTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        layout = QVBoxLayout(self)
        self.headline = QLabel("اندیکاتورها")
        self.headline.setStyleSheet("font-size:16px; font-weight:bold;")
        layout.addWidget(self.headline)

        splitter = QSplitter()
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["گروه", "اندیکاتور", "مقدار"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        splitter.addWidget(self.table)

        plots = QWidget()
        plots_layout = QVBoxLayout(plots)
        plots_layout.setContentsMargins(0, 0, 0, 0)
        self.rsi_plot = SeriesPlot("RSI (14)")
        self.macd_plot = SeriesPlot("MACD")
        self.vol_plot = SeriesPlot("Volume ratio")
        plots_layout.addWidget(self.rsi_plot)
        plots_layout.addWidget(self.macd_plot)
        plots_layout.addWidget(self.vol_plot)
        splitter.addWidget(plots)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, stretch=1)

    def refresh_all(self) -> None:
        data = self.state.current_data()
        if data is None:
            return
        df = data.df
        try:
            snap = self.state.engine._compute_indicators(df)
        except Exception as exc:
            self.ui.status(f"خطای اندیکاتور: {exc}")
            return
        self.headline.setText(f"اندیکاتورها — {data.meta.symbol} ({data.meta.timeframe})")
        self.table.setRowCount(0)
        for group, keys in GROUPS:
            for key in keys:
                r = self.table.rowCount()
                self.table.insertRow(r)
                self.table.setItem(r, 0, QTableWidgetItem(group))
                self.table.setItem(r, 1, QTableWidgetItem(key))
                val = snap.get(key)
                if key == "st_direction":
                    txt = "صعودی 🟢" if val == 1 else ("نزولی 🔴" if val == -1 else "-")
                else:
                    txt = F.fmt_num(val, 3)
                self.table.setItem(r, 2, QTableWidgetItem(txt))
        tail = df.tail(200)
        self.rsi_plot.set_series({"rsi": rsi(tail["close"]).fillna(50).tolist()},
                                 bands=[70, 30])
        m = macd(tail["close"]).fillna(0)
        self.macd_plot.set_series({"macd": m["macd"].tolist(),
                                   "signal": m["macd_signal"].tolist()})
        vr = (tail["volume"] / tail["volume"].rolling(20).mean()).fillna(1)
        self.vol_plot.set_series({"volume_ratio": vr.tolist()}, bands=[1.0])
