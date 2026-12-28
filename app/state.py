"""Qt-free application state: data, analysis, paper account, persistence.

Kept free of PyQt imports so it can be unit-tested headless and reused by
any future front-end (CLI, web).
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from esmairot.analysis_engine import AnalysisEngine, AnalysisResult
from esmairot.analysis_mtf import MTFResult, MultiTimeframeAnalyzer
from esmairot.analysis_report import build_report
from esmairot.config import AppSettings
from esmairot.data_models import MarketData
from esmairot.data_providers import CompositeProvider
from esmairot.paper_engine import PaperAccount
from esmairot.paper_metrics import full_summary
from esmairot.strategy_backtest import BacktestConfig, Backtester, BacktestResult
from esmairot.strategy_library import create_strategy
from esmairot.utils_timeframes import MTF_PRESETS

log = logging.getLogger("esmairot.app")


class AppState:
    """Shared session state for the desktop UI."""

    def __init__(self, settings: AppSettings | None = None,
                 root: str | Path | None = None):
        self.settings = settings or AppSettings()
        self.root = Path(root or Path.cwd())
        self.provider = CompositeProvider(self.settings.data)
        self.engine = AnalysisEngine()
        self.mtf = MultiTimeframeAnalyzer(provider=self.provider, engine=self.engine)

        self.symbol_query: str = "BTC"
        self.timeframe: str = "15m"
        self.data: dict[tuple[str, str], MarketData] = {}
        self.reports: dict[str, dict] = {}       # report_id -> report dict
        self.backtests: dict[str, BacktestResult] = {}
        self.watchlist: list[str] = ["BTC", "ETH", "SOL", "AAPL", "NVDA",
                                     "EUR/USD", "طلا", "SPX"]

        self.accounts_dir = self.root / "paper_accounts"
        self.reports_dir = self.root / "reports"
        self.accounts_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.account = PaperAccount(name="main", settings=self.settings.paper,
                                    risk_limits=self.settings.risk)
        self._load_account()

    # ------------------------------------------------------------------ data
    def current_key(self) -> tuple[str, str]:
        return (self.symbol_query.strip() or "BTC", self.timeframe)

    def fetch(self, query: str | None = None, timeframe: str | None = None,
              *, use_cache: bool = True) -> MarketData:
        query = (query or self.symbol_query).strip() or "BTC"
        timeframe = timeframe or self.timeframe
        data = self.provider.fetch(query, timeframe, use_cache=use_cache)
        self.symbol_query = query
        self.timeframe = timeframe
        self.data[(query, timeframe)] = data
        return data

    def current_data(self) -> MarketData | None:
        return self.data.get(self.current_key())

    # --------------------------------------------------------------- analysis
    def analyze_current(self) -> tuple[AnalysisResult, dict]:
        data = self.current_data() or self.fetch()
        result = self.engine.analyze(data)
        report = build_report(result, data.meta)
        rid = f"analysis-{data.meta.symbol}-{data.meta.timeframe}-{uuid.uuid4().hex[:8]}"
        report["report_id"] = rid
        self.reports[rid] = report
        return result, report

    def analyze_mtf(self, preset: str = "intraday") -> MTFResult:
        tfs = MTF_PRESETS.get(preset, MTF_PRESETS["intraday"])
        return self.mtf.analyze_symbol(self.symbol_query, list(tfs))

    # --------------------------------------------------------------- backtest
    def run_backtest(self, strategy_id: str, params: dict | None,
                     config: BacktestConfig) -> BacktestResult:
        data = self.current_data() or self.fetch()
        strategy = create_strategy(strategy_id, params or {})
        result = Backtester(config).run(strategy, data.df)
        bid = f"backtest-{strategy_id}-{uuid.uuid4().hex[:8]}"
        self.backtests[bid] = result
        return result

    # ------------------------------------------------------------------ paper
    def paper_summary(self) -> dict:
        trades = [t.to_dict() for t in self.account.history]
        equity = [p["equity"] for p in self.account.equity_curve]
        summary = full_summary(trades, equity, self.account.starting_balance)
        summary["cash"] = round(self.account.cash, 2)
        summary["equity"] = round(self.account.equity(), 2)
        summary["open_positions"] = len(self.account.open_orders)
        summary["open_risk"] = round(self.account.open_risk(), 2)
        summary["paused"] = self.account.paused
        return summary

    def save_account(self) -> Path:
        return self.account.save(self.accounts_dir / f"{self.account.name}.json")

    def _load_account(self) -> None:
        # Fresh session starts from configured balance; saved files are kept
        # as statements, not auto-restored (avoids confusion about "money").
        return None

    def export_account(self) -> Path:
        path = self.accounts_dir / (
            f"{self.account.name}-statement-"
            f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
        )
        payload = self.account.to_dict()
        payload["summary"] = self.paper_summary()
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    # ---------------------------------------------------------------- reports
    def save_report(self, report_id: str) -> Path:
        report = self.reports[report_id]
        path = self.reports_dir / f"{report_id}.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    def list_saved_reports(self) -> list[Path]:
        return sorted(self.reports_dir.glob("*.json"))

    def list_saved_backtests(self) -> list[Path]:
        return sorted(self.reports_dir.glob("backtest-*.json"))

    def save_backtest(self, result: BacktestResult, name: str = "") -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = self.reports_dir / f"backtest-{result.strategy_id}-{stamp}.json"
        payload = result.to_dict()
        payload["name"] = name or path.stem
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        return path
