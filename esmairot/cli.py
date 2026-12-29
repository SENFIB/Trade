"""Qt-free command line: headless self-test and offline CSV analysis.

Used by CI to prove the frozen Windows EXE actually works
(``ESMAIROTrade.exe --smoke``), and by users for quick offline checks.
Never imports Qt, so it runs anywhere Python runs.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path


def bundle_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "esmairo_data"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def run_smoke() -> dict:
    """Full pipeline self-test on the bundled sample. Raises on any failure."""
    from .analysis_engine import AnalysisEngine
    from .analysis_report import build_report
    from .data_providers import CsvProvider
    from .paper_engine import PaperAccount
    from .strategy_backtest import BacktestConfig, Backtester
    from .strategy_library import create_strategy

    sample = bundle_root() / "data_samples" / "BTC-15m-sample.csv"
    if not sample.exists():
        raise FileNotFoundError(f"Bundled sample missing: {sample}")
    provider = CsvProvider(sample.parent)
    data = provider.fetch("BTC-15m-sample", "15m")
    result = AnalysisEngine().analyze(data)
    report = build_report(result, data.meta)
    backtest = Backtester(BacktestConfig(train_fraction=0.7)).run(
        create_strategy("ema_cross"), data.df
    )
    account = PaperAccount()
    price = float(data.df["close"].iloc[-1])
    atr = result.indicator_snapshot.get("atr") or price * 0.01
    order = account.place_order(
        symbol="SMOKE", side="long", entry=price,
        stop_loss=price - 2 * atr, take_profit=price + 3 * atr,
        risk_amount=5.0, client_order_id="smoke-1",
        market_context={"atr": atr, "atr_z": 0.0, "volume_ratio": 1.0},
    )
    trade = account.close_order("smoke-1", price + atr, "smoke")
    return {
        "status": "ok",
        "bars": len(data.df),
        "last_price": round(price, 2),
        "verdict": result.verdict,
        "signal": result.signal_label,
        "score": result.score,
        "confidence": result.confidence,
        "report_sections": sorted(report.keys()),
        "backtest_trades": backtest.full["trades"],
        "backtest_return_pct": backtest.full["total_return_pct"],
        "paper_order": order.client_order_id,
        "paper_pnl_net": round(trade.pnl_net, 2),
        "paper_equity": round(account.equity(), 2),
    }


def analyze_csv(path: str, timeframe: str = "15m") -> dict:
    """Analyze a local OHLCV CSV offline; print-friendly compact summary."""
    from .analysis_engine import AnalysisEngine
    from .analysis_report import build_report
    from .analysis_scenarios import build_scenarios
    from .data_providers import CsvProvider

    csv_path = Path(path)
    provider = CsvProvider(csv_path.parent)
    data = provider.fetch(csv_path.stem, timeframe)
    result = AnalysisEngine().analyze(data)
    bullish, bearish = build_scenarios(result)
    return {
        "symbol": result.symbol,
        "timeframe": result.timeframe,
        "price": result.price,
        "verdict": result.verdict,
        "signal": result.signal_label,
        "score": result.score,
        "confidence": result.confidence,
        "regime": result.trend_regime,
        "bullish_targets": bullish.targets,
        "bullish_invalidation": bullish.invalidation,
        "bearish_targets": bearish.targets,
        "bearish_invalidation": bearish.invalidation,
        "risks": build_report(result, data.meta)["risks"][:6],
        "provider": data.meta.provider,
        "bars": data.meta.bars,
    }


def build_parser() -> argparse.ArgumentParser:
    from . import BRAND

    parser = argparse.ArgumentParser(
        prog=BRAND["product"],
        description="ESMAIRO Trade headless tools (no window needed).",
    )
    parser.add_argument("--smoke", action="store_true",
                        help="Run the full pipeline self-test and print JSON.")
    parser.add_argument("--analyze-csv", metavar="PATH", default=None,
                        help="Analyze a local OHLCV CSV file offline.")
    parser.add_argument("--timeframe", default="15m",
                        help="Timeframe label for --analyze-csv (default: 15m).")
    parser.add_argument("--version", action="store_true",
                        help="Print the product version.")
    return parser


def main(argv: list[str] | None = None) -> int:
    from . import BRAND

    # Windows consoles default to cp1252: force UTF-8 so Persian/emoji output
    # never crashes the frozen EXE or piped callers.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        if args.version:
            print(f"{BRAND['product']} {BRAND['version']}")
            return 0
        if args.smoke:
            print(json.dumps(run_smoke(), ensure_ascii=False, indent=1))
            return 0
        if args.analyze_csv:
            print(json.dumps(analyze_csv(args.analyze_csv, args.timeframe),
                             ensure_ascii=False, indent=1))
            return 0
        build_parser().print_help()
        return 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
