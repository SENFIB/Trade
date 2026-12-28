"""Symbol resolution: user input -> canonical provider symbols.

Supports crypto, stocks (US/CN/...), forex, futures and Yahoo-style tickers,
plus Persian aliases carried over from the original analyzer.
"""

from __future__ import annotations

import re

from .utils_errors import SymbolError

#: Quick aliases -> Yahoo-format symbols.
QUICK_MAP = {
    "BTC": "BTC-USD",
    "BITCOIN": "BTC-USD",
    "بیت کوین": "BTC-USD",
    "بیتکوین": "BTC-USD",
    "ETH": "ETH-USD",
    "اتریوم": "ETH-USD",
    "SOL": "SOL-USD",
    "سولانا": "SOL-USD",
    "GOLD": "GC=F",
    "طلا": "GC=F",
    "SILVER": "SI=F",
    "نقره": "SI=F",
    "OIL": "CL=F",
    "WTI": "CL=F",
    "نفت": "CL=F",
    "BRENT": "BZ=F",
    "SPX": "^GSPC",
    "S&P500": "^GSPC",
    "NASDAQ": "^IXIC",
    "DOW": "^DJI",
    "DXY": "DX-Y.NYB",
    "دلار": "DX-Y.NYB",
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "JPY=X",
    "یورو": "EURUSD=X",
}

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-^/=]*$", re.IGNORECASE)
_FORBIDDEN = re.compile(r"[;\"'\\`$&|<>!(){}\[\]*?~#%]")


def sanitize_query(query: str) -> str:
    """Validate raw user input. Raises :class:`SymbolError` on abuse."""
    if query is None:
        raise SymbolError("Empty symbol.")
    text = str(query).strip()
    if not text:
        raise SymbolError("Empty symbol.")
    if len(text) > 64:
        raise SymbolError("Symbol is too long.")
    if _FORBIDDEN.search(text):
        raise SymbolError(f"Invalid characters in symbol: {text!r}")
    # Control characters are never allowed.
    if any(ord(ch) < 32 for ch in text):
        raise SymbolError("Invalid control characters in symbol.")
    return text


def resolve_symbol(query: str) -> str:
    """Resolve user input to a canonical Yahoo-format symbol."""
    text = sanitize_query(query)
    if text in QUICK_MAP:
        return QUICK_MAP[text]
    upper = text.upper()
    if upper in QUICK_MAP:
        return QUICK_MAP[upper]
    # PAIR/QUOTE style: BTC/USDT, EUR/USD ...
    if "/" in upper:
        parts = upper.split("/")
        if len(parts) == 2:
            base, quote = parts[0].strip(), parts[1].strip()
            if base and quote:
                fiat = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD"}
                if quote in {"USDT", "USDC", "TUSD"} or (
                    quote == "USD" and base not in fiat
                ):
                    return f"{base}-USD"
                if len(base) == 3 and len(quote) == 3:
                    return f"{base}{quote}=X"
                return f"{base}{quote}=X"
    if not _SYMBOL_RE.match(upper):
        raise SymbolError(f"Unrecognized symbol format: {text!r}")
    return upper


def guess_market(symbol: str) -> str:
    """Best-effort market classification for display purposes."""
    s = symbol.upper()
    if s.endswith("-USD") or s.endswith("-EUR"):
        return "crypto"
    if s.endswith("=X"):
        return "forex"
    if s.endswith("=F") or s.endswith("!"):
        return "futures"
    if s.startswith("^"):
        return "index"
    return "equity"


def to_stooq(symbol: str) -> str:
    """Map a canonical symbol to a Stooq quote key (best effort)."""
    s = symbol.upper()
    if s.endswith("-USD"):
        base = s[:-4].lower()
        return f"{base}usd"
    if s.endswith("=X"):
        key = s[:-2]
        if len(key) != 6 or not key.isalpha():
            raise SymbolError(f"Stooq has no mapping for symbol {symbol!r}")
        return key.lower()
    if s.startswith("^GSPC"):
        return "^spx"
    if s.startswith("^IXIC"):
        return "^ndq"
    if s.startswith("^DJI"):
        return "^dji"
    if s == "GC=F":
        return "xauusd"
    if s == "SI=F":
        return "xagusd"
    if s == "CL=F":
        return "wtiusd"
    if s == "BZ=F":
        return "brnusd"
    if "=" in s or "^" in s:
        raise SymbolError(f"Stooq has no mapping for symbol {symbol!r}")
    if "." in s:  # e.g. 0700.HK -> 0700.hk works on Stooq daily
        return s.lower()
    return f"{s.lower()}.us"
