"""Paper Trading + Trade History tabs (simulation only, never real money)."""

from __future__ import annotations

import uuid

from PyQt5.QtWidgets import (QComboBox, QDoubleSpinBox, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState
from app.widgets_chart import SeriesPlot
from esmairot.utils_errors import OrderError, RiskRejectedError


class PaperTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        layout = QVBoxLayout(self)
        self.account_bar = QLabel("")
        self.account_bar.setStyleSheet("font-size:14px; font-weight:bold;")
        layout.addWidget(self.account_bar)

        form = QHBoxLayout()
        self.side = QComboBox()
        self.side.addItems(["long", "short"])
        self.entry = QDoubleSpinBox()
        self.entry.setRange(0.0001, 10_000_000)
        self.entry.setDecimals(4)
        self.sl = QDoubleSpinBox()
        self.sl.setRange(0.0001, 10_000_000)
        self.sl.setDecimals(4)
        self.tp = QDoubleSpinBox()
        self.tp.setRange(0.0001, 10_000_000)
        self.tp.setDecimals(4)
        self.qty = QDoubleSpinBox()
        self.qty.setRange(0, 10_000_000_000)
        self.qty.setDecimals(6)
        self.qty.setSpecialValueText("خودکار (بر اساس ریسک)")
        self.strategy_tag = QLineEdit()
        self.strategy_tag.setPlaceholderText("برچسب استراتژی (اختیاری)")
        for label, widget in [("جهت:", self.side), ("ورود:", self.entry),
                              ("حد ضرر:", self.sl), ("حد سود:", self.tp),
                              ("مقدار:", self.qty)]:
            form.addWidget(QLabel(label))
            form.addWidget(widget)
        form.addWidget(self.strategy_tag)
        layout.addLayout(form)

        btns = QHBoxLayout()
        use_btn = QPushButton("🎯 استفاده از قیمت فعلی")
        use_btn.clicked.connect(self.use_current_price)
        place_btn = QPushButton("✅ ثبت معامله آزمایشی")
        place_btn.clicked.connect(self.place)
        sweep_btn = QPushButton("🔄 به‌روزرسانی با قیمت فعلی (فعال‌سازی حدها)")
        sweep_btn.clicked.connect(self.sweep)
        pause_btn = QPushButton("⏸ توقف / ▶ ادامه شبیه‌سازی")
        pause_btn.clicked.connect(self.toggle_pause)
        reset_btn = QPushButton("🧹 شروع مجدد (ریست)")
        reset_btn.clicked.connect(self.reset)
        export_btn = QPushButton("📤 خروجی صورت‌حساب")
        export_btn.clicked.connect(self.export)
        for b in (use_btn, place_btn, sweep_btn, pause_btn, reset_btn, export_btn):
            btns.addWidget(b)
        btns.addStretch()
        layout.addLayout(btns)

        self.decision = QLabel("—")
        self.decision.setWordWrap(True)
        layout.addWidget(self.decision)

        layout.addWidget(QLabel("موقعیت‌های باز:"))
        self.open_table = QTableWidget(0, 8)
        self.open_table.setHorizontalHeaderLabels(
            ["شناسه", "نماد", "جهت", "مقدار", "ورود", "حد ضرر", "حد سود", "کارمزد"])
        self.open_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.open_table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.open_table)

        close_bar = QHBoxLayout()
        self.exit_price = QDoubleSpinBox()
        self.exit_price.setRange(0.0001, 10_000_000)
        self.exit_price.setDecimals(4)
        close_btn = QPushButton("❌ بستن موقعیت منتخب")
        close_btn.clicked.connect(self.close_selected)
        cancel_btn = QPushButton("🚫 لغو موقعیت منتخب")
        cancel_btn.clicked.connect(self.cancel_selected)
        close_bar.addWidget(QLabel("قیمت خروج:"))
        close_bar.addWidget(self.exit_price)
        close_bar.addWidget(close_btn)
        close_bar.addWidget(cancel_btn)
        close_bar.addStretch()
        layout.addLayout(close_bar)
        self.refresh_all()

    # ------------------------------------------------------------------ slots
    def account(self):
        return self.state.account

    def use_current_price(self) -> None:
        data = self.state.current_data()
        if data is None:
            self.ui.status("اول داده را بارگذاری کن.")
            return
        px = float(data.df["close"].iloc[-1])
        self.entry.setValue(px)
        self.exit_price.setValue(px)
        try:
            snap = self.state.engine._compute_indicators(data.df)
            atr_v = snap.get("atr") or px * 0.01
        except Exception:
            atr_v = px * 0.01
        if self.side.currentText() == "long":
            self.sl.setValue(max(0.0001, px - 2 * atr_v))
            self.tp.setValue(px + 3 * atr_v)
        else:
            self.sl.setValue(px + 2 * atr_v)
            self.tp.setValue(max(0.0001, px - 3 * atr_v))

    def _market_context(self) -> dict:
        data = self.state.current_data()
        ctx: dict = {}
        if data is not None:
            try:
                snap = self.state.engine._compute_indicators(data.df)
                ctx = {"atr": snap.get("atr"), "atr_z": snap.get("atr_z", 0) or 0,
                       "volume_ratio": snap.get("volume_ratio", 1) or 1}
            except Exception:
                pass
        return ctx

    def place(self) -> None:
        data = self.state.current_data()
        symbol = data.meta.symbol if data else self.state.symbol_query
        oid = f"ord-{uuid.uuid4().hex[:10]}"
        try:
            order = self.account().place_order(
                symbol=symbol, side=self.side.currentText(),
                entry=self.entry.value(), stop_loss=self.sl.value(),
                take_profit=self.tp.value() or None,
                quantity=self.qty.value() or None,
                client_order_id=oid, strategy=self.strategy_tag.text().strip(),
                market_context=self._market_context(),
            )
        except RiskRejectedError as exc:
            self.decision.setText(f"⛔ رد شد توسط مدیریت ریسک:\n{exc}")
            self.decision.setStyleSheet("color:#ff5252;")
            self.ui.status("معامله آزمایشی رد شد (مدیریت ریسک).")
            self.refresh_all()
            return
        except (OrderError, ValueError) as exc:
            self.decision.setText(f"⛔ خطا: {exc}")
            self.decision.setStyleSheet("color:#ff5252;")
            return
        self.decision.setText(
            f"✅ ثبت شد: {order.client_order_id} {order.side} {order.symbol} "
            f"مقدار={F.fmt_num(order.quantity, 4)} ورود={F.fmt_price(order.filled_entry)}")
        self.decision.setStyleSheet("color:#00e676;")
        self.state.save_account()
        self.refresh_all()

    def selected_order_id(self) -> str | None:
        """Order id from the current row, falling back to the selection.

        (``selectRow`` does not reliably move *current* on every platform.)
        """
        row = self.open_table.currentRow()
        if row < 0:
            selected = self.open_table.selectionModel().selectedRows()
            if selected:
                row = selected[0].row()
        if row < 0 or row >= self.open_table.rowCount():
            return None
        item = self.open_table.item(row, 0)
        return item.text() if item else None

    def close_selected(self) -> None:
        oid = self.selected_order_id()
        if oid is None:
            self.decision.setText("⛔ اول یک موقعیت را در جدول انتخاب کن.")
            self.decision.setStyleSheet("color:#ffab70;")
            return
        try:
            trade = self.account().close_order(oid, self.exit_price.value(), "manual")
            self.decision.setText(
                f"بسته شد: {oid} با سود خالص {F.fmt_num(trade.pnl_net)}")
            self.decision.setStyleSheet("")
        except OrderError as exc:
            self.decision.setText(f"⛔ {exc}")
        self.state.save_account()
        self.refresh_all()

    def cancel_selected(self) -> None:
        oid = self.selected_order_id()
        if oid is None:
            self.ui.status("اول یک موقعیت را در جدول انتخاب کن.")
            return
        try:
            self.account().cancel_order(oid)
            self.ui.status(f"لغو شد: {oid}")
        except OrderError as exc:
            self.ui.status(str(exc))
        self.state.save_account()
        self.refresh_all()

    def sweep(self) -> None:
        data = self.state.current_data()
        if data is None:
            return
        last = data.df.iloc[-1]
        closed = self.account().update_market(
            data.meta.symbol, float(last["high"]), float(last["low"]), float(last["close"]))
        self.ui.status(f"{len(closed)} موقعیت با حد ضرر/سود بسته شد.")
        self.state.save_account()
        self.refresh_all()

    def toggle_pause(self) -> None:
        acc = self.account()
        acc.resume() if acc.paused else acc.pause()
        self.refresh_all()

    def reset(self) -> None:
        self.account().reset()
        self.state.save_account()
        self.ui.status("شبیه‌سازی ریست شد.")
        self.refresh_all()

    def export(self) -> None:
        path = self.state.export_account()
        self.ui.status(f"صورت‌حساب ذخیره شد: {path.name}")

    def refresh_all(self) -> None:
        s = self.state.paper_summary()
        acc = self.account()
        state_txt = "⏸ متوقف" if acc.paused else "▶ فعال"
        self.account_bar.setText(
            f"💰 موجودی: {F.fmt_num(s['equity'])} {acc.settings.base_currency} ({state_txt})  •  "
            f"نقد: {F.fmt_num(s['cash'])}  •  باز: {s['open_positions']}  •  "
            f"ریسک باز: {F.fmt_num(s['open_risk'])}  •  "
            f"بازده: {F.fmt_pct(s['total_return_pct'])}")
        self.open_table.setRowCount(0)
        for o in acc.open_orders.values():
            r = self.open_table.rowCount()
            self.open_table.insertRow(r)
            self.open_table.setItem(r, 0, QTableWidgetItem(o.client_order_id))
            self.open_table.setItem(r, 1, QTableWidgetItem(o.symbol))
            self.open_table.setItem(r, 2, QTableWidgetItem(o.side))
            self.open_table.setItem(r, 3, QTableWidgetItem(F.fmt_num(o.quantity, 4)))
            self.open_table.setItem(r, 4, QTableWidgetItem(F.fmt_price(o.filled_entry)))
            self.open_table.setItem(r, 5, QTableWidgetItem(F.fmt_price(o.stop_loss)))
            self.open_table.setItem(r, 6, QTableWidgetItem(F.fmt_price(o.take_profit)))
            self.open_table.setItem(r, 7, QTableWidgetItem(F.fmt_num(o.fees_paid)))


class HistoryTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        layout = QVBoxLayout(self)
        self.summary = QLabel("—")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-size:13px;")
        layout.addWidget(self.summary)

        mid = QHBoxLayout()
        self.equity_plot = SeriesPlot("Equity curve (paper)")
        mid.addWidget(self.equity_plot)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["شناسه", "نماد", "جهت", "مقدار", "ورود", "خروج", "سود خالص", "دلیل"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        mid.addWidget(self.table)
        layout.addLayout(mid, stretch=1)

        self.periods = QLabel("")
        self.periods.setWordWrap(True)
        layout.addWidget(self.periods)

    def refresh_all(self) -> None:
        s = self.state.paper_summary()
        self.summary.setText(
            f"معاملات: {s['trades']} • برد: {s['wins']} • وین‌ریت: {F.fmt_num(s['win_rate_pct'], 1)}% • "
            f"سود خالص: {F.fmt_num(s['total_pnl_net'])} ({F.fmt_pct(s['total_return_pct'])}) • "
            f"پرافیت‌فکتور: {F.fmt_num(s['profit_factor'])} • "
            f"حداکثر افت: {F.fmt_pct(s['drawdown']['max_drawdown_pct'], signed=False)} • "
            f"شارپ تقریبی: {F.fmt_num(s['sharpe_approx'])}"
        )
        self.equity_plot.set_series(
            {"equity": [p["equity"] for p in self.state.account.equity_curve] or [0]})
        self.table.setRowCount(0)
        for t in self.state.account.history[-300:]:
            d = t.to_dict()
            o = d
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(o["client_order_id"]))
            self.table.setItem(r, 1, QTableWidgetItem(o["symbol"]))
            self.table.setItem(r, 2, QTableWidgetItem(o["side"]))
            self.table.setItem(r, 3, QTableWidgetItem(F.fmt_num(o["quantity"], 4)))
            self.table.setItem(r, 4, QTableWidgetItem(F.fmt_price(o["filled_entry"])))
            self.table.setItem(r, 5, QTableWidgetItem(F.fmt_price(o["exit_price"])))
            self.table.setItem(r, 6, QTableWidgetItem(F.fmt_num(d["pnl_net"])))
            self.table.setItem(r, 7, QTableWidgetItem(o["exit_reason"]))
        by = s["by_period"]
        weekly = ", ".join(f"{k}: {v:+.0f}" for k, v in list(by["weekly"].items())[-8:])
        monthly = ", ".join(f"{k}: {v:+.0f}" for k, v in list(by["monthly"].items())[-6:])
        self.periods.setText(f"هفتگی: {weekly or '—'}\nماهانه: {monthly or '—'}")
