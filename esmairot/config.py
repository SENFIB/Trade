"""Central configuration for ESMAIRO Trade.

Secrets (API keys) are NEVER stored in code or the repo. They are read from
environment variables or a local ``.env`` file (which is git-ignored).
See ``.env.example`` for the full list of supported variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader (no third-party dependency).

    Only sets variables that are not already present in the environment.
    """
    env_path = path or (REPO_ROOT / ".env")
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def env_int(name: str, default: int) -> int:
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass
class DataSettings:
    """Market-data provider settings."""

    primary_provider: str = field(default_factory=lambda: env_str("ESMAIRO_DATA_PROVIDER", "yahoo"))
    fallback_provider: str = field(default_factory=lambda: env_str("ESMAIRO_DATA_FALLBACK", "stooq"))
    cache_dir: Path = field(default_factory=lambda: Path(env_str("ESMAIRO_CACHE_DIR", str(REPO_ROOT / "data_cache"))))
    cache_ttl_seconds: int = field(default_factory=lambda: env_int("ESMAIRO_CACHE_TTL", 300))
    request_timeout: int = field(default_factory=lambda: env_int("ESMAIRO_REQUEST_TIMEOUT", 15))
    # Optional API keys (read from env only — never commit real keys).
    twelvedata_api_key: str = field(default_factory=lambda: env_str("TWELVEDATA_API_KEY", ""))
    alphavantage_api_key: str = field(default_factory=lambda: env_str("ALPHAVANTAGE_API_KEY", ""))

    @property
    def has_twelvedata(self) -> bool:
        return bool(self.twelvedata_api_key.strip())

    @property
    def has_alphavantage(self) -> bool:
        return bool(self.alphavantage_api_key.strip())


@dataclass
class RiskSettings:
    """Default risk limits (can be overridden per account / in Settings UI)."""

    max_risk_per_trade_pct: float = field(default_factory=lambda: env_float("ESMAIRO_MAX_RISK_PCT", 1.0))
    max_position_pct: float = field(default_factory=lambda: env_float("ESMAIRO_MAX_POSITION_PCT", 10.0))
    min_risk_reward: float = field(default_factory=lambda: env_float("ESMAIRO_MIN_RR", 1.5))
    max_concurrent_trades: int = field(default_factory=lambda: env_int("ESMAIRO_MAX_CONCURRENT", 3))
    max_aggregate_risk_pct: float = field(default_factory=lambda: env_float("ESMAIRO_MAX_AGG_RISK_PCT", 3.0))
    max_atr_multiple_sl: float = field(default_factory=lambda: env_float("ESMAIRO_MAX_ATR_SL", 5.0))
    abnormal_atr_z: float = field(default_factory=lambda: env_float("ESMAIRO_ABNORMAL_ATR_Z", 3.0))


@dataclass
class PaperSettings:
    starting_balance: float = field(default_factory=lambda: env_float("ESMAIRO_START_BALANCE", 10_000.0))
    base_currency: str = field(default_factory=lambda: env_str("ESMAIRO_BASE_CURRENCY", "USD"))
    commission_bps: float = field(default_factory=lambda: env_float("ESMAIRO_COMMISSION_BPS", 5.0))
    slippage_bps: float = field(default_factory=lambda: env_float("ESMAIRO_SLIPPAGE_BPS", 2.0))


@dataclass
class AppSettings:
    data: DataSettings = field(default_factory=DataSettings)
    risk: RiskSettings = field(default_factory=RiskSettings)
    paper: PaperSettings = field(default_factory=PaperSettings)
    language: str = field(default_factory=lambda: env_str("ESMAIRO_LANG", "fa"))
    log_level: str = field(default_factory=lambda: env_str("ESMAIRO_LOG_LEVEL", "INFO"))


SETTINGS = AppSettings()
