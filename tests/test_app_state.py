"""Headless tests for app state + formatting (no Qt needed)."""

from __future__ import annotations

import json

import pytest

from app import format as F
from app.state import AppState
from esmairot.config import AppSettings, PaperSettings, RiskSettings
from tests.conftest import make_meta, make_ohlcv


@pytest.fixture()
def state(tmp_path) -> AppState:
    settings = AppSettings(paper=PaperSettings(), risk=RiskSettings())
    st = AppState(settings=settings, root=tmp_path)
    df = make_ohlcv(n=200)
    from esmairot.data_models import MarketData
    st.data[("BTC", "15m")] = MarketData(df=df, meta=make_meta(df=df))
    st.symbol_query = "BTC"
    st.timeframe = "15m"
    return st


class TestFormat:
    def test_fmt_price(self):
        assert F.fmt_price(1234.5) == "1,234.50"
        assert F.fmt_price(0.0001234) == "0.000123"
        assert F.fmt_price(None) == "-"
        assert F.fmt_price(float("nan")) == "-"

    def test_fmt_pct(self):
        assert F.fmt_pct(2.5) == "+2.50%"
        assert F.fmt_pct(-2.5) == "-2.50%"

    def test_product_title(self):
        assert "ESMAIRO Trade" in F.product_title("X")

    def test_evidence_lines(self):
        lines = F.evidence_lines([{"module": "trend", "text_en": "up",
                                   "text_fa": "صعودی"}])
        assert lines == ["[trend] صعودی"]

    def test_provenance_line(self):
        F.set_persian_display(False)
        line = F.provenance_line({"provider": "yahoo", "fetched_at": "2024-01-01",
                                  "last_bar_at": "2024-01-02", "bars": 100,
                                  "delay_note": "d"})
        assert "yahoo" in line and "100" in line


class TestPersianDisplay:
    def teardown_method(self):
        F.set_persian_display(False)

    def test_digits_latin_by_default(self):
        F.set_persian_display(False)
        assert F.fmt_num(1234.5) == "1,234.50"

    def test_digits_persian_when_enabled(self):
        F.set_persian_display(True)
        assert F.fmt_num(1234.5) == "۱,۲۳۴.۵۰"
        assert F.fmt_pct(2.5) == "+۲.۵۰%"
        assert F.fmt_price(1234.5) == "۱,۲۳۴.۵۰"

    def test_digit_roundtrip(self):
        assert F.to_en_digits(F.to_fa_digits("Order 123, x=4.5")) == "Order 123, x=4.5"

    def test_jalali_date(self):
        F.set_persian_display(True)
        assert F.fmt_datetime("2026-12-28T19:30:00+00:00") == "۱۴۰۵/۱۰/۰۷ ۱۹:۳۰"

    def test_gregorian_fallback(self):
        F.set_persian_display(False)
        assert F.fmt_datetime("2026-12-28T19:30:00+00:00") == "2026-12-28 19:30"

    def test_bad_input_passthrough(self):
        F.set_persian_display(True)
        assert F.fmt_datetime(None) == "-"
        assert "not-a-date" in F.fmt_datetime("not-a-date")


class TestAppState:
    def test_current_data(self, state):
        assert state.current_data() is not None

    def test_analyze_current(self, state):
        result, report = state.analyze_current()
        assert report["symbol"] == result.symbol
        assert report["report_id"] in state.reports

    def test_run_backtest(self, state):
        from esmairot.strategy_backtest import BacktestConfig
        res = state.run_backtest("ema_cross", {}, BacktestConfig(train_fraction=1.0))
        assert res.strategy_id == "ema_cross"

    def test_paper_summary(self, state):
        summary = state.paper_summary()
        assert summary["equity"] == pytest.approx(10_000.0)
        assert summary["open_positions"] == 0

    def test_save_and_list_reports(self, state):
        _, report = state.analyze_current()
        path = state.save_report(report["report_id"])
        assert path.exists()
        assert path.name in [p.name for p in state.list_saved_reports()]

    def test_export_account(self, state):
        path = state.export_account()
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["summary"]["equity"] == pytest.approx(10_000.0)

    def test_watchlist_default(self, state):
        assert "BTC" in state.watchlist


class TestStaleVerdict:
    def test_stale_data_yields_insufficient(self, tmp_path):
        from datetime import datetime, timedelta, timezone

        from esmairot.analysis_engine import AnalysisEngine
        from esmairot.data_models import MarketData

        df = make_ohlcv(n=200)
        meta = make_meta(df=df)
        # Pretend the last bar is ancient on an intraday timeframe.
        meta.last_bar_at = datetime.now(timezone.utc) - timedelta(days=30)
        result = AnalysisEngine().analyze(MarketData(df=df, meta=meta))
        assert result.verdict == "insufficient"
        assert result.confidence == 0.0
