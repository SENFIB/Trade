"""Pre-trade risk manager for paper trading.

Every simulated order is validated *before* booking: position size, stop
distance, risk:reward, equity-at-risk, concurrent-trade count, aggregate risk
and abnormal-market guards. Rejections always carry human-readable reasons.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import RiskSettings
from .utils_errors import RiskRejectedError


@dataclass
class TradeIntent:
    symbol: str
    side: str            # "long" | "short"
    entry: float
    stop_loss: float
    take_profit: float | None = None
    quantity: float | None = None      # base units; computed when None
    risk_amount: float | None = None   # quote currency; computed when None


@dataclass
class PortfolioState:
    equity: float
    open_trades: int = 0
    aggregate_risk: float = 0.0        # quote currency currently at risk
    paused: bool = False


@dataclass
class RiskDecision:
    approved: bool
    quantity: float = 0.0
    risk_amount: float = 0.0
    risk_pct: float = 0.0
    position_value: float = 0.0
    position_pct: float = 0.0
    risk_reward: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def raise_if_rejected(self) -> "RiskDecision":
        if not self.approved:
            raise RiskRejectedError(
                "Paper trade rejected by risk manager: " + "; ".join(self.reasons),
                reasons=self.reasons,
            )
        return self


class RiskManager:
    def __init__(self, limits: RiskSettings | None = None):
        self.limits = limits or RiskSettings()

    # ------------------------------------------------------------------ check
    def evaluate(
        self,
        intent: TradeIntent,
        portfolio: PortfolioState,
        *,
        atr: float | None = None,
        atr_z: float | None = None,
        volume_ratio: float | None = None,
        data_stale: bool = False,
    ) -> RiskDecision:
        reasons: list[str] = []
        side = intent.side.strip().lower()
        if side not in {"long", "short"}:
            return RiskDecision(False, reasons=[f"Invalid side: {intent.side!r}"])
        if not (intent.entry > 0 and intent.stop_loss > 0):
            return RiskDecision(False, reasons=["Entry and stop-loss must be positive prices."])
        if side == "long" and intent.stop_loss >= intent.entry:
            return RiskDecision(False, reasons=["Long stop-loss must be below entry."])
        if side == "short" and intent.stop_loss <= intent.entry:
            return RiskDecision(False, reasons=["Short stop-loss must be above entry."])
        if portfolio.equity <= 0:
            return RiskDecision(False, reasons=["Account equity is not positive."])
        if portfolio.paused:
            return RiskDecision(False, reasons=["Simulation is paused — resume to place paper trades."])
        if data_stale:
            reasons.append("Market data is stale — refusing to price a trade on old data.")

        stop_distance = abs(intent.entry - intent.stop_loss)
        stop_pct = stop_distance / intent.entry

        # 1) stop distance sanity vs volatility
        if atr and atr > 0:
            mult = stop_distance / atr
            if mult > self.limits.max_atr_multiple_sl:
                reasons.append(
                    f"Stop is {mult:.1f}x ATR — wider than the {self.limits.max_atr_multiple_sl}x limit."
                )
            if mult < 0.25:
                reasons.append(
                    f"Stop is only {mult:.2f}x ATR — likely noise, too tight to be meaningful."
                )

        # 2) risk:reward
        rr = 0.0
        if intent.take_profit and intent.take_profit > 0:
            reward = (intent.take_profit - intent.entry) if side == "long" else (intent.entry - intent.take_profit)
            if reward <= 0:
                reasons.append("Take-profit is on the wrong side of entry.")
            else:
                rr = reward / stop_distance
                if rr < self.limits.min_risk_reward * (1 - 1e-9):
                    reasons.append(
                        f"Risk:reward {rr:.2f} is below the minimum {self.limits.min_risk_reward:.2f}."
                    )
        else:
            reasons.append("No take-profit given — R:R cannot be verified (minimum "
                           f"{self.limits.min_risk_reward:.2f} required).")

        # 3) size from risk budget
        max_risk = portfolio.equity * self.limits.max_risk_per_trade_pct / 100.0
        risk_amount = intent.risk_amount if intent.risk_amount and intent.risk_amount > 0 else max_risk
        if risk_amount > max_risk * (1 + 1e-9):
            reasons.append(
                f"Risk {risk_amount:,.2f} exceeds per-trade budget {max_risk:,.2f} "
                f"({self.limits.max_risk_per_trade_pct}% of equity)."
            )
        quantity = intent.quantity if intent.quantity and intent.quantity > 0 else risk_amount / stop_distance
        if intent.quantity and intent.quantity > 0:
            risk_amount = quantity * stop_distance
            if risk_amount > max_risk * (1 + 1e-9):
                reasons.append(
                    f"Given quantity risks {risk_amount:,.2f} > budget {max_risk:,.2f}."
                )
        position_value = quantity * intent.entry
        position_pct = position_value / portfolio.equity * 100
        if position_pct > self.limits.max_position_pct * (1 + 1e-9):
            reasons.append(
                f"Position {position_pct:.1f}% of equity exceeds the "
                f"{self.limits.max_position_pct}% cap."
            )

        # 4) portfolio-level guards
        if portfolio.open_trades >= self.limits.max_concurrent_trades:
            reasons.append(
                f"{portfolio.open_trades} trades already open (max {self.limits.max_concurrent_trades})."
            )
        agg_after = portfolio.aggregate_risk + risk_amount
        agg_cap = portfolio.equity * self.limits.max_aggregate_risk_pct / 100.0
        if agg_after > agg_cap * (1 + 1e-9):
            reasons.append(
                f"Aggregate risk {agg_after:,.2f} would exceed {agg_cap:,.2f} "
                f"({self.limits.max_aggregate_risk_pct}% of equity)."
            )

        # 5) abnormal market
        if atr_z is not None and atr_z >= self.limits.abnormal_atr_z:
            reasons.append(
                f"Abnormal volatility (ATR z-score {atr_z:.1f}) — stand aside."
            )
        if volume_ratio is not None and volume_ratio < 0.4:
            reasons.append(
                f"Volume {volume_ratio:.1f}x average — illiquid conditions, no fresh risk."
            )

        risk_pct = risk_amount / portfolio.equity * 100
        return RiskDecision(
            approved=not reasons,
            quantity=quantity,
            risk_amount=risk_amount,
            risk_pct=risk_pct,
            position_value=position_value,
            position_pct=position_pct,
            risk_reward=rr,
            reasons=reasons or ["All risk checks passed."],
        )

    # ------------------------------------------------------------------ sizing
    def size_for_risk(self, equity: float, entry: float, stop_loss: float) -> float:
        """Risk-based quantity: risk exactly the per-trade budget."""
        if entry <= 0 or stop_loss <= 0 or entry == stop_loss or equity <= 0:
            raise ValueError("Invalid inputs for position sizing.")
        budget = equity * self.limits.max_risk_per_trade_pct / 100.0
        return budget / abs(entry - stop_loss)
