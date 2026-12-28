"""Event-driven backtester: no look-ahead, train/test split, benchmark compare.

Execution model: a signal computed on bar t's close is filled at bar t+1's
open (plus slippage). Stops/targets (when the strategy defines them) are
checked against each bar's high/low with stop-priority on ambiguous bars.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from .config import PaperSettings
from .paper_metrics import full_summary
from .strategy_base import Signal, Strategy
from .utils_errors import BacktestError


@dataclass
class BacktestConfig:
    starting_balance: float = 10_000.0
    commission_bps: float = 5.0
    slippage_bps: float = 2.0
    position_pct: float = 100.0     # % of equity per position (long-only sizing)
    allow_short: bool = False
    train_fraction: float = 0.7     # walk-forward style split; 1.0 disables
    benchmark: str = "buy_hold"     # or "none"


@dataclass
class BacktestResult:
    strategy_id: str
    strategy_version: str
    params: dict
    config: BacktestConfig
    split: dict = field(default_factory=dict)
    train: dict = field(default_factory=dict)
    test: dict = field(default_factory=dict)
    full: dict = field(default_factory=dict)
    benchmark: dict = field(default_factory=dict)
    trades: list[dict] = field(default_factory=list)
    equity_curve: list[float] = field(default_factory=list)
    timestamps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "params": dict(self.params),
            "config": self.config.__dict__,
            "split": dict(self.split),
            "train": dict(self.train),
            "test": dict(self.test),
            "full": dict(self.full),
            "benchmark": dict(self.benchmark),
            "trades": list(self.trades),
            "equity_curve": list(self.equity_curve),
            "timestamps": list(self.timestamps),
            "warnings": list(self.warnings),
        }


class Backtester:
    def __init__(self, config: BacktestConfig | None = None):
        self.config = config or BacktestConfig()
        if not 0 < self.config.position_pct <= 100:
            raise BacktestError("position_pct must be within (0, 100].")
        if not 0.5 <= self.config.train_fraction <= 1.0:
            raise BacktestError("train_fraction must be within [0.5, 1.0].")

    # --------------------------------------------------------------------- run
    def run(self, strategy: Strategy, df: pd.DataFrame) -> BacktestResult:
        if df is None or len(df) < 60:
            raise BacktestError("Need at least 60 bars for a backtest.")
        df = df.copy()
        required = {"open", "high", "low", "close"}
        if not required.issubset(set(df.columns)):
            raise BacktestError(f"Dataframe must contain {sorted(required)}.")

        position = strategy.generate(df).fillna(0).astype(int)
        if not strategy.params.get("allow_short", True) or not self.config.allow_short:
            position = position.clip(lower=0)
        stop_pct, target_pct = strategy.stop_target_pct()

        n = len(df)
        split_idx = int(n * self.config.train_fraction) if self.config.train_fraction < 1.0 else n
        warnings: list[str] = []
        if self.config.train_fraction < 1.0:
            warnings.append(
                f"Train/test split at bar {split_idx}/{n} "
                f"({df.index[split_idx - 1] if split_idx < n else df.index[-1]}). "
                "Judge the strategy on TEST metrics, not train."
            )
        else:
            warnings.append("No train/test split — in-sample metrics only; treat as optimistic.")

        equity, trades, equity_curve, stamps, trade_events = self._simulate(
            df, position, stop_pct, target_pct
        )
        full = full_summary(trade_events, equity_curve, self.config.starting_balance)
        train = full_summary(
            [t for t in trade_events if t["_exit_idx"] < split_idx],
            equity_curve[:split_idx], self.config.starting_balance,
        ) if split_idx < n else {}
        test = full_summary(
            [t for t in trade_events if t["_exit_idx"] >= split_idx],
            equity_curve[split_idx - 1:], equity_curve[split_idx - 1],
        ) if split_idx < n else {}
        for t in trade_events:
            t.pop("_exit_idx", None)
        benchmark = self._buy_hold(df) if self.config.benchmark == "buy_hold" else {}
        if benchmark and full.get("total_return_pct") is not None:
            full["excess_vs_benchmark_pct"] = round(
                full["total_return_pct"] - benchmark.get("total_return_pct", 0.0), 2
            )
        if len(trade_events) < 30:
            warnings.append(
                f"Only {len(trade_events)} trades — statistically thin; "
                "do NOT claim profitability from this sample."
            )
        return BacktestResult(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.version,
            params=dict(strategy.params),
            config=self.config,
            split={"split_idx": split_idx, "bars": n,
                   "split_at": str(df.index[split_idx]) if split_idx < n else None},
            train=train, test=test, full=full, benchmark=benchmark,
            trades=trade_events, equity_curve=equity_curve, timestamps=stamps,
            warnings=warnings,
        )

    # ---------------------------------------------------------------- simulate
    def _simulate(self, df, position, stop_pct, target_pct):
        cfg = self.config
        cash = cfg.starting_balance
        equity_curve = [cash]
        stamps = [str(df.index[0])]
        trades: list[dict] = []
        shares = 0.0
        entry_px = 0.0
        entry_idx = 0
        entry_fee = 0.0
        side = 0  # current live position; target = position shifted by 1 (next-open fill)

        opens = df["open"].to_numpy()
        highs = df["high"].to_numpy()
        lows = df["low"].to_numpy()
        closes = df["close"].to_numpy()
        targets = position.to_numpy()

        def fee(notional: float) -> float:
            return abs(notional) * cfg.commission_bps / 10_000.0

        def slip_buy(px: float) -> float:
            return px * (1 + cfg.slippage_bps / 10_000.0)

        def slip_sell(px: float) -> float:
            return px * (1 - cfg.slippage_bps / 10_000.0)

        for i in range(1, len(df)):
            # Live position follows yesterday's signal (next-open execution).
            target = int(targets[i - 1])
            px_open = opens[i]

            # 1) manage the open position against this bar (SL/TP/flip/exit).
            if side != 0:
                stop_px: float | None = None
                tgt_px: float | None = None
                if stop_pct:
                    stop_px = entry_px * (1 - stop_pct) if side == 1 else entry_px * (1 + stop_pct)
                if target_pct:
                    tgt_px = entry_px * (1 + target_pct) if side == 1 else entry_px * (1 - target_pct)
                exit_px: float | None = None
                reason = ""
                if side == 1:
                    # Stop has priority when both trigger inside one bar (conservative).
                    if stop_px is not None and lows[i] <= stop_px:
                        exit_px, reason = min(px_open, stop_px), "stop_loss"
                    elif tgt_px is not None and highs[i] >= tgt_px:
                        exit_px, reason = tgt_px, "take_profit"
                else:
                    if stop_px is not None and highs[i] >= stop_px:
                        exit_px, reason = max(px_open, stop_px), "stop_loss"
                    elif tgt_px is not None and lows[i] <= tgt_px:
                        exit_px, reason = tgt_px, "take_profit"
                if exit_px is None and target != side:
                    exit_px, reason = px_open, "signal_flip" if target != 0 else "signal_exit"
                if exit_px is not None:
                    fill = slip_sell(exit_px) if side == 1 else slip_buy(exit_px)
                    proceeds = shares * fill
                    f = fee(proceeds)
                    if side == 1:
                        cash += proceeds - f
                    else:
                        # Short unwind: entry credited sale proceeds; now buy back.
                        cash -= proceeds + f
                    pnl_gross = (fill - entry_px) * shares if side == 1 else (entry_px - fill) * shares
                    pnl_net = pnl_gross - entry_fee - f
                    trades.append({
                        "symbol": "BACKTEST",
                        "side": "long" if side == 1 else "short",
                        "quantity": round(shares, 6),
                        "filled_entry": round(entry_px, 6),
                        "exit_price": round(fill, 6),
                        "exit_reason": reason,
                        "pnl_gross": round(pnl_gross, 2),
                        "pnl_net": round(pnl_net, 2),
                        "fees_paid": round(entry_fee + f, 2),
                        "created_at": str(df.index[entry_idx]),
                        "closed_at": str(df.index[i]),
                        "_exit_idx": i,
                    })
                    shares, entry_px, side = 0.0, 0.0, 0

            # 2) enter the new target position at this bar's open.
            if side == 0 and target != 0:
                equity_now = cash
                notional = equity_now * cfg.position_pct / 100.0
                fill = slip_buy(px_open) if target == 1 else slip_sell(px_open)
                shares = notional / fill
                entry_fee = fee(notional)
                cash -= entry_fee
                if target == 1:
                    cash -= shares * fill
                else:
                    cash += shares * fill  # short proceeds (simplified margin)
                entry_px, entry_idx, side = fill, i, target

            # 3) mark to market on close.
            if side == 1:
                eq = cash + shares * closes[i]
            elif side == -1:
                eq = cash - shares * closes[i]
            else:
                eq = cash
            equity_curve.append(round(eq, 2))
            stamps.append(str(df.index[i]))

        # Liquidate any dangling position at the final close.
        if side != 0:
            fill = slip_sell(closes[-1]) if side == 1 else slip_buy(closes[-1])
            proceeds = shares * fill
            f = fee(proceeds)
            if side == 1:
                cash += proceeds - f
            else:
                cash -= proceeds + f
            pnl_gross = (fill - entry_px) * shares if side == 1 else (entry_px - fill) * shares
            pnl_net = pnl_gross - entry_fee - f
            trades.append({
                "symbol": "BACKTEST", "side": "long" if side == 1 else "short",
                "quantity": round(shares, 6), "filled_entry": round(entry_px, 6),
                "exit_price": round(fill, 6), "exit_reason": "end_of_data",
                "pnl_gross": round(pnl_gross, 2), "pnl_net": round(pnl_net, 2),
                "fees_paid": round(entry_fee + f, 2),
                "created_at": str(df.index[entry_idx]), "closed_at": str(df.index[-1]),
                "_exit_idx": len(df) - 1,
            })
            equity_curve.append(round(cash, 2))
            stamps.append(str(df.index[-1]) + " (liquidated)")

        return cash, trades, equity_curve, stamps, trades

    # --------------------------------------------------------------- benchmark
    def _buy_hold(self, df: pd.DataFrame) -> dict:
        cfg = PaperSettings()
        start, end = float(df["open"].iloc[1]), float(df["close"].iloc[-1])
        # Buy at second open (same earliest fill as strategies), hold to end.
        fee_in = start and (cfg.commission_bps / 10_000.0)
        ret = (end - start) / start * 100 if start else 0.0
        return {
            "name": "buy_and_hold",
            "total_return_pct": round(ret, 2),
            "note": "Passive buy-and-hold from first tradable open to last close (no fees).",
        }
