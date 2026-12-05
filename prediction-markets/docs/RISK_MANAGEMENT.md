# Risk-management system

Every order intent produced by a strategy passes through `pmbot/risk.py::RiskManager.check`
before reaching a broker. Limits are configured in the `[risk]` table of the TOML config.

| Control | Default (paper) | What it prevents |
|---|---|---|
| `max_order_usd` | $10 | one fat-finger order |
| `max_market_exposure_usd` | $25 | concentration in one contract |
| `max_event_exposure_usd` | $50 | correlated contracts in one event (e.g. all temperature brackets of one day) |
| `max_total_exposure_usd` | $150 | total capital at risk; set ≤ the capital you can afford to lose |
| `max_daily_loss_usd` / `max_weekly_loss_usd` | $20 / $50 | runaway losses — trips a persistent **halt** that survives restarts and requires `pmbot resume` |
| `max_open_orders`, `max_orders_per_minute` | 20, 30 | order loops / API abuse |
| `stale_data_seconds` | 10 s | trading on frozen data after a network stall |
| `min_edge_usd_per_contract` | $0.01 | trading on edges smaller than model error |
| duplicate `client_order_id` | always | double submission on retry |
| kill-switch file `~/.pmbot/KILL` | — | manual emergency stop (dashboard button or `pmbot kill`) |

Additional safeguards in code:
- **Writes are never retried blindly.** A network error on order submission marks the order
  `unknown`; the live broker reconciles from the exchange's fills before doing anything else.
- **Conservative P&L for limits:** open positions count at zero value when checking loss limits,
  so the halt trips early rather than late.
- **Exchange-side protection:** live orders set `cancel_order_on_pause=true` and
  `self_trade_prevention_type=taker_at_cross`; Kalshi *order groups* (rolling 15-s contract
  caps enforced by the exchange) are recommended for any strategy that rests orders.
- **Paper fill model is pessimistic** (latency, only 50 % of displayed depth, passive fills only
  on trade-through or after the displayed queue ahead of you has traded).

Sizing rule for live: risk per position ≤ 2 % of bankroll and total exposure ≤ 30 % of
bankroll until ≥ 300 live trades confirm the paper edge. Never increase size after losses.
