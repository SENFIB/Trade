"""Paper-trading domain models: accounts, orders, trades, snapshots."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class OrderStatus(str, Enum):
    PENDING = "pending"
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


class OrderSide(str, Enum):
    LONG = "long"
    SHORT = "short"


@dataclass
class PaperOrder:
    client_order_id: str       # idempotency key supplied by the caller/UI
    symbol: str
    side: str
    quantity: float
    entry: float               # requested entry
    filled_entry: float = 0.0  # after slippage
    stop_loss: float = 0.0
    take_profit: float | None = None
    status: str = OrderStatus.PENDING.value
    created_at: datetime = field(default_factory=utcnow)
    filled_at: datetime | None = None
    closed_at: datetime | None = None
    exit_price: float | None = None
    exit_reason: str = ""
    fees_paid: float = 0.0
    strategy: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_order_id": self.client_order_id,
            "symbol": self.symbol,
            "side": self.side,
            "quantity": self.quantity,
            "entry": self.entry,
            "filled_entry": self.filled_entry,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "filled_at": self.filled_at.isoformat() if self.filled_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "exit_price": self.exit_price,
            "exit_reason": self.exit_reason,
            "fees_paid": round(self.fees_paid, 4),
            "strategy": self.strategy,
            "notes": self.notes,
        }


@dataclass
class ClosedTrade:
    order: PaperOrder
    pnl_gross: float
    pnl_net: float
    return_pct: float          # vs position notional
    holding_bars: int = 0

    def to_dict(self) -> dict[str, Any]:
        d = self.order.to_dict()
        d.update({
            "pnl_gross": round(self.pnl_gross, 4),
            "pnl_net": round(self.pnl_net, 4),
            "return_pct": round(self.return_pct, 4),
            "holding_bars": self.holding_bars,
        })
        return d


@dataclass
class AccountSnapshot:
    timestamp: datetime
    equity: float
    cash: float
    open_positions: int
    open_risk: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "equity": round(self.equity, 2),
            "cash": round(self.cash, 2),
            "open_positions": self.open_positions,
            "open_risk": round(self.open_risk, 2),
        }
