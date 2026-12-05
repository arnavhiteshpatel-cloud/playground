"""Shared research library for the prediction-market profit-discovery project.

Modules:
  pm.http    - rate-limited (cross-process), retrying, optionally disk-cached HTTP GET
  pm.kalshi  - Kalshi public (unauthenticated) REST market-data client, live + historical tiers
  pm.poly    - Polymarket public Gamma / CLOB / Data-API helpers
  pm.fees    - fee models (verify against current primary sources before relying on them)
  pm.stats   - backtest statistics helpers (bootstrap CIs, drawdown, etc.)
"""
