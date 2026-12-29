"""Headless CLI tests: --smoke / --analyze-csv / --version (subprocess)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "main.py", *args],
        cwd=REPO, capture_output=True, text=True, timeout=300,
        encoding="utf-8", errors="replace",
    )


class TestCli:
    def test_version(self):
        proc = run_cli("--version")
        assert proc.returncode == 0
        assert "ESMAIRO Trade" in proc.stdout

    def test_smoke(self):
        proc = run_cli("--smoke")
        assert proc.returncode == 0, proc.stderr[-2000:]
        payload = json.loads(proc.stdout)
        assert payload["status"] == "ok"
        assert payload["bars"] == 2000
        assert payload["verdict"] in {"bullish", "bearish", "neutral", "insufficient"}
        assert payload["backtest_trades"] >= 1
        assert payload["paper_order"] == "smoke-1"
        assert "bullish_scenario" in payload["report_sections"]

    def test_analyze_csv(self):
        proc = run_cli("--analyze-csv", "data_samples/AAPL-1d-sample.csv",
                       "--timeframe", "1d")
        assert proc.returncode == 0, proc.stderr[-2000:]
        payload = json.loads(proc.stdout)
        assert payload["timeframe"] == "1d"
        assert payload["price"] > 0
        assert payload["bullish_targets"] and payload["bearish_targets"]
        assert payload["risks"]
