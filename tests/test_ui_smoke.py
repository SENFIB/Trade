"""Desktop UI smoke tests (need Qt + system OpenGL; skipped otherwise).

These run on developer machines and CI (windows/macos runners). In minimal
Linux sandboxes without libGL they skip with a clear reason instead of
failing — see the test report.
"""

from __future__ import annotations

import os

import pytest

try:
    import PyQt5.QtWidgets  # noqa: F401
except ImportError as _qt_exc:  # missing system OpenGL etc.
    pytest.skip(f"Qt unavailable in this environment: {_qt_exc}",
                allow_module_level=True)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication  # noqa: E402

from app.main import MainWindow  # noqa: E402
from app.state import AppState  # noqa: E402
from esmairot.config import AppSettings  # noqa: E402
from tests.conftest import make_meta, make_ohlcv  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp, tmp_path):
    from esmairot.data_models import MarketData

    state = AppState(settings=AppSettings(), root=tmp_path)
    df = make_ohlcv(n=200)
    meta = make_meta(df=df)
    meta.symbol = "BTC-USD"
    meta.display_symbol = "BTC"
    state.data[("BTC", "15m")] = MarketData(df=df, meta=meta)
    win = MainWindow(state=state, autoload=False)
    yield win
    win.close()


class TestMainWindow:
    def test_thirteen_tabs(self, window):
        assert window.tabs.count() == 13

    def test_tab_titles(self, window):
        titles = [window.tabs.tabText(i) for i in range(13)]
        for expected in ("Dashboard", "Market Overview", "TradingView Charts",
                         "AI Analysis", "Multi-Timeframe", "Indicators",
                         "Strategy Lab", "Backtesting", "Paper Trading",
                         "Trade History", "Risk Management", "Reports", "Settings"):
            assert any(expected in t for t in titles), titles

    def test_dashboard_refresh(self, window):
        window.dashboard.refresh_all()
        assert "BTC" in window.dashboard.price_label.text()

    def test_analysis_runs(self, window):
        window.analysis.run_analysis()
        assert window.analysis._report is not None

    def test_indicators_refresh(self, window):
        window.indicators.refresh_all()
        assert window.indicators.table.rowCount() > 20

    def test_strategy_preview(self, window):
        window.lab.preview()
        assert "کندل‌ها" in window.lab.result.text()

    def test_paper_place_and_close(self, window):
        paper = window.paper
        paper.use_current_price()
        # Affordable explicit size (~5% of equity) so default risk caps pass.
        price = paper.entry.value()
        paper.qty.setValue(round(500.0 / price, 6))
        paper.place()
        assert len(window.state.account.open_orders) == 1
        paper.open_table.selectRow(0)
        paper.close_selected()
        assert len(window.state.account.history) == 1

    def test_risk_apply(self, window):
        window.risk.edits["max_risk_per_trade_pct"].setValue(2.0)
        window.risk.apply()
        assert window.state.settings.risk.max_risk_per_trade_pct == 2.0

    def test_theme_switch(self, window):
        for name in window.theme_names():
            window.set_theme(name)
        assert window.theme_name() in window.theme_names()

    def test_reports_roundtrip(self, window):
        window.analysis.run_analysis()
        window.analysis.save_report()
        window.reports.refresh_all()
        assert window.reports.list.count() >= 1
