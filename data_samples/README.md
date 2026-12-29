# Offline sample datasets (synthetic)

Deterministic, randomly-generated OHLCV files for **offline demos and docs**.
They are clearly synthetic (seeded generator — see repo history) and must NOT be
mistaken for real market data.

- `BTC-15m-sample.csv` — 2000 × 15m bars, BTC-like price path with trend/range regimes.
- `AAPL-1d-sample.csv` — 750 daily bars, equity-like price path.

Use with the CSV provider (`ESMAIRO_DATA_PROVIDER=csv`, files under the configured
cache `csv/` dir) or load directly in Strategy Lab / Backtesting for a no-network trial.
