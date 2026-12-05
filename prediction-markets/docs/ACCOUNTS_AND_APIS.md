# Accounts and APIs you would need

Verified against primary sources on 2026-12-05 (see `research/01_platforms/REPORT.md`, `FEES.md`,
`platforms.json`). Rules and state availability change often — re-check before opening anything.

**Nothing here needs to be opened for paper trading or data collection.** Paper mode and the collectors
use public, unauthenticated endpoints only. Open accounts only if the evidence later justifies a live pilot
and you explicitly decide to proceed.

## Eligibility basics (US resident)
- **Age**: 18+ for Kalshi, Polymarket US, IBKR ForecastEx and Robinhood; 21+ for Novig and for sportsbooks.
- **State**: Kalshi blocks Utah and Louisiana entirely (secondary sources) and restricts *sports* contracts
  in NV, MD, MI, WA (OH, TN at risk). Polymarket US is liquidation-only in Louisiana, not offered in Nevada,
  sports closed in Michigan, and sports/culture/politics liquidation-only in Utah. **Check your state on each
  platform's own eligibility page before depositing.**
- **No VPNs, no offshore sites.** Polymarket's international exchange is close-only for US residents; using a
  VPN to get around it breaks its terms and is excluded from this project.

## Platform 1 — Kalshi (primary research venue)
| Item | Detail |
|---|---|
| What it is | CFTC-designated contract market (KalshiEX LLC) |
| Sign up | kalshi.com → KYC (ID, SSN) → fund via **ACH (free)**; cards cost up to 2 % |
| API | REST + WebSocket + FIX; official Python SDK; demo exchange at demo.kalshi.co |
| Keys | Account & security → API Keys. Create an **Ed25519** key. Scopes: `read`, `write::trade`, `write::transfer` — give the bot **read + trade only** (never transfer). Optional IP allowlist. The API has no endpoint that sends money to a bank. |
| Fees | taker `0.07 × C × p × (1−p)` × series multiplier; makers pay 0 on most series, `0.0175 × C × p(1−p)` on ~160 series (mostly sports + Fed/CPI/payrolls). Direct-member balances round to $0.0001. |
| Interest | 3.50 % APY on cash ≥ $250 (the benchmark any strategy must beat) |
| Rate limits | Basic tier ≈ 20 reads/s, 10 writes/s (token buckets) |
| Incentives | Liquidity Incentive Program **ends 2027-01-01**; broker-routed accounts (Robinhood/Webull/Coinbase) are excluded |
| Tax forms | 1099-INT (interest), 1099-MISC (rewards); **no 1099-B for event contracts** → keep the bot's ledger |

**Open the account directly on kalshi.com**, not through a broker app: broker-routed accounts pay cent
rounding plus commission and are excluded from incentive programs.

## Platform 2 — Polymarket US (secondary venue; under evaluation for liquidity rewards)
| Item | Detail |
|---|---|
| What it is | QCX LLC — CFTC DCM + DCO (separate from Polymarket's international crypto exchange) |
| Sign up | polymarket.us app/web → KYC → fund via **ACH (free)**; card/PayPal 2 % since 2026-12-01 |
| API | "Retail API": REST + WebSocket + FIX, Python/TS SDKs, Ed25519 keys; 25 req/s per IP; public book + incentive data at `gateway.polymarket.us/v1` |
| Fees | API taker `0.0695 × C × p(1−p)` with 70 % rebated until 2026-12-31; app taker 0.11; makers 0 |
| Incentives | Liquidity Incentive Program (open listing, ~$2.8 M active pools) — **retail API eligibility not confirmed**: ask support before relying on it |
| Operations | All resting orders are cancelled every Thursday 06:00–08:00 ET |

## Platform 3 — Interactive Brokers ForecastTrader / ForecastEx (optional)
IBKR account → enable ForecastEx event contracts → trade via the TWS API (exchange `FORECASTX`, limit orders
only). Fee $0.01/contract each side; 3.38 % interest. Useful mainly for economic/climate contracts.

## What NOT to sign up for
- Sportsbooks for automation (prohibited by their terms; accounts that hedge/win get limited).
- Broker front-ends (Robinhood, Webull, Coinbase) for the bot — worse fees, no automation API, no 1099 at Robinhood.
- Any paid data feed. Every dataset in this project is free and public.

## Record-keeping (all platforms)
Keep: the bot ledger (`~/.pmbot/pmbot.sqlite` — every order, fill, fee, settlement), monthly exchange
statements, deposit/withdrawal records, and 1099s. Tax treatment of event contracts is unsettled
(capital vs. Section 1256 vs. gambling); ask a tax professional and keep fill-level records regardless.
