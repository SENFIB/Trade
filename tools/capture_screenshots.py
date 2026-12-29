"""CI UI verification: exercise every tab with synthetic data, capture PNGs.

Runs with ``QT_QPA_PLATFORM=offscreen`` on CI (real Qt, no display).
All data paths here are OFFLINE/synthetic; live feeds are verified by
``tools/check_live_feeds.py``. Exits non-zero if any tab fails.

Usage:
    python tools/capture_screenshots.py --out screenshots
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


def make_data(n: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(1234)
    drift = np.concatenate([np.full(n // 2, 0.0012), np.full(n - n // 2, -0.0004)])
    close = 50000 * np.exp(np.cumsum(rng.normal(drift, 0.006)))
    spread = np.abs(rng.normal(0, 0.001, n)) * close
    body = rng.normal(0, 0.0006, n) * close
    o = close - body
    idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("15min"),
                        periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": o, "high": np.maximum(o, close) + spread,
                         "low": np.minimum(o, close) - spread,
                         "close": close,
                         "volume": rng.integers(10, 100, n).astype(float)}, index=idx)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="screenshots")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from PyQt5.QtWidgets import QApplication

    from app.main import MainWindow, setup_localization
    from app.state import AppState
    from esmairot.analysis_mtf import MultiTimeframeAnalyzer
    from esmairot.config import AppSettings
    from esmairot.data_models import DataMeta, MarketData

    app = QApplication([])
    loc = setup_localization(app, "fa")

    tmp = Path(tempfile.mkdtemp(prefix="esmairo-shots-"))
    state = AppState(settings=AppSettings(), root=tmp)
    df = make_data()
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    meta = DataMeta(provider="synthetic-shot", symbol="BTC-USD",
                    display_symbol="BTC", timeframe="15m", fetched_at=now,
                    last_bar_at=df.index[-1].to_pydatetime(), bars=len(df),
                    delay_note="Synthetic screenshot fixture.")
    state.data[("BTC", "15m")] = MarketData(df=df, meta=meta)

    window = MainWindow(state=state, autoload=False)
    window.resize(1500, 900)
    # Deterministic offline run: no live timer, no background threads.
    window.timer.stop()
    window.dashboard.live_check.setChecked(False)
    window.show()

    manifest: dict = {"localization": loc, "tabs": {}, "ok": True}
    failures: list[str] = []

    def shoot(name: str, widget, action=None) -> None:
        started = time.monotonic()
        status = "ok"
        detail = ""
        try:
            if action:
                action()
            app.processEvents()
            time.sleep(0.3)
            app.processEvents()
            pix = widget.grab()
            pix.save(str(out / f"{name}.png"), "PNG")
        except Exception as exc:  # noqa: BLE001
            status = "FAILED"
            detail = f"{exc}\n{traceback.format_exc()[-1500:]}"
            failures.append(name)
            manifest["ok"] = False
        manifest["tabs"][name] = {"status": status,
                                  "seconds": round(time.monotonic() - started, 2),
                                  "detail": detail[:500]}
        print(f"[{status}] {name} ({manifest['tabs'][name]['seconds']}s)", flush=True)

    def show_tab(i: int):
        window.tabs.setCurrentIndex(i)
        app.processEvents()

    # 0 Dashboard
    shoot("00-dashboard", window.dashboard,
          lambda: (show_tab(0), window.dashboard.refresh_all()))
    # 1 Market (offline: table stays empty until user scans; shot proves layout)
    shoot("01-market", window.market, lambda: show_tab(1))
    # 2 TradingView widgets (HTML generation is offline)
    shoot("02-tvcharts", window.tvcharts,
          lambda: (show_tab(2), window.tvcharts.show("chart")))
    # 3 AI Analysis (full offline run + save)
    def do_analysis():
        show_tab(3)
        window.analysis.run_analysis()
        assert window.analysis._report is not None
        window.analysis.save_report()
    shoot("03-analysis", window.analysis, do_analysis)
    # 4 MTF (offline reconcile of synthetic per-TF results)
    def do_mtf():
        show_tab(4)
        per_tf = {tf: state.engine.analyze(state.current_data())
                  for tf in ("1h", "15m", "5m")}
        analyzer = MultiTimeframeAnalyzer.__new__(MultiTimeframeAnalyzer)
        mtf = analyzer.reconcile("BTC-USD", "custom", ["1h", "15m", "5m"],
                                 per_tf, [])
        window.mtf._on_done(mtf)
    shoot("04-mtf", window.mtf, do_mtf)
    # 5 Indicators
    shoot("05-indicators", window.indicators,
          lambda: (show_tab(5), window.indicators.refresh_all()))
    # 6 Strategy Lab preview
    shoot("06-strategy", window.lab,
          lambda: (show_tab(6), window.lab.preview()))
    # 7 Backtest (real offline run on synthetic data)
    def do_backtest():
        show_tab(7)
        sid = window.lab.combo.currentText()
        res = state.run_backtest(
            sid, window.lab.current_params(),
            __import__("esmairot.strategy_backtest", fromlist=["BacktestConfig"])
            .BacktestConfig(train_fraction=0.7))
        window.backtest._on_done(res)
        window.backtest.save()
    shoot("07-backtest", window.backtest, do_backtest)
    # 8 Paper trading (place + close a real simulated order)
    def do_paper():
        show_tab(8)
        window.paper.use_current_price()
        window.paper.qty.setValue(round(500.0 / window.paper.entry.value(), 6))
        window.paper.place()
        diag_book = {
            "open": len(state.account.open_orders),
            "rows": window.paper.open_table.rowCount(),
            "decision": window.paper.decision.text(),
            "entry": window.paper.entry.value(),
            "qty": window.paper.qty.value(),
        }
        assert len(state.account.open_orders) == 1, f"not booked: {diag_book}"
        window.paper.open_table.selectRow(0)
        window.paper.open_table.setCurrentCell(0, 0)
        app.processEvents()
        pre = {"currentRow": window.paper.open_table.currentRow(),
               "exit": window.paper.exit_price.value(),
               "rows": window.paper.open_table.rowCount()}
        window.paper.close_selected()
        app.processEvents()
        diag_close = {**pre,
                      "decision": window.paper.decision.text(),
                      "open": len(state.account.open_orders),
                      "history": len(state.account.history)}
        assert len(state.account.history) == 1, f"not closed: {diag_close}"
    shoot("08-paper", window.paper, do_paper)
    # 9 History
    shoot("09-history", window.history,
          lambda: (show_tab(9), window.history.refresh_all()))
    # 10 Risk
    shoot("10-risk", window.risk,
          lambda: (show_tab(10), window.risk.refresh_all()))
    # 11 Reports
    shoot("11-reports", window.reports,
          lambda: (show_tab(11), window.reports.refresh_all()))
    # 12 Settings
    shoot("12-settings", window.settings, lambda: show_tab(12))

    # Full window
    try:
        show_tab(0)
        app.processEvents()
        window.grab().save(str(out / "00-window-full.png"), "PNG")
    except Exception as exc:  # noqa: BLE001
        failures.append("window-full")
        manifest["ok"] = False

    manifest["failures"] = failures
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    print("MANIFEST:", json.dumps(manifest, ensure_ascii=False)[:800], flush=True)
    window.close()
    return 0 if manifest["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
