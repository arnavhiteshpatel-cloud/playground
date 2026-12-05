# Team 01 — Platform discovery & legal/compliance (as of 2026-12-05)

*(Report text produced by the Team 01 research agent and saved by the coordinator; the agent's
harness blocked it from writing this file directly. Supporting files below were written by the agent.)*

Files: `FEES.md` (exact fee formulas, cited), `platforms.json` (structured per-platform facts),
`strategies.json` (platform-level opportunities), `pm/fees_verified.py` (new fee module), `scripts/`
(re-runnable censuses), raw evidence + archived source pages in `data/raw/01_platforms/` (`docs/`).

## Summary verdict
- **Only three venues are usable by a US retail bot through an official API**: **Kalshi** (REST/WS/FIX,
  demo env, trade-only key scopes), **Polymarket US** (QCX LLC; official "Retail API"), and
  **IBKR ForecastEx** (TWS API). Robinhood, Coinbase, Webull, DraftKings, FanDuel, Crypto.com, Novig,
  ProphetX, Gemini, Underdog, PredictIt are app-only/unverified for retail automation. **Polymarket
  international is eliminated** (US is "close-only" → VPN required → excluded); Betfair, Smarkets,
  Matchbook, Sporttrade eliminated.
- **No platform-level opportunity reaches $100/mo with evidence.** The one large open subsidy is the
  **Polymarket US Liquidity Incentive Program (LIP)** — $2.81M of active pools across 28,914 periods. A
  one-snapshot probe suggests a new $500 two-sided quote would win a sizeable share of the pool in many
  markets, but this ignores adverse selection, and retail-API eligibility is unconfirmed (terms notice
  404; listed under "Institutional"). Verdict: *Requires additional data* → forward shadow-quote collector.
- **Kalshi LIP is scheduled to end 2027-01-01**; Kalshi's Volume Incentive Program was terminated; the
  taker rebate requires ~2M effective volume/month (~8M contracts at 50¢) — out of reach.
- **Hurdle rate = interest**: Kalshi 3.50% APY (≥$250), ForecastEx 3.38%. $5k ≈ $14.6/mo; $100/mo of
  interest would need ≈$34k.
- **Sports contracts are the most legally fragile category** (LA, UT, NV, MD, MI, WA, OH, TN rulings/orders;
  Kalshi blocks UT and LA entirely). Non-sports markets (econ, weather, financial, crypto) are the safest base.
- **Tax treatment is unsettled**; no 1099-B is issued for event contracts → keep fill-level records.

## Questions investigated
1. Which venues can a US adult retail trader legally use; age limits; state exclusions?
2. Which offer an official API that permits automated trading; key scopes, rate limits, demo, historical data?
3. Exact current fees including rounding → FEES.md / `pm/fees_verified.py`.
4. Market-maker / liquidity incentive programs and whether a $100–$5k account can capture them.
5. CFTC status, sports-contract litigation, tax treatment.

## Data
| Dataset | Source | Coverage | File |
|---|---|---|---|
| Kalshi series fee census | public GET /series, /series/fee_changes | 17,445 series; 107 fee changes (2025-10-04→2026-09-03) | `kalshi_series_fees.parquet`, `kalshi_fee_changes.json` |
| Polymarket US incentive census | public gateway.polymarket.us/v1/incentives (active+pending) | 26,577 markets; 28,914 active liquidity periods | `pmus_incentives_20261205T0036.{json,parquet}` |
| PMUS LIP competition snapshot | public /market/slug/{slug} + /markets/{slug}/book | 262 programs stratified by category×subcategory×period; one snapshot ~00:50 UTC | `pmus_lip_competition_20261205T0050.parquet` |
| Source documents | docs.kalshi.com, help.kalshi.com, docs.polymarket.com, docs.polymarket.us + notices, CFTC filings, IBKR, Robinhood help | fetched 2026-12-05 | `data/raw/01_platforms/docs/` |

Limitations: kalshi.com returned 429 (not circumvented) — the 0.07 coefficient is confirmed via CFTC
filing, but whether S&P/Nasdaq index markets use 0.035 is unresolved. PMUS LIP terms notice (2026-11-03)
404s; polymarket.us ToS is JS-rendered and unread. Court outcomes are from press (secondary); PMUS
emergency rules are primary. Novig/ProphetX/Sporttrade details are secondary.

## Methods
Primary-source extraction (each `platforms.json` entry cites a source file or is marked secondary). Kalshi fee
census tabulates fee_type × fee_multiplier across all series. PMUS LIP census pages all programs and
aggregates pools by category/period. Competition probe: walks each side of the public book from the best
price to targetSize scoring DF^ticks × size, applies the maxSpread test (`docs/pmus_incentives_liquidity.md`),
and computes the share q/(S+q) a hypothetical q=500 quote at the best price would earn of each side's half
pool. One snapshot, one variant (q=500, seed=1); **not a backtest**.

## Results — viable venues
| | Kalshi | Polymarket US | IBKR ForecastEx |
|---|---|---|---|
| Regulator | KalshiEX LLC, CFTC DCM | QCX LLC, CFTC DCM+DCO | ForecastEx LLC DCM+DCO via IBKR (FCM) |
| Age | 18+ | 18+ | 18+ |
| Venue unavailable | UT, LA (secondary) | LA liquidation-only; NV | not verified |
| Category restrictions | sports: NV, MD, MI, WA; OH/TN at risk | MI sports; UT sports/culture/politics | n/a |
| API | REST, WS (auth), FIX, SDKs | REST, WS (auth), FIX, Python/TS SDKs | TWS API (OPT, exch FORECASTX, limit only) |
| Bots allowed | yes | yes ("Retail API") | yes |
| Key scopes | read / write::trade / write::transfer; trade-only key; IP allowlist | Ed25519 keys; scopes not documented | session; read-only mode |
| Demo env | yes | none found | paper (unverified for these contracts) |
| Historical data | free public /historical/* | live book/stats; no archive found | limited |
| Taker fee | 0.07·C·p(1−p)·mult | API 0.0695·C·p(1−p), 70% rebated to 12/31/26 (net ≈0.021); app 0.11 | $0.01/contract |
| Maker fee | 0 on most series; 0.0175 coef on 160 series (mostly sports + FED/CPI/payrolls) | 0 (rebate only ≥$10M/mo) | $0.01/contract |
| Fee rounding | direct members ~$0.0001; FCM/IB to cent | banker's rounding to cent per fill | n/a |
| Deposits | ACH free; card ≤2% | ACH free; card/PayPal 2% (since 12/1); stablecoin 0.05% | IBKR standard |
| Interest | 3.50% APY (≥$250) | none found | 3.38% |
| Rate limits | ~20 read/s, 10 write/s (Basic) | 25 req/s per IP | IBKR pacing |
| Tick | $0.01 on 99.9% of markets; fractional 0.01 contracts | per market; fractional | $0.01 |
| Downtime | maintenance windows | Thu 06:00–08:00 ET, all orders cancelled | IBKR hours |
| Retail incentives | LIP (ends 2027-01-01); combo-legs program | LIP ($2.81M active) | coupon only |
| Tax forms | 1099-INT, 1099-MISC; no 1099-B for event contracts | not verified | not verified |

### App-only front-ends (legal for manual use; no verified automation)
Robinhood (18+; fee k·p(1−p)·C with k=10%/5% Gold capped $0.01/contract + exchange fee; no 1099 for event
contracts; sports restrictions in MD/MI/NV, no new sports positions OH/LA, UT sports/culture/politics),
Coinbase & Webull (FCM routes to Kalshi → cent rounding, excluded from Kalshi LIP), DraftKings Predictions
(DKEX draft fees $0.01 taker / $0.0025 maker), FanDuel Predicts (CME), Crypto.com CDNA (public REST
market data; trading API institutional "contact us"), Novig (21+, not AZ/NV, public API disputed),
ProphetX (API per third parties; retail terms unverified), Gemini (prediction-market API endpoints exist),
PredictIt (10% profit fee + withdrawal fee; $3,500/contract cap).

### Eliminated
| Platform | Reason |
|---|---|
| Polymarket international | US "close-only" per geoblock list → VPN/offshore needed → excluded; rebates need ≥$200k 30-day volume |
| Betfair Exchange | no US exchange access |
| Smarkets | no US product live (plans announced Sept 2026) |
| Matchbook | no US access found |
| Sporttrade | few-state license; no CFTC designation found; no public trading API |
| Manifold | play money only |
| PredictIt (automation) | no trading API; 10% profit fee |

### Incentive program rules (primary)
- **Kalshi LIP**: scored per second; reference price where cumulative depth reaches 1/5 of Target Size;
  score = size × DF^ticks behind reference; both sides must reach Target Size (100–20,000); pools $1–$1,000
  per market per day, periods ≤31 days, $1 minimum payout; FCM/IB customers excluded; **ends 2027-01-01**.
  Combo-legs program = 25% of combo fees. Volume program terminated. Taker rebate needs ≥2M effective
  volume/mo. DLP / market-maker programs require signed agreements.
- **Polymarket US LIP**: score = DF^(ticks from best) × size, walking from the best price to targetSize;
  a side that never reaches targetSize scores 0; optional maxSpread test (seconds failing it are forfeited);
  each side normalised to 1.0; period types early / day_of / live / daily / daily_event; $1 minimum, paid in
  ~7 business days; listed as "Open" (no signup). Volume program = share of taker notional at 3–97¢ (none
  active). LP program needs $1M/mo + ECP status. Maker rebate tiers start at $10M/mo.

### Polymarket US LIP census & snapshot
Largest active pools: Football day_of $908k, Basketball live $644k, Football live $549k, BTC daily_event
$149k, USPRES daily_event $110k.

| Period type | n | Median pool | Books qualifying | Median reward/period, new 500×2 quote | Median capital |
|---|---|---|---|---|---|
| daily_event | 169 | $40 | 53% | $4.4 | $495 |
| live | 30 | $185 | 40% | $13.1 | $490 |
| early | 16 | $25 | 75% | $3.2 | $495 |
| day_of | 43 | $8 | 33% | $1.0 | $395 |
| daily | 4 | $400 | 25% | $2.9 | $495 |

By category, FIN/SCI/TECH medians ≈ $20–26; crypto/culture $0 (books don't qualify). Books are thin
(median targetSize 2,000; median bid-side score ≈57). **These are not profits — fills are not modelled.**

## Costs & capacity
~$0 recurring API costs; a Mac suffices. Fund via ACH (cards cost 2% at Kalshi and PMUS). Each PMUS LIP
500×2 quote ties up ≈$490 → $5k ≈ 10 markets; pools typically $8–185 per period. Fees at 50¢: Kalshi maker
0 (most non-sports series), taker 1.75¢/contract; PMUS API taker ≈0.52¢ until 12/31, ≈1.74¢ after.

## Risks & failure modes
Expanding state enforcement (a user's state can be blocked mid-position; PMUS made LA liquidation-only);
program terms can disappear (Kalshi LIP ends 2027-01-01; PMUS terms can change; retail eligibility
unverified; 70% API taker rebate ends 2026-12-31); PMUS cancels all orders every Thursday 06:00–08:00 ET;
unsettled tax treatment (if gambling, 90% loss-deduction limit — secondary); rewards are ordinary income
(1099-MISC); broker-routed accounts (Robinhood/Webull/Coinbase) pay cent rounding + commission and are
excluded from Kalshi LIP.

## Shared-library note
`pm/fees.py` rounds Kalshi fees up to the cent per order — out of date for direct members (~$0.0001
precision) and lacks maker/multiplier handling. New module `pm/fees_verified.py` provides `kalshi_fee`,
`kalshi_fee_for_series`, `polymarket_us_fee`, `polymarket_us_combo_fee`, `polymarket_intl_fee`,
`ibkr_forecastex_fee`. (Coordinator also added `pm.fees.kalshi_fee_direct` and fixed `system/pmbot/fees.py`.)

## What would change the verdict
Kalshi extends LIP past 2027-01-01 and the incentive-data analysis supports it; Polymarket US confirms retail
API accounts earn LIP rewards and a multi-day shadow log shows rewards > adverse selection on hypothetical
fills; PMUS extends the 70% API taker rebate; a federal-preemption ruling favourable to Kalshi (NJ cert);
IRS guidance on event-contract taxation.

## Recommended next step
1. Build a **read-only Polymarket US LIP shadow collector** (public gateway endpoints only): sample book +
   program every 1–5 s for 1–2 weeks across ~30 non-sports daily_event/early programs (FIN, MAC, SCI, TECH,
   POL); compute the hypothetical quote's per-second score, record trades that would have filled it, and
   mark those fills to settlement / next-day mid.
2. **Ask Polymarket US support whether retail API accounts are LIP-eligible** (human step, no account needed).
3. Kalshi: rely on the incentive-data analysis (Team 08), discounted for the 2027-01-01 end date.
4. Build on non-sports markets.

## Reproduce
```
cd /home/user/playground/prediction-markets
python research/01_platforms/scripts/kalshi_fee_census.py
python research/01_platforms/scripts/pmus_incentive_census.py
python research/01_platforms/scripts/pmus_lip_competition.py data/raw/01_platforms/pmus_incentives_<stamp>.parquet 4 500
python pm/fees_verified.py
```
All HTTP goes through `pm.http.get_json`. Live endpoints change; re-runs give different numbers.

## Secondary sources consulted late in the session
ProphetX API (alphascope.app/blog/prophetx-api; oddspapi.io/blog/?p=2839); Novig API (sportsapis.dev/novig-api;
apis.io/providers/novig); Crypto.com Predict Pro (crypto.com/us/product-news/predict-pro-…; crypto.com/exchange/api);
PredictIt CFTC approval (news.bloomberglaw.com …; cftc.gov/filings/documents/2026/orgdcmpredicltexhim1261104.pdf);
Smarkets US plans (covers.com …); Betfair/Sporttrade US (tech-insider.org …); Gemini prediction markets API
(developer.gemini.com/rest-api/prediction-markets/events/list-events).

Known residual error: in `platforms.json` the Robinhood Utah restriction is listed as "sports/culture/
elections/politics" (Robinhood help wording); the PMUS Utah rule is sports, entertainment/culture and politics.
