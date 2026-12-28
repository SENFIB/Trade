"""Strategy framework: versioned, registry-based, look-ahead safe.

A strategy sees only bars up to the current close and emits a target position
for the *next* bar. The backtester executes at the next open, so future
information can never leak into past decisions.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

REGISTRY: dict[str, type["Strategy"]] = {}


def register(cls: type["Strategy"]) -> type["Strategy"]:
    REGISTRY[cls.strategy_id] = cls
    return cls


@dataclass
class Signal:
    timestamp: Any
    target_position: int  # -1 short, 0 flat, +1 long
    stop_pct: float | None = None   # stop distance as fraction of entry
    target_pct: float | None = None  # target distance as fraction of entry
    reason: str = ""


class Strategy(ABC):
    strategy_id: str = "base"
    version: str = "1.0.0"
    description: str = ""
    default_params: dict[str, Any] = {}

    def __init__(self, params: dict[str, Any] | None = None):
        self.params = {**self.default_params, **(params or {})}
        self.validate_params()

    def validate_params(self) -> None:
        """Override to reject invalid parameter combinations."""

    @abstractmethod
    def generate(self, df: pd.DataFrame) -> pd.Series:
        """Return target position series (-1/0/+1), causal on closes.

        Implementations must only use information available at each bar's
        close. The engine shifts execution to the next open.
        """

    # ------------------------------------------------------------- stop/target
    def stop_target_pct(self) -> tuple[float | None, float | None]:
        return self.params.get("stop_pct"), self.params.get("target_pct")

    def describe(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "version": self.version,
            "description": self.description,
            "params": dict(self.params),
        }
