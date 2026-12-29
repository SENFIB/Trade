"""Risk manager: approvals and every rejection path."""

from __future__ import annotations

import pytest

from esmairot.config import RiskSettings
from esmairot.risk_manager import PortfolioState, RiskManager, TradeIntent
from esmairot.utils_errors import RiskRejectedError


@pytest.fixture()
def manager() -> RiskManager:
    return RiskManager(RiskSettings(
        max_risk_per_trade_pct=1.0, max_position_pct=10.0, min_risk_reward=1.5,
        max_concurrent_trades=3, max_aggregate_risk_pct=3.0,
        max_atr_multiple_sl=5.0, abnormal_atr_z=3.0))


@pytest.fixture()
def portfolio() -> PortfolioState:
    return PortfolioState(equity=10_000.0)


def good_intent() -> TradeIntent:
    # Entry 100, SL 98 (2%), TP 104 (4%) -> R:R = 2.0. Risk 100 -> qty 50,
    # notional 5000 = 50% of equity... too big! Use risk 100 with wider stop:
    # keep qty small: entry 100, SL 90 (10%), risk 100 -> qty 10 -> 10% cap ok.
    return TradeIntent(symbol="AAPL", side="long", entry=100.0,
                       stop_loss=90.0, take_profit=120.0)


class TestApprovals:
    def test_good_trade_approved(self, manager, portfolio):
        d = manager.evaluate(good_intent(), portfolio, atr=4.0)
        assert d.approved, d.reasons
        assert d.risk_reward == pytest.approx(2.0)
        assert d.risk_pct == pytest.approx(1.0)
        assert d.quantity == pytest.approx(10.0)

    def test_size_for_risk(self, manager):
        assert manager.size_for_risk(10_000, 100, 90) == pytest.approx(10.0)

    def test_exact_boundary_values_accepted(self, manager, portfolio):
        # RR exactly 1.5 and position exactly 10%: float-edge must not reject.
        intent = TradeIntent(symbol="A", side="long", entry=100.0,
                             stop_loss=90.0, take_profit=115.0)
        d = manager.evaluate(intent, portfolio, atr=4.0)
        assert d.approved, d.reasons


class TestRejections:
    def test_low_rr_rejected(self, manager, portfolio):
        intent = TradeIntent(symbol="A", side="long", entry=100.0,
                             stop_loss=90.0, take_profit=105.0)  # RR 0.5
        d = manager.evaluate(intent, portfolio)
        assert not d.approved
        assert any("Risk:reward" in r for r in d.reasons)

    def test_missing_tp_rejected(self, manager, portfolio):
        intent = TradeIntent(symbol="A", side="long", entry=100.0, stop_loss=90.0)
        d = manager.evaluate(intent, portfolio)
        assert not d.approved

    def test_wrong_side_sl_rejected(self, manager, portfolio):
        intent = TradeIntent(symbol="A", side="long", entry=100.0,
                             stop_loss=110.0, take_profit=120.0)
        assert not manager.evaluate(intent, portfolio).approved

    def test_position_cap_rejected(self, manager, portfolio):
        # Tight stop -> huge quantity -> position cap breach.
        intent = TradeIntent(symbol="A", side="long", entry=100.0,
                             stop_loss=99.5, take_profit=102.0)
        d = manager.evaluate(intent, portfolio)
        assert not d.approved
        assert any("Position" in r for r in d.reasons)

    def test_concurrent_cap_rejected(self, manager):
        p = PortfolioState(equity=10_000.0, open_trades=3)
        d = manager.evaluate(good_intent(), p)
        assert not d.approved

    def test_aggregate_cap_rejected(self, manager):
        p = PortfolioState(equity=10_000.0, aggregate_risk=250.0)
        d = manager.evaluate(good_intent(), p)  # +100 would exceed 300 cap
        assert not d.approved

    def test_abnormal_volatility_rejected(self, manager, portfolio):
        d = manager.evaluate(good_intent(), portfolio, atr_z=4.5)
        assert not d.approved

    def test_thin_volume_rejected(self, manager, portfolio):
        d = manager.evaluate(good_intent(), portfolio, volume_ratio=0.2)
        assert not d.approved

    def test_stale_data_rejected(self, manager, portfolio):
        d = manager.evaluate(good_intent(), portfolio, data_stale=True)
        assert not d.approved

    def test_wide_stop_rejected(self, manager, portfolio):
        d = manager.evaluate(good_intent(), portfolio, atr=1.0)  # 10x ATR stop
        assert not d.approved

    def test_raise_helper(self, manager, portfolio):
        intent = TradeIntent(symbol="A", side="long", entry=100.0, stop_loss=90.0)
        with pytest.raises(RiskRejectedError):
            manager.evaluate(intent, portfolio).raise_if_rejected()
