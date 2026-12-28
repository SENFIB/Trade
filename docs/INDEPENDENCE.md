# ESMAIRO Trade — Independence Statement

- ESMAIRO Trade is a **standalone product** developed in this repository only.
- It shares **no code, services, user accounts, databases, credentials, API keys,
  configuration or runtime dependencies** with ESMAIRO Assistant or any other
  ESMAIRO-family project.
- It connects only to **public third-party market-data endpoints** (Yahoo Finance,
  Stooq) and **official TradingView embed widgets** — never to any ESMAIRO backend.
- No import, link, submodule, hard-coded URL or credential in this repository points
  to another ESMAIRO project. Verification: `grep -ri "esmaiiro-assistant\|assistant.esmaiiro" .`
  returns nothing (this sentence excluded).
- Local state (`data_cache/`, `paper_accounts/`, `reports/`, `.env`) lives next to
  this checkout and is never synchronized anywhere.
