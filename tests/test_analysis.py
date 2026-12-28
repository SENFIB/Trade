"""Analysis engine, MTF reconciliation, scenarios, reports (offline)."""

from __future__ import annotations

import pytest

from esmairot.analysis_engine import AnalysisEngine
from esmairot.analysis_mtf import reconcile_results
from esmairot.analysis_report import build_report, report_to_markdown
from esmairot.analysis_scenarios import build_scenarios
from esmairot.data_models import MarketData
from esmairot.utils_errors import InsufficientDataError
from tests.conftest import make_meta, make_ohlcv


@pytest.fixture()
def engine() -> AnalysisEngine:
    return AnalysisEngine()


class TestEngine:
    def test_uptrend_is_bullish(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        assert res.verdict == "bullish"
        assert 0 < res.confidence <= 0.92
        assert res.score > 0
        assert len(res.evidence_for) >= 3

    def test_downtrend_is_bearish(self, engine, downtrend_data):
        res = engine.analyze(downtrend_data)
        assert res.verdict == "bearish"
        assert res.score < 0

    def test_range_is_neutral_or_weak(self, engine, range_data):
        res = engine.analyze(range_data)
        assert res.verdict in {"neutral", "bullish", "bearish", "insufficient"}
        # A range must not produce an extreme score.
        assert abs(res.score) < 6

    def test_multi_module_evidence(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        modules = {e.module for e in res.evidence}
        assert len(modules) >= 4  # trend/momentum/volatility/volume/structure/patterns

    def test_counter_evidence_present(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        # Both sides must be reported, never only the winning side.
        assert len(res.evidence_against) >= 1

    def test_too_few_bars(self, engine):
        df = make_ohlcv(n=20)
        with pytest.raises(InsufficientDataError):
            engine.analyze(MarketData(df=df, meta=make_meta(df=df)))

    def test_thin_volume_flagged(self, engine):
        df = make_ohlcv()
        df["volume"] = 1.0  # collapse only the last bar? keep history, dry the tape end
        df.iloc[-1, df.columns.get_loc("volume")] = 1.0
        df.iloc[-5:, df.columns.get_loc("volume")] = 1.0
        res = engine.analyze(MarketData(df=df, meta=make_meta(df=df)))
        assert any("liquidity" in u or "volume" in u.lower()
                   for u in res.unsuitable + [e.text_en for e in res.evidence])

    def test_snapshot_has_core_indicators(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        for key in ("rsi", "macd", "macd_hist", "adx", "atr", "ema20", "ema50",
                    "bb_upper", "bb_lower", "volume_ratio"):
            assert key in res.indicator_snapshot

    def test_levels_present(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        assert "supports" in res.levels and "resistances" in res.levels
        assert "bos" in res.levels and "fibonacci" in res.levels

    def test_no_nan_price(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        assert res.price > 0


class TestMtf:
    def test_aligned_bullish(self, engine, uptrend_data):
        res = {tf: engine.analyze(uptrend_data) for tf in ("1h", "15m", "5m")}
        mtf = reconcile_results(res)
        assert mtf.alignment == "aligned_bullish"
        assert mtf.agreement_score > 0

    def test_conflicted(self, engine, uptrend_data, downtrend_data):
        res = {"1d": engine.analyze(uptrend_data), "15m": engine.analyze(downtrend_data)}
        mtf = reconcile_results(res)
        assert mtf.alignment == "conflicted"
        assert "disagree" in mtf.summary_en

    def test_weights_shift_agreement(self, engine, uptrend_data, downtrend_data):
        from esmairot.analysis_mtf import MultiTimeframeAnalyzer

        analyzer = MultiTimeframeAnalyzer.__new__(MultiTimeframeAnalyzer)
        per_tf = {"1d": engine.analyze(uptrend_data), "15m": engine.analyze(downtrend_data)}
        heavy_bull = analyzer.reconcile("X", "custom", ["1d", "15m"], per_tf, [],
                                        {"1d": 10.0, "15m": 1.0})
        heavy_bear = analyzer.reconcile("X", "custom", ["1d", "15m"], per_tf, [],
                                        {"1d": 1.0, "15m": 10.0})
        assert heavy_bull.agreement_score > heavy_bear.agreement_score


class TestScenarios:
    def test_scenario_structure(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        bull, bear = build_scenarios(res)
        assert bull.name == "bullish" and bear.name == "bearish"
        assert len(bull.targets) >= 2 and len(bear.targets) >= 2
        assert all(t > res.price for t in bull.targets)
        assert all(t < res.price for t in bear.targets)
        assert bull.invalidation and bear.invalidation
        assert bull.trigger_en and bear.trigger_en
        # Qualitative probability only — never a fake percentage.
        assert bull.probability in {"higher", "lower", "even"}

    def test_bullish_verdict_weights_bull(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        bull, bear = build_scenarios(res)
        assert (bull.probability, bear.probability) == ("higher", "lower")


class TestReport:
    def test_ten_sections(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        rep = build_report(res, uptrend_data.meta)
        assert rep["symbol"] == res.symbol                    # 1
        assert rep["timeframes"] == [res.timeframe]           # 2
        assert rep["verdict"] and rep["trend_regime"]         # 3
        assert rep["evidence_for"]                            # 4
        assert rep["bullish_scenario"]["targets"]             # 5
        assert rep["bearish_scenario"]["targets"]             # 6
        assert rep["key_zones"]                               # 7
        assert rep["confirmation_rules"]                      # 8
        assert rep["risks"]                                   # 9
        assert rep["analyzed_at"] and rep["data_source"]      # 10
        assert "not financial advice" in rep["disclaimer_en"]

    def test_markdown_renders(self, engine, uptrend_data):
        res = engine.analyze(uptrend_data)
        md = report_to_markdown(build_report(res, uptrend_data.meta))
        assert "# ESMAIRO Trade" in md
        assert "Invalidation" in md
        assert "Data provenance" in md
