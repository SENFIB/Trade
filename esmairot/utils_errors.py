"""Typed errors for ESMAIRO Trade."""

from __future__ import annotations


class EsmairTradeError(Exception):
    """Base error for all ESMAIRO Trade failures."""


class DataError(EsmairTradeError):
    """Market-data download / validation failure."""


class StaleDataError(DataError):
    """Data is too old to be used for analysis."""


class InsufficientDataError(DataError):
    """Not enough bars for a valid analysis."""


class SymbolError(DataError):
    """Unknown or unresolvable symbol."""


class AnalysisError(EsmairTradeError):
    """Analysis engine failure."""


class RiskRejectedError(EsmairTradeError):
    """Paper-trade rejected by the risk manager."""

    def __init__(self, message: str, reasons: list[str] | None = None):
        super().__init__(message)
        self.reasons = reasons or [message]


class OrderError(EsmairTradeError):
    """Paper order failure (duplicate, unknown, invalid state...)."""


class BacktestError(EsmairTradeError):
    """Backtest configuration / execution failure."""


class ConfigError(EsmairTradeError):
    """Invalid configuration."""
