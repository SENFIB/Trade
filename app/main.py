"""ESMAIRO Trade — desktop entry point (PyQt5, 13 sections)."""

from __future__ import annotations

import logging
import sys
import traceback

from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QFontDatabase, QIcon
from PyQt5.QtWidgets import (QApplication, QMainWindow, QStatusBar, QTabWidget,
                             QWidget)

from app import format as F
from app.paths import font_files, icon_file
from app.state import AppState
from app.tab_analysis import AnalysisTab
from app.tab_dashboard import DashboardTab
from app.tab_indicators import IndicatorsTab
from app.tab_market import MarketTab
from app.tab_mtf import MTFTab
from app.tab_paper import HistoryTab, PaperTab
from app.tab_reports import ReportsTab, SettingsTab
from app.tab_risk import RiskTab
from app.tab_strategy import BacktestTab, StrategyLabTab
from app.tab_tvcharts import TVChartsTab
from app.themes import THEMES
from esmairot import BRAND

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(name)s %(levelname)s: %(message)s")
log = logging.getLogger("esmairot.app")


class FetchWorker(QThread):
    done = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, state: AppState):
        super().__init__()
        self.state = state

    def run(self) -> None:
        try:
            self.state.fetch()
            self.done.emit()
        except Exception as exc:
            log.warning("Fetch failed: %s", exc)
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self, state: AppState | None = None, *, autoload: bool = True):
        super().__init__()
        self._autoload = autoload
        self.state = state or AppState()
        self.setWindowTitle(F.product_title("پلتفرم تحلیل بازار و شبیه‌سازی معامله"))
        self.resize(1500, 900)
        self._theme_name = "تیره حرفه‌ای"
        self.worker: FetchWorker | None = None

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.dashboard = DashboardTab(self.state, self)
        self.market = MarketTab(self.state, self)
        self.tvcharts = TVChartsTab(self.state, self)
        self.analysis = AnalysisTab(self.state, self)
        self.mtf = MTFTab(self.state, self)
        self.indicators = IndicatorsTab(self.state, self)
        self.lab = StrategyLabTab(self.state, self)
        self.backtest = BacktestTab(self.state, self, self.lab)
        self.paper = PaperTab(self.state, self)
        self.history = HistoryTab(self.state, self)
        self.risk = RiskTab(self.state, self)
        self.reports = ReportsTab(self.state, self)
        self.settings = SettingsTab(self.state, self)

        for title, widget in [
            ("📊 Dashboard", self.dashboard),
            ("🌍 Market Overview", self.market),
            ("📈 TradingView Charts", self.tvcharts),
            ("🧠 AI Analysis", self.analysis),
            ("🔀 Multi-Timeframe", self.mtf),
            ("📉 Indicators", self.indicators),
            ("🧪 Strategy Lab", self.lab),
            ("⏪ Backtesting", self.backtest),
            ("💰 Paper Trading", self.paper),
            ("📜 Trade History", self.history),
            ("🛡 Risk Management", self.risk),
            ("📑 Reports", self.reports),
            ("⚙️ Settings", self.settings),
        ]:
            self.tabs.addTab(widget, title)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.setStatusBar(QStatusBar())
        self.status("آماده — یک نماد انتخاب کن")

        self.timer = QTimer(self)
        self.timer.setInterval(30_000)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start()

        self.set_theme(self._theme_name)
        if self._autoload:
            self.reload_data()

    # ------------------------------------------------------------- UI protocol
    def status(self, msg: str) -> None:
        self.statusBar().showMessage(msg)

    def theme_names(self) -> list[str]:
        return list(THEMES)

    def theme_name(self) -> str:
        return self._theme_name

    def theme_colors(self) -> dict:
        return THEMES[self._theme_name]

    def set_theme(self, name: str) -> None:
        if name not in THEMES:
            return
        self._theme_name = name
        t = THEMES[name]
        self.setStyleSheet(
            f"QMainWindow {{ background-color: {t['panel']}; color: {t['text']}; }} "
            "QPushButton { padding: 6px; } QLineEdit, QComboBox, QSpinBox, "
            "QDoubleSpinBox { padding: 5px; }"
        )
        try:
            self.dashboard.apply_theme(t)
        except Exception:
            pass

    def goto_tab(self, index: int) -> None:
        self.tabs.setCurrentIndex(index)

    # ------------------------------------------------------------------ data
    def reload_data(self, use_cache: bool = True) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        query = self.state.symbol_query
        self.status(f"در حال دریافت {query} ({self.state.timeframe}) ...")
        self.worker = FetchWorker(self.state)
        self.worker.done.connect(self._on_data)
        self.worker.failed.connect(self._on_fetch_error)
        self.worker.start()

    def _on_data(self) -> None:
        for tab in (self.dashboard, self.indicators, self.tvcharts,
                    self.risk, self.paper, self.history):
            try:
                tab.refresh_all()
            except Exception as exc:
                log.debug("Tab refresh skipped: %s", exc)

    def _on_fetch_error(self, message: str) -> None:
        self.status(f"خطای داده: {message} — تحلیل متوقف شد (بدون حدس).")

    def _auto_refresh(self) -> None:
        try:
            if self.dashboard.is_live():
                self.reload_data()
                # Sweep paper SL/TP on live bars for the current symbol.
                data = self.state.current_data()
                if data is not None:
                    last = data.df.iloc[-1]
                    self.state.account.update_market(
                        data.meta.symbol, float(last["high"]),
                        float(last["low"]), float(last["close"]))
        except Exception as exc:
            log.debug("Auto refresh skipped: %s", exc)

    def _on_tab_changed(self, index: int) -> None:
        widget: QWidget = self.tabs.widget(index)
        refresher = getattr(widget, "refresh_all", None)
        # Heavy tabs (analysis/backtest/mtf) refresh on demand via buttons or
        # when first shown; light tabs refresh every time they are shown.
        if widget in (self.paper, self.history, self.risk, self.reports,
                      self.indicators, self.tvcharts) and callable(refresher):
            try:
                refresher()
            except Exception as exc:
                log.debug("Tab refresh skipped: %s", exc)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        try:
            self.state.save_account()
            self.state.export_account()
        except Exception:
            pass
        super().closeEvent(event)


def setup_localization(app: QApplication, language: str) -> dict:
    """Apply RTL/LTR direction, Persian font and digit/date localization.

    Returns a dict describing what was applied (used by tests/diagnostics).
    """
    fa = (language or "fa").strip().lower().startswith("fa")
    app.setLayoutDirection(Qt.RightToLeft if fa else Qt.LeftToRight)
    F.set_persian_display(fa)
    fonts_loaded: list[str] = []
    if fa:
        for path in font_files():
            try:
                if path.exists():
                    fid = QFontDatabase.addApplicationFont(str(path))
                    if fid >= 0:
                        fonts_loaded.extend(QFontDatabase.applicationFontFamilies(fid))
            except Exception as exc:
                log.debug("Font load skipped (%s): %s", path, exc)
        if fonts_loaded:
            family = next((f for f in fonts_loaded if "Vazirmatn" in f), fonts_loaded[0])
            app.setFont(QFont(family, 10))
    icon_ok = False
    try:
        if icon_file().exists():
            app.setWindowIcon(QIcon(str(icon_file())))
            icon_ok = True
    except Exception as exc:
        log.debug("Icon load skipped: %s", exc)
    return {"rtl": fa, "fonts": sorted(set(fonts_loaded)), "icon": icon_ok}


def main(argv: list[str] | None = None) -> int:
    from esmairot.config import SETTINGS

    app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName(BRAND["product"])
    app.setApplicationVersion(BRAND["version"])
    info = setup_localization(app, SETTINGS.language)
    log.info("Localization: %s", info)
    try:
        window = MainWindow()
    except Exception:
        traceback.print_exc()
        return 1
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
