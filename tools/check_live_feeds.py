"""CI live-feed check: hit real free feeds, record honest numbers.

Verifies Binance / Yahoo / Stooq reachability, bar counts, latency and
last-bar age from a machine with real internet (GitHub Actions).
Writes JSON + Markdown; exits 1 only if EVERY feed failed.

Usage:
    python tools/check_live_feeds.py --out live-feeds
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))


CHECKS = [
    ("binance", "BTC", "15m"),
    ("binance", "ETH", "1h"),
    ("yahoo", "BTC-USD", "15m"),
    ("yahoo", "AAPL", "1d"),
    ("yahoo", "EURUSD=X", "1h"),
    ("stooq", "AAPL", "1d"),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="live-feeds")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from esmairot.config import DataSettings
    from esmairot.data_providers import CompositeProvider

    provider = CompositeProvider(DataSettings())
    results: list[dict] = []
    for name, symbol, tf in CHECKS:
        entry: dict = {"provider": name, "symbol": symbol, "timeframe": tf}
        try:
            data = provider._registry[name].fetch(symbol, tf)
            age = data.meta.age_seconds()
            entry.update({
                "status": "ok",
                "resolved": data.meta.symbol,
                "bars": data.meta.bars,
                "last_bar_at": data.meta.last_bar_at.isoformat()
                if data.meta.last_bar_at else None,
                "last_bar_age_min": round(age / 60, 1) if age is not None else None,
                "latency_ms": data.meta.extra.get("latency_ms"),
                "delay_note": data.meta.delay_note,
                "last_price": round(float(data.df["close"].iloc[-1]), 4),
            })
            # Prove the engine runs on the live data (analysis must not crash).
            from esmairot.analysis_engine import AnalysisEngine

            res = AnalysisEngine().analyze(data)
            entry["engine_verdict"] = f"{res.verdict} ({res.signal_label})"
        except Exception as exc:  # noqa: BLE001
            entry.update({"status": "FAILED",
                          "error": str(exc)[:300],
                          "trace": traceback.format_exc()[-800:]})
        results.append(entry)
        print(f"[{entry['status']}] {name} {symbol} {tf} "
              f"{entry.get('bars', '')} {entry.get('error', '')}", flush=True)

    ok = sum(1 for r in results if r["status"] == "ok")
    payload = {"checked_at": datetime.now(timezone.utc).isoformat(),
               "ok": ok, "total": len(results), "checks": results}
    (out / "live-feeds.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    lines = ["# Live feed check", "", f"Checked at (UTC): {payload['checked_at']}",
             f"OK: {ok}/{len(results)}", "",
             "| provider | symbol | tf | status | bars | last bar age (min) | latency (ms) | verdict |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['provider']} | {r['symbol']} | {r['timeframe']} | {r['status']} | "
                     f"{r.get('bars', '-')} | {r.get('last_bar_age_min', '-')} | "
                     f"{r.get('latency_ms', '-')} | {r.get('engine_verdict', r.get('error', '-'))} |")
    (out / "live-feeds.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
