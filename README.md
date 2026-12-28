<div align="center">

# ESMAIRO Trade 📈

**Independent intelligent market-analysis & paper-trading platform**

*پلتفرم مستقل تحلیل هوشمند بازار و شبیه‌سازی معاملات*

[![Tests](https://github.com/SENFIB/Trade/actions/workflows/test.yml/badge.svg)](https://github.com/SENFIB/Trade/actions/workflows/test.yml)
[![Build](https://github.com/SENFIB/Trade/actions/workflows/build.yml/badge.svg)](https://github.com/SENFIB/Trade/actions/workflows/build.yml)

</div>

> ⚠️ **Disclaimer:** ESMAIRO Trade is an analytical and simulation tool. It is **not financial advice**.
> Paper-trading results are hypothetical and never guarantee future performance.
> No real orders, deposits, withdrawals or transfers are possible — there is intentionally **no live execution adapter**.
>
> ⚠️ **سلب مسئولیت:** اسمایرو ترید فقط ابزار تحلیلی و شبیه‌سازی است و **توصیه مالی نیست**.
> نتایج معاملات آزمایشی فرضی‌اند و سود آینده را تضمین نمی‌کنند.

---

## 0. Download & install | دانلود و نصب

**Windows 10/11 64-bit (no Python needed):** get the latest release from
**[Releases](https://github.com/SENFIB/Trade/releases)** —

| File | What it is |
|---|---|
| `ESMAIROTrade-Setup-1.0.0.exe` | Installer (recommended): Start-menu + desktop shortcuts, uninstaller |
| `ESMAIROTrade.exe` | Portable single file: double-click to run |
| `ESMAIROTrade-1.0.0-win64.zip` | Portable ZIP with the EXE |

> SmartScreen may show an "unknown publisher" prompt (the build is unsigned) —
> click *More info → Run anyway*. All three artifacts are built automatically by
> [Build Windows App](https://github.com/SENFIB/Trade/actions/workflows/build.yml):
> tests → PyInstaller EXE → headless `--smoke` self-test → NSIS installer.
> Every release is cut from a green build (see the run linked in the release notes).

**Run from source (any OS with Python 3.10+):**

```bash
git clone https://github.com/SENFIB/Trade.git
cd Trade
pip install -r requirements.txt
python main.py            # desktop GUI (Persian/English, RTL)
python main.py --smoke   # headless self-test (CI uses this too)
```

## 1. What it is | معرفی

ESMAIRO Trade is a **fully independent** desktop platform for:

- 🔍 **Market analysis** — multi-module evidence-weighted engine (trend, momentum, volatility, volume, structure, candle patterns), never a single-indicator verdict.
- 🔀 **Multi-timeframe analysis** — alignment / conflict detection across TFs.
- 📊 **TradingView side-by-side** — official TradingView widgets (Advanced Chart, Market Overview, Ticker Tape, Screener) embedded next to the native engine.
- 🧪 **Strategy Lab + Backtesting** — versioned strategies, no-lookahead execution, train/test split, buy&hold benchmark comparison.
- 💰 **Paper Trading** — simulated accounts with fees/slippage, SL/TP automation, idempotent orders, full history and performance stats.
- 🛡 **Risk Management** — pre-trade checks (size, R:R, equity-at-risk, concurrency, aggregate risk, abnormal-market guards) with explained rejections.

**Independence:** this project shares **no code, services, accounts, databases or credentials** with ESMAIRO Assistant or any other project. (`docs/INDEPENDENCE.md`)

---

## 2. Screenshots / Sections | بخش‌ها

| # | Section | What it does |
|---|---------|--------------|
| 1 | 📊 Dashboard | Native candlestick chart, drawings, live signal, score, provenance |
| 2 | 🌍 Market Overview | Watchlist scanner + TradingView ticker tape |
| 3 | 📈 TradingView Charts | Official Advanced Chart / Market Overview / Screener widgets |
| 4 | 🧠 AI Analysis | Structured 10-section decision report (EN+FA), scenarios, risks |
| 5 | 🔀 Multi-Timeframe | Presets (scalp/intraday/swing/position), alignment & agreement |
| 6 | 📉 Indicators | RSI, MACD, Stochastic, CCI, Williams, MFI, BB, ATR, ADX, Supertrend, OBV, VWAP, CMF… + plots |
| 7 | 🧪 Strategy Lab | 6 versioned strategies, JSON params, signal preview |
| 8 | ⏪ Backtesting | No-lookahead fills, train/test split, benchmark, equity curve, warnings |
| 9 | 💰 Paper Trading | Simulated orders, SL/TP sweep, pause/resume/reset, statements |
| 10 | 📜 Trade History | Closed trades, win-rate, profit factor, drawdown, Sharpe, weekly/monthly |
| 11 | 🛡 Risk Management | Limits editor, live exposure, abnormal-market guards |
| 12 | 📑 Reports | Saved analysis/backtest reports (JSON+Markdown), viewer |
| 13 | ⚙️ Settings | Providers, cache, timeouts, themes, paths |

---

## 3. Installation | نصب

**Requirements:** Python 3.10+ (3.11 recommended), Windows/macOS/Linux.

```bash
git clone https://github.com/SENFIB/Trade.git
cd Trade
pip install -r requirements.txt
cp .env.example .env   # optional: tune providers, risk, paper defaults
```

Run the desktop app:

```bash
python main.py
```

> ℹ️ Embedded TradingView widgets render inside the app if `PyQtWebEngine` is installed
> (`pip install PyQtWebEngine`); otherwise the app opens the same official widget pages
> in your system browser. No feature is lost.

Run the test suite (works offline, no keys needed):

```bash
python -m pytest tests/ -q
```

---

## 4. Configuration | تنظیمات

All settings come from **environment variables / `.env`** — never from code.
See [`.env.example`](.env.example) for every option (providers, cache, risk limits,
starting balance, fees, language, log level). API keys are **optional** (only for
future premium feeds); the default Yahoo/Stooq chain needs no key.

---

## 5. Architecture | معماری

```
ESMAIRO-Trade/
├── esmairot/               # standalone engine (Qt-free, fully tested)
│   ├── data_*              # symbols, validators, providers (yahoo/stooq/csv),
│   │                       # composite fallback chain + disk cache + provenance
│   ├── ind_*               # indicators: trend / oscillators / volatility /
│   │                       # volume / market structure (BOS·CHoCH·OB·FVG·Fib)
│   ├── analysis_*          # evidence-weighted engine, MTF reconciler,
│   │                       # scenario builder, 10-section reports
│   ├── risk_manager.py     # pre-trade risk checks + position sizing
│   ├── paper_*             # simulated accounts/orders/fills + metrics
│   ├── strategy_*          # versioned strategy registry + no-lookahead backtester
│   └── tradingview_widgets.py  # official TradingView embeds (no scraping)
├── app/                    # PyQt5 desktop UI (13 tabs) + Qt-free AppState
├── tests/                  # 131 offline tests (pytest) + 10 UI smoke tests
├── data_samples/           # offline sample CSVs (no network needed for demos)
├── .github/workflows/      # test + build + release automation
└── main.py                 # launcher
```

**Data flow:** `Providers → validators (+provenance) → indicators → analysis engine → report/scenarios → (risk manager) → paper account`. Analysis **halts** on stale/invalid data instead of guessing.

---

## 6. TradingView method | روش اتصال به TradingView

Stated precisely and honestly:

1. **Official embed widgets** (Advanced Chart, Ticker Tape, Market Overview, Screener)
   are embedded via TradingView's public `embed-widget` endpoints — the legitimate,
   ToS-compliant way to work *next to* TradingView Web/Desktop.
2. TradingView offers **no public documented REST API for OHLC bars**. ESMAIRO Trade
   therefore fetches OHLCV from reputable free feeds (**Yahoo Finance**, fallback **Stooq**)
   for its own engine, always recording **source + fetch time + validity**.
3. **No unofficial scraping** of tradingview.com endpoints (fragile, against ToS).
4. Widget pixels are **never** presented as engine input; the provenance banner always
   shows which feed the analysis actually used.

*TradingView® is a trademark of TradingView, Inc. ESMAIRO Trade is independent and is
not affiliated with or endorsed by TradingView.*

---

## 7. Analysis engine | موتور تحلیل

Each timeframe is scored by **6 modules** contributing weighted evidence **for and against**:

- **Trend:** EMA stack, SMA200, MACD (+fresh crosses), ADX + DI, Supertrend
- **Momentum:** RSI (Wilder, trend-aware extremes), Stochastic, CCI, Williams %R, MFI
- **Volatility:** Bollinger position/squeeze, ATR + ATR z-score regime guard
- **Volume:** volume ratio/z-score, CMF, OBV slope, VWAP context
- **Structure:** fractal swings → S/R zones, BOS/CHoCH (+fakeout guard), Order Blocks, FVG, Fibonacci 0.618, candle patterns
- **Suitability:** thin liquidity, volatility shock, chop (ADX<12), short history, stale feed

Outputs: `bullish / bearish / neutral / insufficient` + agreement-derived **confidence (capped at 92% — never a win-rate)** + explicit **conflicts** + **bullish/bearish scenarios** with triggers, targets, invalidation levels and qualitative likelihood (higher/lower/even — never fake percentages).

---

## 8. Paper trading & risk | شبیه‌سازی و ریسک

- Simulated accounts (configurable balance/currency), market orders with **commission + slippage**, automatic **SL/TP** sweeps, **idempotency keys** (duplicate `client_order_id` rejected), pause/resume/reset, JSON statements.
- **Pre-trade risk gates:** stop side/distance, R:R minimum, per-trade equity budget, position-size cap, concurrent-trade cap, aggregate-risk cap, abnormal volatility / illiquidity / stale-data blocks — every rejection carries reasons.
- Metrics: win-rate, profit factor, expectancy, **max drawdown**, Sharpe approximation, weekly/monthly breakdowns.

---

## 9. Backtesting | بک‌تست

- Signals on bar *t* close → fills at bar *t+1* **open** (+slippage): **no look-ahead** (verified by test).
- Conservative SL/TP intra-bar handling (stop priority), fees on both legs.
- **Train/test split** (default 70/30) — judge on TEST; thin samples (<30 trades) raise an explicit warning against profitability claims.
- **Buy&hold benchmark** comparison with excess-return reporting.
- Every run records strategy id + **version** + params + config.

---

## 10. Tests & quality | تست‌ها

```bash
python -m pytest tests/ -q
```

- **131 tests passing, all offline & deterministic** (seeded synthetic fixtures, no network, no keys), plus 10 Qt-gated UI smoke tests (see below).
- Coverage: data validation/freshness/symbols/cache, every indicator family, engine verdicts on up/down/range regimes, MTF alignment/conflict, scenarios, 10-section reports, all risk rejection paths, order lifecycle incl. fees/slippage/idempotency/SL-TP sweeps, P&L math, backtest execution model & splits, error handling, input sanitization, secret hygiene, app state/formatting.
- **UI smoke tests** (`tests/test_ui_smoke.py`) verify all 13 tabs headless (`QT_QPA_PLATFORM=offscreen`); they run wherever Qt + system OpenGL exist (dev machines, CI) and **skip with a clear reason** otherwise — skipped is reported as skipped, never as passed.
- Real bugs caught by this suite during development: inverted Supertrend bands, bear-side score sign error, provisional-BOS over-triggering, backtest stop/target precedence — all fixed and regression-covered.

---

## 11. Limitations | محدودیت‌های شفاف

1. **Free data is delayed/indicative** (Yahoo ~15 min on many symbols, Stooq daily-only fallback). Provenance is always shown; nothing is labelled "live" without source+timestamp.
2. **No official TradingView OHLC API** → engine data comes from Yahoo/Stooq, not from TradingView widgets.
3. **Simulation only** — no broker/exchange execution, no real money paths (by design).
4. Synthetic-sample backtests demonstrate mechanics, not profitability.
5. Intraday history depth is provider-limited (e.g. 1m ≈ 7 days on Yahoo).
6. Persian + English UI; RTL polish is best-effort in v1.

---

## 12. Roadmap | مسیر آینده (non-binding)

- Optional premium OHLC providers (TwelveData/AlphaVantage keys already scaffolded in config).
- Alert rules (price/indicator crosses) with local notifications.
- Options/futures-chain analytics once a licensed feed is available.
- Walk-forward optimization with overfitting guards.

---

## 13. License & independence | مجوز و استقلال

- © 2026 ESMAIRO Trade. Independent project — no shared code/services/accounts/data with any other project.
- Market data © its respective providers (Yahoo Finance, Stooq, TradingView widgets).
- This software is provided **as-is, without warranty**; trading involves substantial risk of loss.
