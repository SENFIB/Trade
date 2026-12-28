"""Tiny disk cache for OHLCV frames (CSV + JSON sidecar)."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from .data_models import DataMeta

log = logging.getLogger("esmairot.data")


class DiskCache:
    def __init__(self, root: str | Path, ttl_seconds: int = 300):
        self.root = Path(root)
        self.ttl = max(0, int(ttl_seconds))
        self.root.mkdir(parents=True, exist_ok=True)

    def _key(self, query: str, timeframe: str) -> str:
        raw = f"{query.strip().lower()}|{timeframe}".encode()
        return hashlib.sha1(raw).hexdigest()[:24]

    def get(self, query: str, timeframe: str) -> tuple[pd.DataFrame, DataMeta] | None:
        if self.ttl <= 0:
            return None
        key = self._key(query, timeframe)
        data_path = self.root / f"{key}.csv"
        meta_path = self.root / f"{key}.json"
        try:
            if not data_path.exists() or not meta_path.exists():
                return None
            if time.time() - data_path.stat().st_mtime > self.ttl:
                return None
            df = pd.read_csv(data_path, parse_dates=[0], index_col=0)
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            meta = DataMeta(
                provider=raw.get("provider", "cache"),
                symbol=raw.get("symbol", query),
                display_symbol=raw.get("display_symbol", query),
                timeframe=raw.get("timeframe", timeframe),
                fetched_at=datetime.fromisoformat(raw["fetched_at"]),
                last_bar_at=datetime.fromisoformat(raw["last_bar_at"])
                if raw.get("last_bar_at") else None,
                bars=int(raw.get("bars", len(df))),
                is_delayed=bool(raw.get("is_delayed", True)),
                delay_note=str(raw.get("delay_note", "")),
                attempts=list(raw.get("attempts", [])),
                warnings=list(raw.get("warnings", [])),
            )
            return df, meta
        except Exception as exc:  # corrupt cache must never break the app
            log.debug("Cache miss (%s): %s", key, exc)
            return None

    def put(self, query: str, timeframe: str, df: pd.DataFrame, meta: DataMeta) -> None:
        try:
            key = self._key(query, timeframe)
            df.to_csv(self.root / f"{key}.csv")
            (self.root / f"{key}.json").write_text(
                json.dumps(meta.to_dict(), ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
        except Exception as exc:  # caching is best-effort
            log.debug("Cache write failed: %s", exc)
