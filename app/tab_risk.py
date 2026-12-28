"""Risk Management tab: limits editor + live exposure + market guards."""

from __future__ import annotations

from PyQt5.QtWidgets import (QDoubleSpinBox, QHBoxLayout, QLabel, QPushButton,
                             QSpinBox, QVBoxLayout, QWidget)

from app import format as F
from app.state import AppState


class RiskTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        lim = state.settings.risk

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("محدودیت‌های ریسک (اعمال پیش از ثبت هر معامله آزمایشی):"))

        self.edits: dict[str, QDoubleSpinBox | QSpinBox] = {}

        def row(label: str, key: str, value: float, lo: float, hi: float,
                step: float, is_int: bool = False):
            hl = QHBoxLayout()
            hl.addWidget(QLabel(label))
            box: QDoubleSpinBox | QSpinBox
            if is_int:
                box = QSpinBox()
                box.setRange(int(lo), int(hi))
                box.setValue(int(value))
            else:
                box = QDoubleSpinBox()
                box.setRange(lo, hi)
                box.setSingleStep(step)
                box.setValue(value)
            self.edits[key] = box
            hl.addWidget(box)
            hl.addStretch()
            layout.addLayout(hl)

        row("حداکثر ریسک هر معامله (% موجودی):", "max_risk_per_trade_pct",
            lim.max_risk_per_trade_pct, 0.1, 10, 0.1)
        row("سقف حجم موقعیت (% موجودی):", "max_position_pct",
            lim.max_position_pct, 1, 100, 1)
        row("حداقل نسبت ریوارد به ریسک:", "min_risk_reward",
            lim.min_risk_reward, 0.5, 10, 0.1)
        row("حداکثر معاملات هم‌زمان:", "max_concurrent_trades",
            lim.max_concurrent_trades, 1, 20, 1, is_int=True)
        row("سقف ریسک تجمعی (% موجودی):", "max_aggregate_risk_pct",
            lim.max_aggregate_risk_pct, 0.5, 20, 0.5)
        row("سقف پهنای حد ضرر (مضرب ATR):", "max_atr_multiple_sl",
            lim.max_atr_multiple_sl, 1, 20, 0.5)
        row("آستانه نوسان غیرعادی (z-score ‏ATR):", "abnormal_atr_z",
            lim.abnormal_atr_z, 1, 10, 0.5)

        apply_btn = QPushButton("✅ اعمال محدودیت‌ها")
        apply_btn.clicked.connect(self.apply)
        layout.addWidget(apply_btn)

        layout.addWidget(QLabel("وضعیت فعلی:"))
        self.exposure = QLabel("—")
        self.exposure.setWordWrap(True)
        self.exposure.setStyleSheet("font-size:13px;")
        layout.addWidget(self.exposure)
        self.guards = QLabel("—")
        self.guards.setWordWrap(True)
        layout.addWidget(self.guards)
        layout.addStretch()

    def apply(self) -> None:
        lim = self.state.settings.risk
        for key, box in self.edits.items():
            setattr(lim, key, box.value())
        # Keep the paper account's manager in sync.
        self.state.account.risk.limits = lim
        self.ui.status("محدودیت‌های ریسک اعمال شد.")
        self.refresh_all()

    def refresh_all(self) -> None:
        acc = self.state.account
        lim = self.state.settings.risk
        equity = acc.equity()
        budget = equity * lim.max_risk_per_trade_pct / 100
        agg_cap = equity * lim.max_aggregate_risk_pct / 100
        self.exposure.setText(
            f"موجودی: {F.fmt_num(equity)} • بودجه ریسک هر معامله: {F.fmt_num(budget)} "
            f"({lim.max_risk_per_trade_pct}%) • "
            f"معاملات باز: {len(acc.open_orders)}/{lim.max_concurrent_trades} • "
            f"ریسک تجمعی: {F.fmt_num(acc.open_risk())} / سقف {F.fmt_num(agg_cap)}"
        )
        data = self.state.current_data()
        if data is None:
            self.guards.setText("داده بازار بارگذاری نشده — نگهبان‌های بازار غیرفعال‌اند.")
            return
        try:
            snap = self.state.engine._compute_indicators(data.df)
        except Exception:
            self.guards.setText("محاسبه نگهبان‌ها ناموفق بود.")
            return
        atr_z = snap.get("atr_z", 0) or 0
        vr = snap.get("volume_ratio", 1) or 1
        flags = []
        if atr_z >= lim.abnormal_atr_z:
            flags.append(f"🔴 نوسان غیرعادی (ATR z={atr_z:.1f}) — ورود ممنوع")
        else:
            flags.append(f"🟢 نوسان عادی (ATR z={atr_z:.1f})")
        if vr < 0.4:
            flags.append(f"🔴 حجم خشک ({vr:.1f}x) — ورود ممنوع")
        else:
            flags.append(f"🟢 حجم قابل‌قبول ({vr:.1f}x)")
        self.guards.setText(" • ".join(flags) + f"\nنماد مرجع: {data.meta.symbol} ({data.meta.timeframe})")
