"""Paper-trading engine: simulated accounts, orders, fills and accounting.

SIMULATION ONLY — this module never touches real money, real brokers or real
bank accounts. There is intentionally no execution adapter to any live venue.
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

from .config import PaperSettings, RiskSettings
from .paper_models import ClosedTrade, OrderSide, OrderStatus, PaperOrder, utcnow
from .risk_manager import PortfolioState, RiskManager, TradeIntent
from .utils_errors import OrderError

log = logging.getLogger("esmairot.paper")


class PaperAccount:
    """One simulated account with full order/trade history."""

    def __init__(
        self,
        name: str = "default",
        settings: PaperSettings | None = None,
        risk_limits: RiskSettings | None = None,
        starting_balance: float | None = None,
    ):
        self.settings = settings or PaperSettings()
        self.risk = RiskManager(risk_limits or RiskSettings())
        self.name = name
        self.starting_balance = float(
            starting_balance if starting_balance is not None
            else self.settings.starting_balance
        )
        if self.starting_balance <= 0:
            raise ValueError("Starting balance must be positive.")
        self.cash = self.starting_balance
        self.orders: dict[str, PaperOrder] = {}   # client_order_id -> order
        self.open_orders: dict[str, PaperOrder] = {}
        self.history: list[ClosedTrade] = []
        self.equity_curve: list[dict] = []
        self.paused = False
        self._record_snapshot("account_created")

    # ------------------------------------------------------------------ orders
    def place_order(
        self,
        *,
        symbol: str,
        side: str,
        entry: float,
        stop_loss: float,
        take_profit: float | None = None,
        quantity: float | None = None,
        risk_amount: float | None = None,
        client_order_id: str | None = None,
        strategy: str = "",
        notes: str = "",
        market_context: dict | None = None,
    ) -> PaperOrder:
        """Validate via the risk manager, then book the simulated order.

        Raises :class:`OrderError` on duplicates and :class:`RiskRejectedError`
        when risk limits are breached.
        """
        if self.paused:
            raise OrderError("Simulation is paused — resume before placing orders.")
        client_order_id = client_order_id or f"ord-{uuid.uuid4().hex[:12]}"
        if client_order_id in self.orders:
            raise OrderError(
                f"Duplicate client_order_id {client_order_id!r} — order already booked "
                "(idempotency guard against double fills)."
            )
        side_norm = side.strip().lower()
        if side_norm not in {"long", "short"}:
            raise OrderError(f"Invalid side: {side!r}")
        if not symbol or not str(symbol).strip():
            raise OrderError("Symbol is required.")

        ctx = market_context or {}
        portfolio = PortfolioState(
            equity=self.equity(),
            open_trades=len(self.open_orders),
            aggregate_risk=self.open_risk(),
            paused=self.paused,
        )
        decision = self.risk.evaluate(
            TradeIntent(symbol=symbol, side=side_norm, entry=entry,
                        stop_loss=stop_loss, take_profit=take_profit,
                        quantity=quantity, risk_amount=risk_amount),
            portfolio,
            atr=ctx.get("atr"),
            atr_z=ctx.get("atr_z"),
            volume_ratio=ctx.get("volume_ratio"),
            data_stale=bool(ctx.get("data_stale", False)),
        )
        if not decision.approved:
            rejected = PaperOrder(
                client_order_id=client_order_id, symbol=symbol, side=side_norm,
                quantity=quantity or 0.0, entry=entry, stop_loss=stop_loss,
                take_profit=take_profit, status=OrderStatus.REJECTED.value,
                strategy=strategy, notes="; ".join(decision.reasons),
            )
            self.orders[client_order_id] = rejected
            decision.raise_if_rejected()

        filled_entry = self._apply_slippage(entry, side_norm)
        fee = self._fee(filled_entry * decision.quantity)
        order = PaperOrder(
            client_order_id=client_order_id,
            symbol=str(symbol).strip().upper(),
            side=side_norm,
            quantity=decision.quantity,
            entry=entry,
            filled_entry=filled_entry,
            stop_loss=stop_loss,
            take_profit=take_profit,
            status=OrderStatus.OPEN.value,
            filled_at=utcnow(),
            fees_paid=fee,
            strategy=strategy,
            notes=notes or "; ".join(decision.reasons),
        )
        self.cash -= fee
        self.orders[client_order_id] = order
        self.open_orders[client_order_id] = order
        log.info("Paper OPEN %s %s %s @ %s (risk %.2f)", client_order_id, side_norm,
                 order.symbol, filled_entry, decision.risk_amount)
        self._record_snapshot(f"open:{client_order_id}")
        return order

    def close_order(
        self, client_order_id: str, exit_price: float, reason: str = "manual"
    ) -> ClosedTrade:
        order = self.open_orders.get(client_order_id)
        if order is None:
            known = self.orders.get(client_order_id)
            if known is not None and known.status == OrderStatus.CLOSED.value:
                raise OrderError(f"Order {client_order_id!r} is already closed.")
            raise OrderError(f"Unknown open order: {client_order_id!r}")
        if not exit_price > 0:
            raise OrderError("Exit price must be positive.")
        exit_filled = self._apply_slippage(exit_price, "short" if order.side == "long" else "long")
        direction = 1.0 if order.side == OrderSide.LONG.value else -1.0
        pnl_gross = direction * (exit_filled - order.filled_entry) * order.quantity
        exit_fee = self._fee(exit_filled * order.quantity)
        order.fees_paid += exit_fee
        pnl_net = pnl_gross - order.fees_paid
        order.status = OrderStatus.CLOSED.value
        order.exit_price = exit_filled
        order.exit_reason = reason
        order.closed_at = utcnow()
        self.cash += pnl_gross - exit_fee
        del self.open_orders[client_order_id]
        trade = ClosedTrade(
            order=order, pnl_gross=pnl_gross, pnl_net=pnl_net,
            return_pct=(pnl_net / (order.filled_entry * order.quantity) * 100
                        if order.filled_entry * order.quantity else 0.0),
        )
        self.history.append(trade)
        log.info("Paper CLOSE %s @ %s (%s) pnl_net=%.2f", client_order_id, exit_filled, reason, pnl_net)
        self._record_snapshot(f"close:{client_order_id}")
        return trade

    def cancel_order(self, client_order_id: str) -> PaperOrder:
        order = self.open_orders.get(client_order_id)
        if order is None:
            raise OrderError(f"Unknown open order: {client_order_id!r}")
        order.status = OrderStatus.CANCELLED.value
        order.closed_at = utcnow()
        del self.open_orders[client_order_id]
        self._record_snapshot(f"cancel:{client_order_id}")
        return order

    # ------------------------------------------------------------ stop/target
    def update_market(self, symbol: str, high: float, low: float, close: float) -> list[ClosedTrade]:
        """Feed one bar per symbol; trigger simulated SL/TP fills. Returns closed trades."""
        closed: list[ClosedTrade] = []
        for oid, order in list(self.open_orders.items()):
            if order.symbol != str(symbol).strip().upper():
                continue
            exit_px: float | None = None
            reason = ""
            if order.side == OrderSide.LONG.value:
                if low <= order.stop_loss:
                    exit_px, reason = order.stop_loss, "stop_loss"
                elif order.take_profit and high >= order.take_profit:
                    exit_px, reason = order.take_profit, "take_profit"
            else:
                if high >= order.stop_loss:
                    exit_px, reason = order.stop_loss, "stop_loss"
                elif order.take_profit and low <= order.take_profit:
                    exit_px, reason = order.take_profit, "take_profit"
            if exit_px is not None:
                closed.append(self.close_order(oid, exit_px, reason))
        if closed:
            self._record_snapshot("sl_tp_sweep")
        return closed

    # --------------------------------------------------------------- accounting
    def equity(self, mark_prices: dict[str, float] | None = None) -> float:
        total = self.cash
        marks = mark_prices or {}
        for order in self.open_orders.values():
            px = marks.get(order.symbol, order.filled_entry)
            direction = 1.0 if order.side == OrderSide.LONG.value else -1.0
            total += direction * (px - order.filled_entry) * order.quantity
        return total

    def open_risk(self) -> float:
        risk = 0.0
        for order in self.open_orders.values():
            risk += abs(order.filled_entry - order.stop_loss) * order.quantity
        return risk

    def pause(self) -> None:
        self.paused = True
        self._record_snapshot("paused")

    def resume(self) -> None:
        self.paused = False
        self._record_snapshot("resumed")

    def reset(self, starting_balance: float | None = None) -> None:
        """Restart the simulation with a fresh balance and empty history."""
        balance = float(starting_balance or self.starting_balance)
        if balance <= 0:
            raise ValueError("Starting balance must be positive.")
        self.starting_balance = balance
        self.cash = balance
        self.orders.clear()
        self.open_orders.clear()
        self.history.clear()
        self.equity_curve.clear()
        self.paused = False
        self._record_snapshot("account_reset")

    # ----------------------------------------------------------------- helpers
    def _fee(self, notional: float) -> float:
        return abs(notional) * self.settings.commission_bps / 10_000.0

    def _apply_slippage(self, price: float, side: str) -> float:
        bps = self.settings.slippage_bps / 10_000.0
        return price * (1 + bps) if side == "long" else price * (1 - bps)

    def _record_snapshot(self, event: str) -> None:
        self.equity_curve.append({
            "timestamp": utcnow().isoformat(),
            "event": event,
            "equity": round(self.equity(), 2),
            "cash": round(self.cash, 2),
            "open_positions": len(self.open_orders),
            "open_risk": round(self.open_risk(), 2),
        })

    # ------------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "starting_balance": self.starting_balance,
            "cash": self.cash,
            "equity": self.equity(),
            "base_currency": self.settings.base_currency,
            "commission_bps": self.settings.commission_bps,
            "slippage_bps": self.settings.slippage_bps,
            "paused": self.paused,
            "open_orders": [o.to_dict() for o in self.open_orders.values()],
            "history": [t.to_dict() for t in self.history],
            "equity_curve": list(self.equity_curve),
        }

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        return path
