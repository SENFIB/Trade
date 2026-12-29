"""HTTP helpers for market-data providers: rate limiting + retries.

All free feeds are treated politely (min-interval between calls) and
resiliently (exponential backoff on 429/5xx). No API keys are required by
any default provider.
"""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("esmairot.data")


class RateLimiter:
    """Thread-safe minimum-interval limiter, keyed per provider."""

    def __init__(self, min_interval: float = 1.0,
                 clock=time.monotonic, sleeper=time.sleep):
        self.min_interval = max(0.0, float(min_interval))
        self._clock = clock
        self._sleep = sleeper
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}

    def wait(self, key: str) -> float:
        """Sleep until *min_interval* elapsed since the last call for *key*.

        Returns seconds actually slept (0 when no wait was needed).
        """
        if self.min_interval <= 0:
            return 0.0
        with self._lock:
            now = self._clock()
            prev = self._last.get(key, 0.0)
            delay = self.min_interval - (now - prev)
            if delay > 0:
                self._sleep(delay)
                now = self._clock()
            self._last[key] = now
            return max(0.0, delay)


def http_get_json(url: str, params: dict | None = None, timeout: int = 15,
                  *, tries: int = 3, limiter: RateLimiter | None = None,
                  limit_key: str = "default",
                  user_agent: str = "Mozilla/5.0 (ESMAIRO-Trade)") -> tuple[object, float]:
    """GET JSON with rate limiting + backoff. Returns (payload, latency_ms).

    Retries on HTTP 429 / 5xx and on transport errors. Raises the last
    exception when all attempts fail.
    """
    import requests

    if limiter is not None:
        limiter.wait(limit_key)
    last_exc: Exception | None = None
    backoff = 1.0
    for attempt in range(1, tries + 1):
        started = time.monotonic()
        try:
            resp = requests.get(url, params=params or {},
                                headers={"User-Agent": user_agent},
                                timeout=timeout)
            latency_ms = (time.monotonic() - started) * 1000
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                last_exc = RuntimeError(f"HTTP {resp.status_code} from {url}")
                log.warning("%s (attempt %d/%d)", last_exc, attempt, tries)
            elif 400 <= resp.status_code < 500:
                # Permanent client-side failure (bad symbol, geo-block...):
                # retrying is pointless, fail fast to the next provider.
                raise RuntimeError(f"HTTP {resp.status_code} from {url} (no retry)")
            else:
                resp.raise_for_status()
                return resp.json(), latency_ms
        except RuntimeError as exc:
            if "(no retry)" in str(exc):
                raise
            last_exc = exc
            log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, tries, exc)
        except Exception as exc:  # transport / decode errors are retried too
            last_exc = exc
            log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, tries, exc)
        if attempt < tries:
            time.sleep(backoff)
            backoff *= 2
    assert last_exc is not None
    raise last_exc


def http_get_text(url: str, params: dict | None = None, timeout: int = 15,
                  *, tries: int = 3, limiter: RateLimiter | None = None,
                  limit_key: str = "default",
                  user_agent: str = "Mozilla/5.0 (ESMAIRO-Trade)") -> tuple[str, float]:
    """GET raw text with the same politeness guarantees. Returns (text, latency_ms)."""
    import requests

    if limiter is not None:
        limiter.wait(limit_key)
    last_exc: Exception | None = None
    backoff = 1.0
    for attempt in range(1, tries + 1):
        started = time.monotonic()
        try:
            resp = requests.get(url, params=params or {},
                                headers={"User-Agent": user_agent},
                                timeout=timeout)
            latency_ms = (time.monotonic() - started) * 1000
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                last_exc = RuntimeError(f"HTTP {resp.status_code} from {url}")
                log.warning("%s (attempt %d/%d)", last_exc, attempt, tries)
            elif 400 <= resp.status_code < 500:
                raise RuntimeError(f"HTTP {resp.status_code} from {url} (no retry)")
            else:
                resp.raise_for_status()
                return resp.text, latency_ms
        except RuntimeError as exc:
            if "(no retry)" in str(exc):
                raise
            last_exc = exc
            log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, tries, exc)
        except Exception as exc:
            last_exc = exc
            log.warning("GET %s failed (attempt %d/%d): %s", url, attempt, tries, exc)
        if attempt < tries:
            time.sleep(backoff)
            backoff *= 2
    assert last_exc is not None
    raise last_exc
