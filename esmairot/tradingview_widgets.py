"""TradingView integration via official public embeds.

IMPORTANT — capabilities & limits (stated honestly):
* TradingView offers official *embed widgets* (Advanced Chart, Ticker Tape,
  Market Overview, Screener, Calendar) for websites/apps. ESMAIRO Trade uses
  these — they are the legitimate way to work "next to TradingView".
* TradingView does NOT offer a public, documented REST API for OHLC bars or
  for executing/computing on chart data. ESMAIRO Trade therefore fetches
  OHLCV from reputable free feeds (Yahoo Finance, Stooq) for its own engine,
  and never pretends widget pixels are "live API data".
* Unofficial scraping of tradingview.com endpoints is deliberately NOT used
  (fragile, against ToS, breaks without notice).

Trademarks: TradingView(R) belongs to TradingView, Inc. This project is not
affiliated with or endorsed by TradingView.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "app" / "resources" / "tradingview"

#: Canonical symbol -> TradingView "EXCHANGE:TICKER" (best effort).
TV_MAP = {
    "BTC-USD": "BITSTAMP:BTCUSD",
    "ETH-USD": "BITSTAMP:ETHUSD",
    "SOL-USD": "COINBASE:SOLUSD",
    "GC=F": "COMEX:GC1!",
    "SI=F": "COMEX:SI1!",
    "CL=F": "NYMEX:CL1!",
    "BZ=F": "ICE:BRN1!",
    "^GSPC": "SP:SPX",
    "^IXIC": "NASDAQ:NDX",
    "^DJI": "DJ:DJI",
    "DX-Y.NYB": "TVC:DXY",
    "EURUSD=X": "FX:EURUSD",
    "GBPUSD=X": "FX:GBPUSD",
    "JPY=X": "FX:USDJPY",
}

#: Canonical timeframe -> TradingView widget interval code.
TV_INTERVALS = {
    "1m": "1", "5m": "5", "15m": "15", "30m": "30",
    "1h": "60", "4h": "240", "1d": "D",
}


def to_tradingview_symbol(canonical: str) -> str:
    """Map a canonical symbol to a TradingView EXCHANGE:TICKER string."""
    s = (canonical or "").strip().upper()
    if s in TV_MAP:
        return TV_MAP[s]
    if s.endswith("-USD"):
        return f"COINBASE:{s[:-4]}USD"
    if s.endswith("=X"):
        return f"FX:{s[:-2]}"
    if s.endswith("=F"):
        return s[:-2]
    if s.startswith("^"):
        return s[1:]
    if "." in s:  # keep foreign listings as-is, exchange unknown
        return s
    # Default guess: US equity on NASDAQ (user can switch inside the widget).
    return f"NASDAQ:{s}"


def to_tradingview_interval(timeframe: str) -> str:
    return TV_INTERVALS.get((timeframe or "").strip().lower(), "15")


def advanced_chart_html(
    symbol: str,
    timeframe: str = "15m",
    *,
    theme: str = "dark",
    locale: str = "en",
    allow_symbol_change: bool = True,
    hide_side_toolbar: bool = False,
) -> str:
    """Standalone HTML page embedding the official Advanced Chart widget."""
    tv_symbol = to_tradingview_symbol(symbol)
    interval = to_tradingview_interval(timeframe)
    config = {
        "symbol": tv_symbol,
        "interval": interval,
        "theme": theme,
        "style": "1",
        "locale": locale,
        "allow_symbol_change": allow_symbol_change,
        "hide_side_toolbar": hide_side_toolbar,
        "support_host": "https://www.tradingview.com",
        "autosize": True,
    }
    return _widget_page(
        title=f"ESMAIRO Trade — TradingView Chart ({html.escape(tv_symbol)})",
        container_id="tv-advanced-chart",
        embed_src="https://www.tradingview-widget.com/embed-widget/advanced-chart/",
        config=config,
    )


def market_overview_html(*, theme: str = "dark", locale: str = "en") -> str:
    config = {
        "colorTheme": theme,
        "locale": locale,
        "showChart": True,
        "width": "100%",
        "height": "100%",
        "tabs": [
            {"title": "Crypto", "symbols": [
                {"s": "BITSTAMP:BTCUSD"}, {"s": "BITSTAMP:ETHUSD"}, {"s": "COINBASE:SOLUSD"}]},
            {"title": "US Stocks", "symbols": [
                {"s": "NASDAQ:AAPL"}, {"s": "NASDAQ:NVDA"}, {"s": "NASDAQ:TSLA"}]},
            {"title": "Forex & Metals", "symbols": [
                {"s": "FX:EURUSD"}, {"s": "TVC:GOLD"}, {"s": "TVC:USOIL"}]},
            {"title": "Indices", "symbols": [
                {"s": "SP:SPX"}, {"s": "NASDAQ:NDX"}, {"s": "DJ:DJI"}]},
        ],
    }
    return _widget_page(
        title="ESMAIRO Trade — Market Overview (TradingView)",
        container_id="tv-market-overview",
        embed_src="https://www.tradingview-widget.com/embed-widget/market-overview/",
        config=config,
    )


def ticker_tape_html(*, theme: str = "dark") -> str:
    config = {
        "symbols": [
            {"proName": "BITSTAMP:BTCUSD", "title": "Bitcoin"},
            {"proName": "BITSTAMP:ETHUSD", "title": "Ethereum"},
            {"proName": "NASDAQ:AAPL", "title": "Apple"},
            {"proName": "NASDAQ:NVDA", "title": "Nvidia"},
            {"proName": "FX:EURUSD", "title": "EUR/USD"},
            {"proName": "TVC:GOLD", "title": "Gold"},
            {"proName": "SP:SPX", "title": "S&P 500"},
        ],
        "colorTheme": theme,
        "isTransparent": True,
        "displayMode": "adaptive",
    }
    return _widget_page(
        title="ESMAIRO Trade — Ticker Tape (TradingView)",
        container_id="tv-ticker-tape",
        embed_src="https://www.tradingview-widget.com/embed-widget/ticker-tape/",
        config=config, height="72px",
    )


def screener_html(*, theme: str = "dark", locale: str = "en") -> str:
    config = {
        "market": "crypto", "showToolbar": True, "defaultColumn": "overview",
        "colorTheme": theme, "locale": locale, "width": "100%", "height": "100%",
    }
    return _widget_page(
        title="ESMAIRO Trade — Screener (TradingView)",
        container_id="tv-screener",
        embed_src="https://www.tradingview-widget.com/embed-widget/screener/",
        config=config,
    )


def _widget_page(*, title: str, container_id: str, embed_src: str, config: dict,
                 height: str = "100%") -> str:
    cfg = json.dumps(config, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title}</title>
<style>
  html, body {{ margin: 0; padding: 0; height: 100%; background: #0e1117; }}
  .tradingview-widget-container {{ height: {height}; }}
  .note {{ color: #8b949e; font: 12px system-ui; padding: 6px 10px; }}
  a {{ color: #58a6ff; }}
</style>
</head>
<body>
<div class="tradingview-widget-container">
  <div id="{container_id}" style="height:100%"></div>
  <div class="note">Official <a href="https://www.tradingview.com/" target="_blank" rel="noopener">TradingView</a>
  widget embedded by ESMAIRO Trade (independent project, not affiliated with TradingView).
  Needs internet access; data shown is TradingView's own feed.</div>
  <script type="text/javascript" src="{embed_src}" async>{cfg}</script>
</div>
</body>
</html>
"""
