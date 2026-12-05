# REPORT.md — Team 02: Kalshi short-duration crypto event contracts (15-min up/down, hourly ladders)

Report date 2026-12-05. Public data only. No account, no authentication, no orders.
(Saved by the coordinator from the team's final hand-back; the harness blocked the team's own write.)

## 1. Summary verdict

**Negative. No strategy clears $100/month after fees on defensible evidence.**

- **H1 (fair-value taking): rejected.** I compared a Brownian model with the 60-second settlement averaging, logistic regressions and LightGBM against executable Kalshi quotes. Sample: BTC+ETH 15-min markets, 2026-10-01 to 2026-12-03, 12,128 markets, about 164k decision snapshots.
  - None beat the market's own mid on held-out log-loss. Test results: mid 0.4755, best model (logit on market price plus underlying) 0.4758, Brownian 0.4838, LightGBM on the underlying only 0.4846.
  - Every taker rule chosen on validation lost money on test, or had an interval spanning zero.
  - The market gets more accurate than any Binance-based model as expiry approaches. Market makers see the true CF Benchmarks index (BRTI), which Kalshi now streams to authenticated users.
- **H3 (lead-lag): rejected.** I used 551k trade prints with millisecond timestamps from 11 BTC markets, against Binance 1-second data.
  - Kalshi absorbs underlying moves within the same second. Correlation of 1-second changes is 0.58 at lag 0, 0.05 at +1 s, and about 0 beyond. At −1 s it is 0.15, so Kalshi slightly leads Binance's 1-second klines.
  - A latency-aware taker had gross 10-second markouts of −0.8 to +2.2¢; only a few small cells (n ≤ 111) exceeded 1¢, against fees of 0.8–1.4¢. Settlement PnL net of fees is negative in 31 of 32 cells.
- **H2 (calibration): calibrated.** Recalibration slopes are 0.95–1.01. YES was over-priced by 1–2 points in the 10–90¢ range during a strong BTC downtrend, but that pays only before fees.
  - The one net-positive pocket is buying the YES favourite at a 95–98¢ ask.
  - It returned +0.43¢ per contract pooled over 4 assets (CI +0.01 to +0.84¢), and +0.22¢ on SOL/XRP, which I hadn't looked at before the rule was fixed (CI −0.45 to +0.93¢). The mirrored NO rule returned −0.22¢.
  - This is a likely multiple-testing or regime artefact. Verdict: prospective paper trading only.
- **H4 (hourly KXBTCD ladders): rejected.**
  - No monotonicity violations in 30,762 synchronous snapshots.
  - The Brownian-model edge flips sign between the halves of the period.
  - YES longshots are over-priced (mid 1.5¢ vs realized 1.0¢), but the 1¢ spread absorbs it.
- **Capacity is not the constraint; the edge is.** The BTC 15-min touch holds about 4–5k contracts (~$1.4–2k), and about 7–10k within 2¢. ETH, SOL and XRP hold about 150–400 contracts at the touch.

## 2. Questions investigated and variant count

| # | Question | Variants tried |
|---|---|---|
| H1 | Can a fair-value model beat executable quotes after fees, out of sample? | 5 models × 6 thresholds on validation. 2 LightGBM configurations (the first overfit). Test evaluated once: 5 picks × 3 fill/entry variants. |
| H2 | Calibration and favourite-longshot bias at minutes 1–14 | 14 buckets × 2 sides (descriptive). 1 derived rule plus its mirror, checked on held-out time and on fresh assets. |
| H3 | Is there a seconds-scale lag a 150–500 ms taker could use? | Cross-correlation at lags −5..+10 s. 32 simulation cells. A taker-markout (maker) view. |
| H4 | Hourly ladders: monotonicity and vol-model mispricing | Static-arbitrage scan. 12 buckets. Brownian model × 3 thresholds × 2 halves. |

## 3. Data

| Data | Source | Coverage | Notes |
|---|---|---|---|
| 15-min market lists: open average (`floor_strike`), close average (`expiration_value`), result | Kalshi `/historical/markets` and `/markets?status=settled` | 2026-08-01 → 12-05; 11,952 markets each for BTC, ETH, SOL, XRP | — |
| 1-min candles: bid/ask OHLC, volume, open interest | Kalshi batch `/markets/candlesticks` | BTC+ETH from 2026-10-01; SOL+XRP from 2026-11-01; all through 12-04 | The batch endpoint returns nothing for markets archived before about 2026-10-01. The per-market fallback costs 1 request per market, so August–September was skipped. Parsing handles both tiers' field names; no NaNs found. |
| Trade prints (ms timestamps, taker side) | Kalshi `/markets/trades` | 11 BTC markets, 2026-11-24 → 11-30, 551k prints | About 50–90k prints and about 90 requests per market. This was the binding budget constraint. |
| Hourly ladders | KXBTCD settled markets plus batch candles | 2026-11-10 → 12-03, 560 events | Only the 13.7k of 103k strikes within ±2% of settlement; last 40 minutes before close. |
| Underlying | Binance spot 1-second klines from data.binance.vision | 2026-07-31 → 12-03; BTC, ETH, SOL, XRP | Used as a proxy for BRTI. |
| Live order books | Kalshi `/markets/{t}/orderbook` | 2026-12-05, about 52 minutes, 530 snapshots, 4 series | — |

**Why a proxy for BRTI.** The CF Benchmarks history passthrough requires authenticated requests plus an entitlement (docs.kalshi.com/cfbenchmarks/rest-passthrough, read 2026-12-05).

**Proxy validation.** I compared Binance 60-second-average returns with Kalshi's own settlement values across 11,853 BTC windows.
- Correlation is 0.9994, with a residual of 0.76 bp against a 22.8 bp return standard deviation.
- The up/down sign agrees in 98.0% of BTC windows and 98.3% of ETH.
- Disagreements cluster at near-ties, which is exactly where informed market makers have the advantage.

**Limitations.**
- Candles give only a quote snapshot at each minute end.
- The test windows are 15 days.
- The whole sample is one crash regime: BTC fell from about $85k to about $45k.

## 4. Methods

**Contract and model.**
- From `rules_primary`: YES if the 60-second BRTI average before close is at least the 60-second average before open.
- For s ≥ 60 seconds to close, the settlement average minus the current price has variance σ²(s − 40) under Brownian motion.
- So P(YES) = Φ(ln(S/S_open) / (σ√(s − 40))). σ² blends 1-hour realized variance from 1-minute returns with 15-minute realized variance from 1-second returns.

**Decision and fills.**
- Decisions are taken at minutes 1–14 after open.
- Features use only Binance klines completed at least 2 seconds before the decision time.
- Fills: buy YES at the ask close of the candle ending at the decision time, or buy NO at 1 − bid close. A pessimistic variant takes the worse of that and the next minute's opening quote.
- Positions are held to settlement.

**Fees.** Taker fee = 0.07 × C × P(1−P).
- The series report `fee_type` quadratic with multiplier 1 (KXBTC15M, KXETH15M, KXBTCD, KXETHD, KXBTC).
- `/series/fee_changes` returned no changes for KXBTC15M.
- The 0.07 coefficient was cross-checked by Team 01 against a CFTC filing.
- Rounding follows docs.kalshi.com/getting_started/fee_rounding: direct-member balances align to $0.0001. I conservatively round each order's fee up to $0.0001.
- `pm/fees.py`'s cent round-up is the FCM-member rule.
- No maker fee or settlement fee applies to these series.

**H1 split.**
- Train 10-01 → 11-04, validation 11-05 → 11-18, test 11-19 → 12-03.
- Each model's threshold was chosen on validation (n ≥ 100); models were refit on train+val and tested once.
- Confidence intervals use a day-block bootstrap.

**H3 method.**
- Ask proxy: the first YES-taker print at or after decision time plus latency L. Bid proxy: the first NO-taker print.
- Signal: Φ(Φ⁻¹(Kalshi mid D seconds ago) + change in the Binance z-score since then), with D ∈ {2, 5} s and L ∈ {0.15, 0.3, 0.5, 1.0} s.
- Evaluation: markouts at 10 s and 60 s, and settlement PnL net of fees.

## 5. Results

### 5.1 H1 — fair value vs quotes (test period, 38,139 snapshots)

| Model | Test log-loss | Test Brier |
|---|---|---|
| Market mid | **0.4755** | **0.1604** |
| A Brownian with averaging | 0.4838 | 0.1628 |
| B Logit, underlying only | 0.4835 | 0.1628 |
| C LightGBM, underlying only | 0.4846 | 0.1630 |
| D Logit, market + underlying | 0.4758 | 0.1605 |
| E LightGBM, market + underlying | 0.4773 | 0.1608 |

Brier score, mid vs Brownian model, by minute: minute 1 is 0.2328 vs 0.2337, and minute 14 is 0.0547 vs 0.0662. The market's advantage grows toward expiry.

Taker strategies on test (thresholds from validation; per contract, net of fees):

| Strategy | n | Mean per contract | 95% CI | Win % | Profit factor | Max drawdown (1 lot) | % positive days |
|---|---|---|---|---|---|---|---|
| A, edge > 8¢ | 1,547 | −1.71¢ | [−4.0, +1.3] | 32% | 0.90 | $36.8 | 33% |
| A, first entry per market | 854 | −2.79¢ | [−5.8, +1.0] | 34% | 0.85 | $29.3 | 33% |
| B, > 8¢ | 1,685 | −1.59¢ | [−3.9, +1.3] | 26% | 0.90 | $42.3 | 40% |
| C, > 8¢ | 1,441 | −2.44¢ | [−4.4, −0.2] | 31% | 0.86 | $40.8 | 27% |
| D, > 1¢ | 199 | +0.20¢ | [−6.6, +8.6] | 63% | 1.01 | $5.1 | 67% |
| D, pessimistic fill | 197 | +0.01¢ | [−7.1, +7.7] | 63% | 1.00 | $5.5 | 67% |
| E, > 8¢ | 7 | n/a | — | — | — | — | — |
| Naive: take every quote | 38,139 | −2.09¢ | [−3.0, −1.1] | 70% | 0.88 | $736 | 13% |

The validation positives (A and B at 5–8¢ thresholds, +1 to +2¢ with intervals spanning zero) did not replicate on test.

### 5.2 H2 — calibration (BTC+ETH, 12,128 markets, minutes 1–14 pooled)

| Mid bucket | n | Mid | Realized YES rate | Spread | Buy YES at ask, net | Buy NO at 1−bid, net |
|---|---|---|---|---|---|---|
| 0–2¢ | 10,001 | .008 | .007 | 0.13¢ | −0.25¢ | 0.00¢ |
| 10–20¢ | 13,272 | .150 | .146 | 1.06¢ | −1.88¢ | −0.96¢ |
| 30–40¢ | 16,122 | .351 | .342 | 1.08¢ | −3.03¢ | −1.25¢ |
| 50–60¢ | 17,275 | .549 | .541 | 1.08¢ | −3.10¢ | −1.44¢ |
| 60–70¢ | 15,214 | .650 | .628 | 1.08¢ | −4.33¢ | +0.07¢ |
| 80–90¢ | 12,216 | .850 | .846 | 1.05¢ | −1.73¢ | −1.11¢ |
| 95–98¢ | 5,500 | .966 | .976 | 0.16¢ | **+0.69¢** [0.12, 1.27] | −1.32¢ |
| 98–100¢ | 9,486 | .992 | .995 | 0.13¢ | +0.14¢ | −0.38¢ |

- Recalibration slopes (pre-test period) at minutes 1, 5, 10, 13 and 14 are 0.95, 1.01, 1.01, 1.00 and 1.00.
- The YES over-pricing coincides with the crash; the YES base rate was 47–48%. Before fees, buying NO earns +0.1 to +1.7¢; after fees it is at or below zero.
- Spreads are 1¢ in the 10–90¢ range and 0.1–0.2¢ outside it (a finer tick grid applies near 0 and 1). Near expiry the spread is about 0.5¢.
- SOL and XRP show the same picture, with 1.3¢ spreads.

### 5.3 H3 — lead-lag

- Cross-correlation of 1-second changes: lag −1 s 0.147, **lag 0 0.579**, +1 s 0.048, +2 s 0.032, |lag| ≥ 3 s at most 0.04.
- Simulation: gross 10-second markouts −0.8 to +2.2¢ (above 1¢ only in cells with n ≤ 111), against fees of 0.8–1.4¢. Settlement PnL net of fees is negative in 31 of 32 cells; the exception is +0.6¢ on n = 184, which is noise.
- **Maker view.** Contract-weighted taker markouts against the mid are +0.07¢ at 1 s, +0.14¢ at 10 s and −0.06¢ at 60 s.
  - Takers cross a half-spread of about 0.5¢ yet lose roughly nothing against the mid.
  - So resting orders are adversely selected by about the half-spread, and a retail maker at the back of a 2–5k-contract queue would do worse.
- **Scope.** One-minute candles cannot test this hypothesis at all. Any sub-second lag would need tick-level BRTI and a quote feed.

### 5.4 Favourite rule (from H2): first entry per market, pessimistic ask, net of fees

| Asset | Pre-test (Oct–Nov 18) | Test (Nov 19 – Dec 3) |
|---|---|---|
| BTC | +0.16¢ [−0.79, +1.09], n = 1,286 | +0.47¢ [−1.3, +1.9], n = 369 |
| ETH | +0.53¢ [−0.21, +1.25] | +1.97¢ [+0.95, +2.83], n = 365 |
| SOL (fresh asset) | +0.22¢ [−1.1, +1.5] | +0.36¢ [−1.0, +1.6] |
| XRP (fresh asset) | −0.08¢ [−1.3, +0.9] | +0.46¢ [−1.0, +1.9] |

- Pooled over all 4 assets: +0.43¢ [+0.01, +0.84], n = 5,064, 64 days, win rate 97.3%, average loss −0.97 per contract.
- SOL and XRP alone: +0.22¢ [−0.45, +0.93].
- Mirrored NO-favourite rule: −0.22¢ [−0.79, +0.35]. Both sides together (a symmetric favourite-longshot effect): +0.09¢ [−0.28, +0.44].
- About 28 bucket-and-side cells were scanned to find this, which puts it at roughly a 2-sigma result. That is not significant after the multiple-testing correction, and the asymmetry between sides points to regime or noise.

### 5.5 H4 — hourly KXBTCD (560 events, 30,762 snapshots at 5-minute steps in the last 30 minutes)

- **Static arbitrage:** zero violations where a higher strike's bid exceeds a lower strike's ask.
- **Calibration:** YES longshots are over-priced (mid 1.51¢ vs realized 0.98¢; mid 3.3¢ vs 2.6¢). Buying NO there nets −0.05¢ [−0.65, +0.45] and −0.02¢ [−0.85, +0.77], because the ladder spread is 1¢.
- **Regime effect:** YES in the 20–35¢ range was over-priced (mid .272 vs realized .224). Buying NO there nets +3.0¢ [+1.0, +4.9], which is consistent with the crash pushing "above" strikes to lose rather than a structural edge.
- **Brownian model:** Brier 0.0915 vs the mid's 0.0906. The taker returns +0.6 to +2.5¢ in the first half and −1.6 to −3.3¢ in the second half; pooled at a 2¢ threshold it is −0.56¢ [−2.0, +0.8].
- **Deribit:** comparing against short-dated implied vol was not feasible. Free historical data covers only the 30-day DVOL index, so a prospective collector would be needed.

## 6. Costs, capacity and capital scenarios

Live order book, 2026-12-05 (medians):

| Series | Median volume per 15-min market | Ask size at touch (mid .3–.7) | Ask depth within 2¢ | Dollars at touch |
|---|---|---|---|---|
| BTC | 3.4M contracts | ~4,900 | ~7,900 | ~$2,100 |
| ETH | 220k | ~400 | ~1,260 | ~$210 |
| SOL | 94k | ~170 | ~940 | ~$86 |
| XRP | 118k | ~290 | ~890 | ~$160 |

- **Costs:** the taker fee is 1.75¢ per contract at 50¢ and 0.2¢ at 97¢, plus the half-spread. Data and software cost nothing.
- **Capital scenarios:**
  - **All taker strategies (H1, H3, H4):** expected net is ≤ $0/month at $100, $250, $500, $1k, $2k and $5k.
  - **Favourite rule, if the +0.43¢ point estimate were real:** with 4 concurrent positions and about 79 trades/day, $1k would earn about $88/day with a daily standard deviation of about $344 and a worst day of −$800 (all scales linearly with capital).
  - **Why I don't stand behind that:** the interval spans almost zero to double the point estimate, and the fresh-asset estimate is about half and not significant. I therefore report it as **null**: no defensible estimate, and the capital needed for $100/month is unknown.

## 7. Risks and failure modes

- **Information disadvantage.** Market makers see the true BRTI and its running 60-second average in real time. Public-exchange proxies disagree with settlement in about 2% of windows, concentrated where a model would claim edge.
- **Regime dependence.** The whole sample is a crash.
- **Tail risk.** The favourite rule wins about 0.4¢ against losses of about 97¢.
- **Stale snapshots.** The candle quote may move within 150–500 ms of latency.
- **Rule changes.** Fees, the tick grid and early-close rules can change.
- **Eligibility.** Kalshi is a CFTC-regulated exchange open to adults 18+ in most US states; verify the state at signup.

## 8. What would change the verdict

- The favourite rule holding at ≥ +0.5¢ net over ≥ 2,000 prospective markets across 4 or more assets, or a symmetric favourite-longshot effect appearing.
- Tick-level BRTI access showing quote lags longer than 500 ms near expiry.
- A maker or liquidity incentive appearing on these series.

## 9. Recommended next step

1. Do not fund any taker strategy on Kalshi 15-min crypto or hourly ladders.
2. Optionally, run a zero-cost prospective paper test of the favourite rule for 4–6 weeks:
   - Extend `c05_orderbook_sampler.py` to log each market's book in its last 5 minutes.
   - Record the real ask and size when the mid first enters 95–98¢.
   - Stop the test if the running mean is below +0.3¢ after 1,000 markets.

## Reproduce (from `research/02_kalshi_crypto/`)

```
python c01_markets.py
python c02_binance_1s.py <SYM> 2026-07-31 2026-12-04        # BTCUSDT ETHUSDT SOLUSDT XRPUSDT
MIN_DAY=2026-10-01 python c03_candles.py KXBTC15M KXETH15M
MIN_DAY=2026-11-01 python c03_candles.py KXSOL15M KXXRP15M
python c04_features.py KXBTC15M KXETH15M KXSOL15M KXXRP15M
python c06_h2_calibration.py KXBTC15M KXETH15M             # env H2_START/H2_END/H2_TAG
python c08_h1_model.py --val_start 2026-11-05 --test_start 2026-11-19 [--final]
python c07_trades.py KXBTC15M 17 2026-11-25T00:07:00Z 2026-12-03T23:00:00Z && python c10_h3_leadlag.py
python c13_favorite_rule.py
python c09_hourly.py KXBTCD 2026-11-10 2026-12-04 && python c11_h4_hourly.py KXBTCD 2026-11-10 2026-12-04
python c05_orderbook_sampler.py 75 20 && python c12_orderbook_summary.py
```
`common.py` holds the fee function, the Binance loader and paths. Derived outputs (not in git; 511 MB raw) are in
`data/raw/02_kalshi_crypto/derived/`: `h1_results_final.json`, `h2_calibration_pooled.csv`, `h2_favorite_rule.json`,
`h3_leadlag_sim.csv`, `h3_xcorr.csv`, `h4_KXBTCD_calibration.csv`, `orderbook_summary.csv`.
