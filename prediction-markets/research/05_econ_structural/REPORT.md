# Team 05 report: Kalshi structural arbitrage and scheduled economic releases

Date: 2026-12-05. Public data only; no accounts, no orders.
(Saved by the coordinator from the team's final hand-back; the harness blocked the team's own write.)

## 1. Summary verdict

**Negative on both parts.** None of the strategies tested here can be expected to net $100/month for a retail trader.

**Part A: structural arbitrage on Kalshi.** This needs no prediction. I tested 1,033 settled multi-market events from 115 series in 11 categories, 2026-10-06 to 2026-12-04, with 1-minute and hourly candles. I also took 9 live snapshot rounds of about 17k markets each (685 mutually exclusive events, 252 strike ladders), with full order books for every event flagged before fees.
- **Mutually exclusive baskets.** All-NO is net-positive in 0.6% of 497 events, median edge $0.0055 per basket. All-YES on demonstrably exhaustive events: 3.0% of 198 events, median $0.0066, every episode 60–120 s long.
- **Strike ladders.** Net-positive in 1.5% of 529 events, median $0.0065 per contract pair.
- **Episodes.** 22 valid net-positive episodes in 57 days. 10 of them had zero traded volume in any leg. The rest sit mostly in deep tails (legs priced 0.97–0.99 or ≤ 0.03).
- **Dollars at stake.** Upper bound: per-contract edge times all volume traded in the event during each episode. That totals **$21 for the whole sample**, about $0.02 per event.
- **Before fees vs after.** Bids sum above $1 at some point in 27% of mutually exclusive events, but those gaps are $0.01–0.02 across 6–10 legs and taker fees remove them. Quotes are held just inside the after-fee no-arbitrage band.
- **FCM accounts** (Robinhood/Webull, fees rounded to the cent) see essentially zero net violations.
- **Live snapshots:** 0 valid net-positive violations. The only after-fee "positives" were Netflix "#1 movie" events: YES asks sum to $0.26, and up to 2,102 baskets were executable on the book. But only 10 titles are listed, so an unlisted winner makes every leg NO. That is a bet, not an arbitrage.
- **Linked series:** 6,318 live comparisons of range brackets against "above X" ladders (KXBTC/KXBTCD, KXETH/KXETHD) found 0 violations even before fees (best edge 0.00 to −$0.01).

**Part B: scheduled releases.**
- **Daily AAA gas (KXAAAGASD).** About 0.5–1M contracts a day by Nov–Dec 2026.
  - My public-data model (lagged AAA plus NY Harbor gasoline spot) beats a random walk: RMSE 0.95–1.20¢ vs 1.4–2.0¢.
  - The market is far better: the median implied by its prices has an RMSE of **0.28¢** at 21:00 UTC, against 0.95¢ for my model (n = 140 days).
  - All 24 validation variants lost money.
  - Frozen out-of-sample test (Sep 1–Dec 4): **587 trades, −$23.29, mean −$0.040 per contract (95% CI −$0.053 to −$0.026), 0 of 4 months profitable.** Brier: model 0.075 vs market mid 0.019.
- **CPI and core CPI against the Cleveland Fed nowcast.** About 47 monthly events per series.
  - Headline CPI: the market wins on Brier in all 4 horizon/split cells, and P&L is negative in all 4.
  - Core CPI: P&L is slightly positive in all 4 cells, but every 95% CI includes 0. The model's Brier is worse than or equal to the market's (the core nowcast is just a 12-month moving average), so this is most likely noise.
  - Power is the binding problem: detecting a 3¢ edge needs about 700 independent bets, roughly 60 years of releases.

**Recommendation.** Do not pilot. The only cheap optional follow-up is a prospective, exchange-wide violation logger to measure real depth on the rare 60-second blips. My prior that it clears $100/month is low.

## 2. Questions investigated
1. **(A1)** On mutually exclusive (MECNET) events: how often is Σ YES ask < $1 (exhaustive events only) or Σ YES bid > $1, after current fees and rounding? How long, how much size, and is it only in illiquid tails?
2. **(A2)** On DIRECNET "above X" ladders: how often does bid(X_high) exceed ask(X_low)?
3. **(A3)** Are linked series consistent (range ladder vs above-X ladder, same underlying and expiry)?
4. **(B1)** Does a free public-data nowcast beat KXAAAGASD after fees, out of sample?
5. **(B2)** Does the Cleveland Fed nowcast beat KXCPI and KXCPICORE prices at 1 day and 7 days before release?
6. What do Kalshi's fee, rounding and collateral-return rules imply for basket arbitrage?

## 3. Platform facts (verified 2026-12-05)
- **Fees.**
  - Taker fee = 0.07 × multiplier × C × P(1−P).
  - Direct members are charged at $0.0001 precision; FCM members round to the cent. Source: docs.kalshi.com/getting_started/fee_rounding.md. I used Team 01's `pm.fees_verified`.
  - Makers pay 0 on most series. On `quadratic_with_maker_fees` series (KXCPI, KXFED, KXPAYROLLS, KXAAAGASM, …) makers pay 25% of the taker rate.
- **Index-market fees.** The API lists KXINX, KXINXU, KXNASDAQ100 and similar as quadratic with multiplier 1.0. `GET /series/fee_changes` shows KXINX and KXNASDAQ100 reset to quadratic/1.0 on 2026-07-03. So any old half-rate index fee is not reflected in the API. The PDF schedule could not be fetched (kalshi.com returns 429 here).
- **Collateral return.** Source: help.kalshi.com/en/articles/13823816-collateral-return (dated 2026-11-03).
  - Events carry `collateral_return_type`: MECNET for mutually exclusive, DIRECNET for directional ladders.
  - When enabled, a hedged basket only ties up its maximum possible loss.
  - It is **off by default**, is locked per event at your first order there, and "may make you unable to sell positions for which you've already had collateral returned."
  - Implication: capital is not the binding constraint for true arbitrage; edge times depth is.
- **Order batches are not atomic.** Batch Create Orders V2 processes orders one at a time, so a basket can fill partially (leg risk).
- **API limits.** Batch candles: ≤ 100 tickers and ≤ 10,000 periods per request, live tier only. The batch endpoint returns nothing for historical-tier markets, which must be fetched one market per request. The event-candles endpoint also returns nothing for historical events.
- **Request budget.** The shared limiter gave each of my processes about 0.5 requests per second. Kalshi returned bursts of 429s; about 11 requests were abandoned (logged).

## 4. Data
All files are under `data/raw/05_econ_structural/` (not in git).

- **Universe.** `universe_markets.parquet` / `universe_events.parquet`: 1,033 events and 41,948 markets settled 2026-10-06 to 2026-12-04; 498 MECNET, 530 DIRECNET.
  - Up to 8 series per category × netting type, chosen from the 2026-12-05 open-event snapshot with recurring series preferred.
  - Up to 10 events per series, evenly spaced in time.
- **Universe candles.**
  - 1-minute: final ≤ 24 h of each event; shorter for events with many markets, at 40,000/n_markets minutes. About 2.8M candles.
  - Hourly: event life, capped at 30 days. About 0.8M candles.
- **Live snapshots.** `live/tob_*.parquet` (top of book with sizes) and `live/books_*.json` (full books for flagged events): 9 rounds on 2026-12-05, 01:09–02:57 UTC.
- **Gas.** `mk_KXAAAGASD.parquet` and hourly candles `cd_KXAAAGASD_p60.parquet`: 254 daily events, 2026-03 to 2026-12-04. To save requests, historical-tier events only include strikes within ±1.6¢ of the previous AAA value.
- **CPI.** `mk_/cd_KXCPI*`: hourly candles for the final 10 days. Markets with strike info start Dec 2022.
- **Cleveland Fed.** `cleveland_nowcast_month.parquet`: daily nowcasts per target month since 2013-07 (4,733 CPI rows), plus actuals.
- **FRED.** DGASNYH, DCOILWTICO, GASREGW, CPIAUCSL, ICSA.

### Limitations
- Candles are sparse (emitted only in minutes with activity) and were forward-filled.
- Historical depth does not exist. Candles carry prices, not sizes, so capacity is bounded by traded volume and live depth.
- I used the conservative within-minute prices: ask = max(open, close), bid = min(open, close). Sub-minute violations are invisible, which biases frequency down, but REST polling could not catch them either.
- Cleveland nowcast vintages appear to be the archived daily values, but whether they were ever re-estimated is not documented.
- Yahoo Finance (RBOB futures) returned 429, so I used FRED DGASNYH lagged 2 days.
- python-requests to FRED timed out from this sandbox, so FRED was fetched with curl (5 requests).

## 5. Part A methods and results

**Validity filters.**
- **All-YES** counts only if both tails are covered (a "less" and a "greater" market exist) and exactly one market settled YES. The second condition also proves the market list is complete.
- **All-NO** counts if at most one market settled YES. Its payoff is at least |S|−1, computed on the best subset of legs: Σ max(0, bid − fee) − 1.
- **Ladders** are always valid.

**1-minute grid, final ≤ 24 h of each event:**

| Check | Events | % with any violation | % of event-time in violation | Median edge |
|---|---|---|---|---|
| all-YES, before fees | 198 | 23.2% | 0.43% | $0.020 |
| all-YES, net (direct, 1 lot) | 198 | 3.0% | 0.004% | $0.0066 |
| all-YES, net (FCM) | 198 | 0.5% | 0.0005% | — |
| all-NO, before fees | 497 | 27.4% | 3.29% | $0.030 |
| all-NO, net (direct) | 497 | 0.6% | 0.003% | $0.0055 |
| all-NO, net (FCM) | 497 | 0% | 0% | — |
| ladder, before fees | 529 | 7.8% | 0.18% | $0.010 |
| ladder, net (direct) | 529 | 1.5% | 0.022% | $0.0069 |
| ladder, net (FCM) | 529 | 0.4% | 0.0004% | — |

On the hourly grid net violations are rarer still: all-YES 0/115, all-NO 1/304, ladder 1/361.

**The 22 valid net episodes (19 events).**
- Median duration 60–360 s. The longest was 44 min, a KXSILVERD ladder with a $0.0026 edge.
- The two largest edges, $0.139 (KXHIGHDEN) and $0.136 (KXSILVERD), each lasted 60 s with **zero volume**. They look like stale or crossed quotes at a single minute boundary.
- Edge × all volume traded in the event during each episode sums to **$20.97** over the whole sample.

**Where the before-fee gaps are.** Mostly Climate (weather brackets, 818 all-NO episodes) and Politics (484). They are typically $0.01–0.02 above $1 across 6–10 legs, so taker fees exceed the gap.

**Live (9 rounds).**
- All-NO: 5,840 event-snapshots, 1.0% positive before fees, 0% after (median net −$0.021).
- Ladders: 2,010 snapshots, 0% positive even before fees.
- All-YES: the only after-fee positives were the non-exhaustive Netflix events (18 snapshots).
- Linked series: 0 of 6,318 comparisons positive. S&P/Nasdaq range events were not open during the window, so they were not tested live.

**Conclusion.** Market makers (who pay no maker fee on most series) keep these books inside the after-fee no-arbitrage band. Capturing the residue would need exchange-wide WebSocket streaming (which requires an account), non-atomic multi-leg execution, and beating those market makers.

## 6. Part B methods and results

### 6.1 Daily AAA gas, KXAAAGASD
**Setup.**
- An event for day D asks whether the AAA average on D is strictly above X. About 17 strikes, 0.5¢ apart.
- The event opens about 13:00 UTC on D−1 and closes 04:59 UTC on D.

**Model.** Walk-forward OLS refitted daily:
- ΔA on two AAA lags, the 7-day mean change, 5- and 10-day changes in NY Harbor spot (lagged 2 days), and the deviation of the retail-wholesale gap from its 60-day mean.
- Normal or t(4) errors, σ from the last 60 residuals.

**Splits.**
- Warm-up: before 2026-07.
- Validation: Jul–Aug 2026, used to pick decision hour (15/21/03 UTC), distribution and θ (0/0.02/0.05/0.10). That is 24 variants.
- Test: Sep 1–Dec 4, touched once.

| RMSE of A_D (cents) | 15:00 UTC | 21:00 UTC | 03:00 UTC |
|---|---|---|---|
| Market-implied median | 0.72 | 0.28 | 0.25 |
| My model | 1.15 | 0.95 | 0.96 |
| Random walk | 1.56 | 1.40 | 1.39 |

**Validation.** All 24 variants lost money. Brier on near-the-money markets: model 0.146 vs mid 0.058. The least-bad variant was 21:00 UTC, Normal, θ = 0.05.

**Frozen test with that variant.**
- 587 trades, −$23.29, mean −$0.040 per trade, CI [−0.053, −0.026].
- Win rate 4.4%, profit factor 0.37, max drawdown $23.3.
- Monthly: Sep −6.34, Oct −11.75, Nov −4.87, Dec −0.33 (4 days).
- Every one of the 12 hour × θ test cells is negative, with CIs excluding 0.

**Interpretation.** Traders evidently use real-time station-level data such as GasBuddy or OPIS. Matching them would need a prospective GasBuddy collector, since no free history exists, and the gap to close is already only 0.28¢.

### 6.2 CPI and core CPI vs the Cleveland nowcast
**Model.**
- P(print > X) = P(actual ≥ X + 0.05), with actual ~ N(nowcast + bias, σ).
- Bias and σ are horizon-specific Cleveland errors, from an expanding window since 2013.
- The nowcast used is the last one dated strictly before the decision day.
- θ = 0.05 fixed in advance. Validation: events closing before 2025; test: 2025-01 to 2026-11.

| Series | Horizon | Split | Markets / events | Brier model | Brier mid | Trades (θ=0.05) | P&L, $ per 1-lot | 95% CI, mean P&L per event |
|---|---|---|---|---|---|---|---|---|
| CPI | 1d | val | 103/24 | 0.181 | 0.096 | 71 | −2.22 | [−0.27, 0.09] |
| CPI | 1d | test | 95/23 | 0.130 | 0.098 | 58 | −2.79 | [−0.33, 0.13] |
| CPI | 7d | val | 105/24 | 0.169 | 0.102 | 67 | −0.69 | [−0.23, 0.19] |
| CPI | 7d | test | 109/23 | 0.115 | 0.089 | 51 | −1.97 | [−0.26, 0.13] |
| Core | 1d | val | 98/24 | 0.135 | 0.087 | 66 | +1.10 | [−0.17, 0.27] |
| Core | 1d | test | 90/23 | 0.126 | 0.127 | 51 | +0.58 | [−0.16, 0.22] |
| Core | 7d | val | 89/24 | 0.139 | 0.104 | 60 | +3.25 | [−0.06, 0.33] |
| Core | 7d | test | 82/23 | 0.147 | 0.131 | 51 | +2.18 | [−0.10, 0.32] |

The core-CPI profits are inconsistent with the model's worse Brier score, so they are likely noise. Even if real, they are about 1–5¢ per contract on about 5 signals a month, i.e. under $20/month at 100 lots.

### 6.3 Not backtested
- **Jobless claims, mortgage rates, payrolls, U3, Fed, GDP.** Free inputs are weak compared with what these markets already price, and n is small.
- **KXTSAD (TSA screenings).** Too thin: about 1.6k contracts per event, 56 events.

## 7. Costs and capacity
- **Part A.** Upper bound $21 per 1,033 events. Even scaled to about 40k events a month, the ceiling is about $800/month of *total* edge × volume, assuming 100% capture at zero latency, which is impossible. A realistic retail share is far below $100/month.
- **Part B.** Liquidity is ample (gas 0.5–1M contracts a day); the edge is negative.
- **Running cost:** $0 for data.

## 8. Risks
- Leg risk from non-atomic batches.
- Exhaustiveness traps: Netflix, Trump-photo and Hormuz events have no "other" market.
- Collateral-return lock-in per event.
- Phantom violations from stale quotes.
- FCM cent rounding.
- Adverse selection against better-informed traders (Part B).

## 9. What would change the verdict
- **Part A:** a prospective WebSocket log showing net-positive violations with at least 100 contracts of depth lasting at least 5 s, at more than about 30 a day.
- **Gas:** a free real-time proxy that beats 0.28¢ RMSE (evening) or 0.72¢ (15:00 UTC).
- **CPI:** decades more data, or a better free nowcast.

## 10. Next step
- Optional, low priority: run `a04_live_snapshots.py` for several days at a slow cadence (about 280 requests per round), then `a05_analyze_live.py`.
- Optional: a GasBuddy national-average logger.

## Reproduce
From `research/05_econ_structural`:
```
python a01_build_universe.py
python a02_collect_candles.py 0 2 & python a02_collect_candles.py 1 2
python a03_analyze_structural.py && python a07_summarize_structural.py
python a04_live_snapshots.py 5 60 && python a05_analyze_live.py && python a06_cross_series.py
python b01_cleveland_nowcast.py && python b03_external_data.py
python b02_collect_markets_candles.py KXCPI KXCPICORE --days 10 --period 60
python b04_collect_gas.py && python b05_gas_model.py && python b07_gas_market_implied.py
python b06_cpi_model.py
```

**Variants tried.**
- Part A: descriptive only — 3 checks × 4 fee modes × 2 grids, nothing selected.
- Gas: 24 validation variants, 1 frozen test, 12 sensitivity cells.
- CPI: 2 series × 2 horizons × 3 θ, with θ fixed in advance.

**Notes for `pm/`.**
- `pm/fees.py` cent rounding overstates fees for direct members.
- `batch_candlesticks` returns nothing for historical-tier markets.
- b02/b04 parsers were switched to `pm.kalshi.normalize_candle` after the coordinator's alert. The historical-tier candles that were already cached were re-parsed correctly when the scripts were rerun.

## strategies.json
| ID | Strategy | Verdict |
|---|---|---|
| T05-A1 | Mutually exclusive baskets | Rejected |
| T05-A2 | Ladder arbitrage | Rejected |
| T05-A3 | Linked series | Rejected |
| T05-B1 | Gas nowcast | Rejected |
| T05-B2 | CPI vs Cleveland nowcast | Theoretically interesting but unsupported |
| T05-B3 | Other releases | Theoretically interesting but unsupported (not tested) |

Tables in `out/`: structural_summary.csv, structural_episodes_valid.csv, live_violations.csv, live_depth.csv, live_cross_series.csv, gas_validation_grid.csv, gas_test_sensitivity.csv, gas_test_trades.csv, gas_forecasts.csv, gas_market_implied_median.csv, cpi_summary.csv, cpi_model_vs_market.csv.
