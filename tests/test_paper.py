"""Paper trading: booking, P&L incl. fees/slippage, idempotency, SL/TP, metrics."""

from __future__ import annotations

import pytest

from esmairot.config import PaperSettings, RiskSettings
from esmairot.paper_engine import PaperAccount
from esmairot.paper_metrics import full_summary, max_drawdown
from esmairot.utils_errors import OrderError, RiskRejectedError


@pytest.fixture()
def account() -> PaperAccount:
    return PaperAccount(
        name="test",
        settings=PaperSettings(starting_balance=10_000.0, commission_bps=5.0,
                               slippage_bps=0.0),
        risk_limits=RiskSettings(max_risk_per_trade_pct=1.0, max_position_pct=100.0,
                                 min_risk_reward=1.0, max_concurrent_trades=5,
                                 max_aggregate_risk_pct=10.0),
    )


def place_long(account: PaperAccount, oid: str = "t1", **kw):
    params = dict(symbol="BTC-USD", side="long", entry=100.0, stop_loss=90.0,
                  take_profit=120.0, client_order_id=oid)
    params.update(kw)
    return account.place_order(**params)


class TestBooking:
    def test_place_and_shape(self, account):
        o = place_long(account)
        assert o.status == "open"
        assert o.quantity == pytest.approx(10.0)  # 100 risk / 10 stop
        assert o.filled_entry == pytest.approx(100.0)
        assert o.fees_paid > 0  # entry commission

    def test_duplicate_id_rejected(self, account):
        place_long(account, "dup")
        with pytest.raises(OrderError, match="Duplicate"):
            place_long(account, "dup")

    def test_risk_rejection_recorded(self, account):
        with pytest.raises(RiskRejectedError):
            account.place_order(symbol="X", side="long", entry=100.0,
                                stop_loss=99.0, take_profit=100.5,
                                client_order_id="bad")  # RR 0.5
        assert account.orders["bad"].status == "rejected"
        assert "bad" not in account.open_orders

    def test_pause_blocks_orders(self, account):
        account.pause()
        with pytest.raises(OrderError, match="paused"):
            place_long(account)
        account.resume()
        place_long(account)  # works again

    def test_reset(self, account):
        place_long(account)
        account.reset()
        assert account.cash == pytest.approx(10_000.0)
        assert account.history == [] and account.open_orders == {}


class TestPnl:
    def test_profitable_close(self, account):
        place_long(account)
        trade = account.close_order("t1", 110.0, "manual")
        # gross = 10 x 10 = 100; fees = 0.50 + 0.55 = 1.05 -> net 98.95
        assert trade.pnl_gross == pytest.approx(100.0)
        assert trade.pnl_net == pytest.approx(98.95)
        assert account.cash == pytest.approx(10_000 + 98.95)

    def test_losing_close(self, account):
        place_long(account)
        trade = account.close_order("t1", 95.0, "manual")
        assert trade.pnl_gross == pytest.approx(-50.0)
        assert trade.pnl_net < -50.0  # fees on top

    def test_short_direction(self, account):
        account.place_order(symbol="ETH-USD", side="short", entry=100.0,
                            stop_loss=110.0, take_profit=80.0, client_order_id="s1")
        trade = account.close_order("s1", 90.0, "manual")
        assert trade.pnl_gross == pytest.approx(100.0)

    def test_double_close_rejected(self, account):
        place_long(account)
        account.close_order("t1", 101.0)
        with pytest.raises(OrderError, match="already closed"):
            account.close_order("t1", 101.0)

    def test_slippage_applied(self):
        acc = PaperAccount(settings=PaperSettings(starting_balance=10_000.0,
                                                  commission_bps=0.0, slippage_bps=100.0),
                           risk_limits=RiskSettings(max_position_pct=100.0,
                                                    min_risk_reward=0.1))
        o = acc.place_order(symbol="A", side="long", entry=100.0, stop_loss=90.0,
                            take_profit=120.0, client_order_id="sl")
        assert o.filled_entry == pytest.approx(101.0)  # +1% slip


class TestStopsTargets:
    def test_stop_loss_sweep(self, account):
        place_long(account)
        closed = account.update_market("BTC-USD", high=105.0, low=89.0, close=90.0)
        assert len(closed) == 1
        assert closed[0].order.exit_reason == "stop_loss"
        assert closed[0].order.exit_price == pytest.approx(90.0)

    def test_take_profit_sweep(self, account):
        place_long(account)
        closed = account.update_market("BTC-USD", high=121.0, low=100.0, close=119.0)
        assert len(closed) == 1
        assert closed[0].order.exit_reason == "take_profit"

    def test_other_symbol_untouched(self, account):
        place_long(account)
        assert account.update_market("ETH-USD", 200, 50, 100) == []
        assert "t1" in account.open_orders

    def test_short_stop_sweep(self, account):
        account.place_order(symbol="ETH-USD", side="short", entry=100.0,
                            stop_loss=110.0, take_profit=80.0, client_order_id="s1")
        closed = account.update_market("ETH-USD", high=111.0, low=95.0, close=109.0)
        assert closed[0].order.exit_reason == "stop_loss"


class TestMetrics:
    def test_full_summary(self, account):
        place_long(account, "w1")
        account.close_order("w1", 110.0)
        place_long(account, "l1")
        account.close_order("l1", 95.0)
        trades = [t.to_dict() for t in account.history]
        equity = [p["equity"] for p in account.equity_curve]
        summary = full_summary(trades, equity, 10_000.0)
        assert summary["trades"] == 2
        assert summary["wins"] == 1
        assert summary["win_rate_pct"] == 50.0
        assert summary["drawdown"]["max_drawdown"] >= 0
        assert "weekly" in summary["by_period"]

    def test_max_drawdown_math(self):
        dd = max_drawdown([100, 120, 90, 110])
        assert dd["max_drawdown_pct"] == pytest.approx(-25.0)
        assert dd["max_drawdown"] == pytest.approx(30.0)
