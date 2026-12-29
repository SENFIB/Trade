"""Performance metrics for paper accounts and backtests."""

from __future__ import annotations

import math
from datetime import datetime

import pandas as pd


def max_drawdown(equity: pd.Series | list[float]) -> dict:
    s = pd.Series(list(equity), dtype=float)
    if s.empty:
        return {"max_drawdown": 0.0, "max_drawdown_pct": 0.0, "peak_idx": 0, "trough_idx": 0}
    peak = s.cummax()
    dd = (s - peak) / peak.replace(0, float("nan"))
    dd = dd.fillna(0.0)
    trough = int(dd.idxmin())
    peak_idx = int(s.loc[:trough].idxmax()) if trough >= 0 else 0
    return {
        "max_drawdown": round(float((peak - s).max()), 2),
        "max_drawdown_pct": round(float(dd.min() * 100), 2),
        "peak_idx": peak_idx,
        "trough_idx": trough,
    }


def summarize_trades(trades: list[dict], starting_balance: float) -> dict:
    """Closed-trade statistics shared by paper accounts and backtests."""
    pnls = [float(t.get("pnl_net", 0.0)) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    total_net = sum(pnls)
    n = len(pnls)
    rets = []
    for t in trades:
        notional = abs(float(t.get("filled_entry", 0) or 0) * float(t.get("quantity", 0) or 0))
        rets.append(float(t.get("pnl_net", 0)) / notional if notional else 0.0)
    avg_r = sum(rets) / n if n else 0.0
    expectancy = total_net / n if n else 0.0
    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / n * 100, 2) if n else 0.0,
        "total_pnl_net": round(total_net, 2),
        "total_return_pct": round(total_net / starting_balance * 100, 2) if starting_balance else 0.0,
        "profit_factor": round(gross_win / gross_loss, 3) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0),
        "avg_pnl": round(expectancy, 2),
        "avg_return_per_trade_pct": round(avg_r * 100, 3),
        "best_trade": round(max(pnls, default=0.0), 2),
        "worst_trade": round(min(pnls, default=0.0), 2),
    }


def sharpe_ratio(equity: pd.Series | list[float], periods_per_year: int = 252) -> float:
    s = pd.Series(list(equity), dtype=float)
    if len(s) < 3:
        return 0.0
    rets = s.pct_change().dropna()
    if rets.std() == 0 or math.isnan(rets.std()):
        return 0.0
    return round(float(rets.mean() / rets.std() * math.sqrt(periods_per_year)), 3)


def performance_by_period(trades: list[dict]) -> dict:
    """Group closed-trade P&L by ISO week and calendar month."""
    by_week: dict[str, float] = {}
    by_month: dict[str, float] = {}
    for t in trades:
        ts = t.get("closed_at") or t.get("created_at")
        try:
            dt = datetime.fromisoformat(str(ts))
        except (TypeError, ValueError):
            continue
        week = f"{dt.isocalendar().year}-W{dt.isocalendar().week:02d}"
        month = f"{dt.year}-{dt.month:02d}"
        by_week[week] = by_week.get(week, 0.0) + float(t.get("pnl_net", 0))
        by_month[month] = by_month.get(month, 0.0) + float(t.get("pnl_net", 0))
    return {
        "weekly": {k: round(v, 2) for k, v in sorted(by_week.items())},
        "monthly": {k: round(v, 2) for k, v in sorted(by_month.items())},
    }


def full_summary(trades: list[dict], equity_curve: list[float], starting_balance: float) -> dict:
    out = summarize_trades(trades, starting_balance)
    out["drawdown"] = max_drawdown(equity_curve)
    out["sharpe_approx"] = sharpe_ratio(equity_curve)
    out["by_period"] = performance_by_period(trades)
    out["final_equity"] = round(float(equity_curve[-1]), 2) if equity_curve else round(starting_balance, 2)
    return out
