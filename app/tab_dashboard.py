"""Dashboard tab: native chart, drawings, live signal panel, provenance."""

from __future__ import annotations

from PyQt5.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QHBoxLayout,
                             QLabel, QLineEdit, QListWidget, QPushButton,
                             QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState
from app.widgets_chart import NativeChart


class DashboardTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        main = QVBoxLayout(self)

        # ---- top bar: search + timeframe + theme + live
        top = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("نماد: BTC ، AAPL ، طلا ، EUR/USD ، BABA ، 0700.HK")
        self.search_box.setText(state.symbol_query)
        self.search_box.returnPressed.connect(self._on_search)
        search_btn = QPushButton("🔍 جستجو و تحلیل")
        search_btn.clicked.connect(self._on_search)
        self.tf_combo = QComboBox()
        self.tf_combo.addItems(["1m", "5m", "15m", "30m", "1h", "4h", "1d"])
        self.tf_combo.setCurrentText(state.timeframe)
        self.tf_combo.currentTextChanged.connect(self._on_tf)
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(self.ui.theme_names())
        self.theme_combo.setCurrentText(self.ui.theme_name())
        self.theme_combo.currentTextChanged.connect(self.ui.set_theme)
        self.live_check = QCheckBox("لایو 🔴")
        self.live_check.setChecked(True)
        top.addWidget(self.search_box)
        top.addWidget(search_btn)
        top.addWidget(QLabel("تایم‌فریم:"))
        top.addWidget(self.tf_combo)
        top.addWidget(QLabel("تم:"))
        top.addWidget(self.theme_combo)
        top.addWidget(self.live_check)
        main.addLayout(top)

        # ---- content: tools | chart | signal panel
        content = QHBoxLayout()
        tools = QVBoxLayout()
        self.tool_group = QButtonGroup(self)
        for name, mode in [("🖱 موس", "none"), ("➖ خط افقی", "hline"),
                           ("➕ خط عمودی", "vline"), ("📈 خط روند", "trend"),
                           ("📊 کانال", "channel"), ("⬛ مستطیل", "rect")]:
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _=False, m=mode: self.chart.set_tool(m))
            self.tool_group.addButton(btn)
            tools.addWidget(btn)
            if mode == "none":
                btn.setChecked(True)
        clear_btn = QPushButton("🗑 پاک کردن رسم‌ها")
        clear_btn.clicked.connect(lambda: self.chart.clear_drawings())
        tools.addWidget(clear_btn)
        self.bb_check = QCheckBox("باند بولینگر")
        self.bb_check.stateChanged.connect(lambda: self.refresh_chart())
        tools.addWidget(self.bb_check)
        tools.addStretch()
        content.addLayout(tools)

        self.chart = NativeChart()
        self.chart.on_status = self.ui.status
        content.addWidget(self.chart, stretch=3)

        right = QVBoxLayout()
        self.price_label = QLabel("قیمت: -")
        self.price_label.setStyleSheet("font-size:18px; font-weight:bold;")
        self.signal_label = QLabel("سیگنال: -")
        self.signal_label.setStyleSheet("font-size:20px; font-weight:bold;")
        self.score_label = QLabel("امتیاز: -")
        self.trend_label = QLabel("رژیم روند: -")
        self.reasons_list = QListWidget()
        self.reasons_list.setMinimumHeight(200)
        self.provenance_label = QLabel("منبع داده: -")
        self.provenance_label.setWordWrap(True)
        self.provenance_label.setStyleSheet("color:#8b949e; font-size:11px;")
        self.paper_label = QLabel("حساب آزمایشی: -")
        self.paper_label.setWordWrap(True)
        disclaimer = QLabel("⚠️ ابزار تحلیلی و شبیه‌سازی — توصیه مالی نیست. نتایج فرضی‌اند.")
        disclaimer.setStyleSheet("color:#ff1744; font-weight:bold;")
        disclaimer.setWordWrap(True)
        right.addWidget(self.price_label)
        right.addWidget(self.signal_label)
        right.addWidget(self.score_label)
        right.addWidget(self.trend_label)
        right.addWidget(QLabel("شواهد موافق:"))
        right.addWidget(self.reasons_list)
        right.addWidget(self.provenance_label)
        right.addWidget(self.paper_label)
        right.addWidget(disclaimer)
        content.addLayout(right, stretch=1)
        main.addLayout(content)

        self._result = None

    # ------------------------------------------------------------------ slots
    def _on_search(self) -> None:
        query = self.search_box.text().strip()
        if query:
            self.state.symbol_query = query
            self.ui.reload_data()

    def _on_tf(self, tf: str) -> None:
        self.state.timeframe = tf
        self.ui.reload_data()

    def is_live(self) -> bool:
        return self.live_check.isChecked()

    # ---------------------------------------------------------------- refresh
    def refresh_chart(self) -> None:
        data = self.state.current_data()
        if data is None:
            return
        self.chart.set_ohlcv(data.df, show_bb=self.bb_check.isChecked())
        zones = []
        if self._result is not None:
            lv = self._result.levels
            zones += lv.get("supports", [])[:3] + lv.get("resistances", [])[:3]
            for key in ("bull_ob", "bear_ob", "bull_fvg", "bear_fvg"):
                if lv.get(key):
                    zones.append(lv[key])
        self.chart.set_zones(zones)

    def refresh_all(self) -> None:
        """Called by the main window after data load (runs analysis too)."""
        data = self.state.current_data()
        if data is None:
            return
        try:
            result = self.state.engine.analyze(data)
        except Exception as exc:
            self.ui.status(f"تحلیل ناموفق: {exc}")
            self._result = None
            self.refresh_chart()
            return
        self._result = result
        self.refresh_chart()
        self.price_label.setText(
            f"{data.meta.symbol} | قیمت: {F.fmt_price(result.price)}")
        self.signal_label.setText(F.verdict_banner(result.verdict, result.signal_label))
        self.score_label.setText(
            f"امتیاز: {result.score:+.2f}  •  اطمینان توافقی: {result.confidence:.0%}")
        self.trend_label.setText(
            f"رژیم روند: {F.FA_TREND.get(result.trend_regime, result.trend_regime)}")
        self.reasons_list.clear()
        self.reasons_list.addItems(F.evidence_lines([e.to_dict() for e in result.evidence_for][:10]))
        if result.unsuitable:
            self.reasons_list.addItem("⛔ " + " | ".join(result.unsuitable[:2]))
        self.provenance_label.setText(F.provenance_line(data.meta.to_dict()))
        s = self.state.paper_summary()
        self.paper_label.setText(
            f"حساب آزمایشی: موجودی {F.fmt_num(s['equity'])} • "
            f"موقعیت باز: {s['open_positions']} • ریسک باز: {F.fmt_num(s['open_risk'])}")
        self.ui.status(f"آپدیت شد: {data.meta.symbol} ({data.meta.timeframe}) از {data.meta.provider}")

    def apply_theme(self, colors: dict) -> None:
        self.chart.setBackground(colors["bg"])
