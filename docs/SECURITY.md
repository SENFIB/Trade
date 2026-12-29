# ESMAIRO Trade — Security notes

## Dependency audit (2026-12-28, `pip-audit`)

- **Direct dependencies: no known vulnerabilities.**
- Transitive `soupsieve 2.10` (via `beautifulsoup4` ← `yfinance`) has 3 advisories
  (CVE-2026-126190/126191/126193: CSS-selector parser DoS). Assessment:
  - All three require the application to compile **untrusted, attacker-supplied
    CSS selectors**. ESMAIRO Trade never does this — soupsieve is only reached
    inside yfinance's own parsing of Yahoo responses with yfinance's constant
    selectors. **Not exploitable in this project's threat model.**
  - The fixed release (`3.0.2`/`4.0.0`) was **not published on PyPI** at audit
    time (only a yanked `3.0.1` exists, broken on older Python 3.11).
    Pinning a yanked release would be worse than the accepted risk.
  - **Action:** re-run `pip-audit` when soupsieve ≥ 3.0.2 / 4.0.0 is published
    and upgrade then.

## Hygiene enforced by tests (`tests/test_errors_security.py`)

- No secrets/API keys in source (scanned), `.env` never committed,
  `.env.example` contains placeholders only.
- Symbol/user-input sanitization (blocks shell/control characters).
- CSV provider path-traversal guard.

## Network posture

- Outbound only to public market-data endpoints (Binance/Yahoo/Stooq) and
  official TradingView widget embeds. No telemetry, no accounts, no uploads.
- All HTTP feeds use rate limiting + bounded retries (see `esmairot/data_net.py`).
