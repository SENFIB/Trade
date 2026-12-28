"""Reports + Settings tabs."""

from __future__ import annotations

import json

from PyQt5.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QListWidget,
                             QPushButton, QSpinBox, QTextEdit, QVBoxLayout,
                             QWidget)

from app.state import AppState
from app.themes import THEMES


class ReportsTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        refresh_btn = QPushButton("🔄 به‌روزرسانی فهرست")
        refresh_btn.clicked.connect(self.refresh_all)
        view_btn = QPushButton("👁 نمایش گزارش منتخب")
        view_btn.clicked.connect(self.view_selected)
        del_btn = QPushButton("🗑 حذف گزارش منتخب")
        del_btn.clicked.connect(self.delete_selected)
        bar.addWidget(refresh_btn)
        bar.addWidget(view_btn)
        bar.addWidget(del_btn)
        bar.addStretch()
        layout.addLayout(bar)

        mid = QHBoxLayout()
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.view_selected())
        mid.addWidget(self.list, stretch=1)
        self.text = QTextEdit()
        self.text.setReadOnly(True)
        mid.addWidget(self.text, stretch=2)
        layout.addLayout(mid, stretch=1)

    def refresh_all(self) -> None:
        self.list.clear()
        for path in self.state.list_saved_reports():
            self.list.addItem(path.name)

    def _selected_path(self):
        item = self.list.currentItem()
        if not item:
            return None
        return self.state.reports_dir / item.text()

    def view_selected(self) -> None:
        path = self._selected_path()
        if path is None:
            return
        md_path = path.with_suffix(".md")
        if md_path.exists():
            self.text.setPlainText(md_path.read_text(encoding="utf-8"))
        else:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                self.text.setPlainText(json.dumps(payload, ensure_ascii=False, indent=1)[:20000])
            except Exception as exc:
                self.text.setPlainText(f"خطا در خواندن گزارش: {exc}")

    def delete_selected(self) -> None:
        path = self._selected_path()
        if path is None:
            return
        try:
            path.unlink()
            md_path = path.with_suffix(".md")
            if md_path.exists():
                md_path.unlink()
            self.ui.status(f"حذف شد: {path.name}")
        except Exception as exc:
            self.ui.status(f"خطا در حذف: {exc}")
        self.refresh_all()


class SettingsTab(QWidget):
    def __init__(self, state: AppState, ui):
        super().__init__()
        self.state = state
        self.ui = ui
        ds = state.settings.data

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("منبع داده (به‌ترتیب تلاش):"))

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("اصلی:"))
        self.primary = QComboBox()
        self.primary.addItems(["yahoo", "stooq", "csv"])
        self.primary.setCurrentText(ds.primary_provider)
        row1.addWidget(self.primary)
        row1.addWidget(QLabel("جایگزین:"))
        self.fallback = QComboBox()
        self.fallback.addItems(["yahoo", "stooq", "csv"])
        self.fallback.setCurrentText(ds.fallback_provider)
        row1.addWidget(self.fallback)
        row1.addStretch()
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("اعتبار کش (ثانیه):"))
        self.ttl = QSpinBox()
        self.ttl.setRange(0, 86400)
        self.ttl.setValue(ds.cache_ttl_seconds)
        row2.addWidget(self.ttl)
        row2.addWidget(QLabel("تایم‌اوت درخواست (ثانیه):"))
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 120)
        self.timeout.setValue(ds.request_timeout)
        row2.addWidget(self.timeout)
        row2.addStretch()
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("تم:"))
        self.theme = QComboBox()
        self.theme.addItems(list(THEMES))
        self.theme.setCurrentText(self.ui.theme_name())
        self.theme.currentTextChanged.connect(self.ui.set_theme)
        row3.addWidget(self.theme)
        row3.addStretch()
        layout.addLayout(row3)

        apply_btn = QPushButton("✅ اعمال تنظیمات داده")
        apply_btn.clicked.connect(self.apply)
        layout.addWidget(apply_btn)

        info = QLabel(
            "کلیدهای API (اختیاری) فقط از متغیر محیطی یا فایل .env خوانده می‌شوند و هرگز "
            "در کد یا مخزن قرار نمی‌گیرند — نمونه: .env.example\n\n"
            f"پوشه کش: {ds.cache_dir}\n"
            f"پوشه حساب‌ها: {state.accounts_dir}\n"
            f"پوشه گزارش‌ها: {state.reports_dir}\n\n"
            "⚠️ ESMAIRO Trade مستقل است و به هیچ پروژه دیگری متصل نیست. "
            "معاملات فقط شبیه‌سازی‌شده‌اند؛ هیچ اتصال اجرایی به حساب واقعی وجود ندارد."
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addStretch()

    def apply(self) -> None:
        ds = self.state.settings.data
        ds.primary_provider = self.primary.currentText()
        ds.fallback_provider = self.fallback.currentText()
        ds.cache_ttl_seconds = self.ttl.value()
        ds.request_timeout = self.timeout.value()
        self.ui.status("تنظیمات داده اعمال شد (از بارگذاری بعدی).")
