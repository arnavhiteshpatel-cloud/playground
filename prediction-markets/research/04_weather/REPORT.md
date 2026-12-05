# Team 04: Weather and environmental markets (Kalshi daily temperature)

Report date 2026-12-05. Public data only. (Saved by the coordinator from the team's final hand-back; the harness
blocked the team's own write.)

## Summary verdict: NEGATIVE

None of the three hypotheses gives a realizable edge for a retail participant. All three were tested on 20 US daily-high series over 61 days of out-of-sample market data (Oct 5 to Dec 4, 2026).

- **H1, model vs market.** The Kalshi ladders are much sharper than any forecast we could build from free data.
  - The **market-implied** daily-max forecast has an MAE of **1.15 °F** the evening before and **0.98 °F** on the morning of the day.
  - Our best model uses the freshest NBM run available at decision time, plus station bias correction and METAR observations so far. Its MAE is **1.86 / 1.68 °F**.
  - On average the market puts **0.42 / 0.49** probability on the bracket that settles YES. The model puts **0.25 / 0.27** on it.
  - Every trading-threshold variant loses money after fees, in both validation and test. For example, at a 5¢ edge threshold the test result is −2.4¢ per contract in the evening (n=1,978, 95% CI −3.9 to −0.9) and −3.4¢ in the morning (n=1,905, CI −4.8 to −1.9).
  - When the market price is included in a regression, the model's coefficient is significantly **negative** (−0.27 ± 0.08). Where the model disagrees with the market, the market is right.
- **H2, observation lag.** After a METAR makes a bracket impossible, the quotes are already dead.
  - Of 2,356 dead-bracket signals, only 4 still had a bid about 8 minutes after the METAR, and those bids were 1¢.
  - On 1-minute candles (a sample of 119 signals), **74% of bids had already collapsed before the METAR's valid time**, and 100% within 3 minutes.
  - This is a sub-minute latency race against bots that use faster data. There is also a tail risk: the settlement value fell below the METAR maximum on about 0.4% of station-days.
- **H3, ladder sums.** Buying a full ladder costs a median of **1.07** (1.05–1.08 in popular cities, 1.14–1.17 in obscure ones). Selling one fetches a median of **0.96**.
  - Only 25 of 33,482 event-hours (0.07%) show an apparent arbitrage, all of ≤2¢.
  - Those are explained by hourly candle closes not being simultaneous across markets. Nothing is tradeable.
- **Obscure vs popular cities.**
  - Obscure cities (Louisville, Trenton, San Diego) are **just as well forecast by the market** (implied MAE 0.85–1.23 °F).
  - They are only more expensive to trade: spreads of 4–8¢ against 1–2¢, and a higher overround.
  - Their liquidity is small: about $1.2k–2.4k traded per day, against $15k–61k per day for NYC, LAX, MIA and CHI.
- **Monthly profit estimate: $0 for every capital level.** No strategy is suitable even for paper trading. The one open idea is passive market making in obscure ladders. It is untested, and adverse selection from well-informed takers looks likely. It is listed as "requires additional data".

## Questions investigated
1. **Settlement rules (exact).** Read from `rules_primary` / `rules_secondary` for all 98,508 settled markets in 39 series.
2. **H1.** Does a calibrated forecast, built without look-ahead, beat the quotes at fixed decision times?
   - EVE = 20:00 local standard time (LST) on D-1.
   - MORN = 09:00 LST on D.
3. **H2.** Do quotes lag public ASOS/METAR observations that settle part of the ladder?
4. **H3.** Are bracket ladders incoherent (sum of asks below 1, or sum of bids above 1)?
5. **Liquidity, depth and competition**, popular vs obscure cities. Also, does a naive price-bucket (favorite–longshot) rule work?

## Key platform facts (verified 2026-12-05)
- **Settlement source changed on 2026-08-15.**
  - Before: "NWS Climatological Report (Daily)" (CLI) for the named station. Earlier still: "Daily Climate Report", from 2022-03; "Central Park" with no source named, in 2021.
  - Since 2026-08-15: *"maximum temperature recorded at New York City (CLINYC) … according to The Weather Company"* (weather.com/kalshi).
  - Preliminary Weather Company readings "may be subject to rounding and conversion differences". On a material error, expiration may be held until a corrected publication, or the market resolves to "last fair price".
  - Source: Kalshi `GET /markets`, `rules_primary` / `rules_secondary`, and `GET /series/KXHIGHNY` (`settlement_sources`).
  - Empirically, Kalshi's `expiration_value` equals the IEM-archived NWS CLI value in **all but 13 of about 14,000 events** (2024–2026), including after the switch.
- **Ladder structure.** Each daily event has 6 markets: "less than X" (CLI ≤ X−1), four 2 °F "between a–b" brackets (inclusive), and "greater than Y" (CLI ≥ Y+1). Values are whole °F.
- **Trading window.** Markets open about 10:00 ET on D-1. Last trading time is 11:59 PM local time on D. Expiration is the first 7 or 8 AM ET after the data release.
- **Eligibility.** Series rules bar "persons employed by any of the Source Agencies" and holders of material non-public information. For state and age restrictions, see team 01.
- **Fees.**
  - Series `fee_type = "quadratic"`, `fee_multiplier = 1`. The taker fee is 0.07·C·p·(1−p), and makers pay nothing on these series. Sources: `GET /series`, and team 01's `FEES.md`, which cites the Kalshi CFTC filing of 2026-10-14.
  - Direct-member fees round to $0.0001 (docs.kalshi.com/getting_started/fee_rounding).
  - We use a per-contract fee of ceil₀.₀₀₀₁(0.07·p(1−p)). This is consistent with `pm.fees_verified`.

## Data (provenance, coverage, limitations)

All raw data is under `ROOT/data/raw/04_weather/` (33 MB).

- **`markets.parquet`.** 98,508 settled markets from 39 US daily-temperature series (20 high, 19 low), both API tiers. The full history goes back to 2021-08 for KXHIGHNY.
- **`candles60/*.parquet`.** 60-minute candles with yes_bid and yes_ask OHLC and volume.
  - Coverage: all 20 high series for the live tier (events Oct 5 to Dec 4, 2026, about 61 each), plus KXLOWTNYC (partial).
  - Source: one `/series/{s}/events/{e}/candlesticks` request per event.
  - **Limitation: no historical-tier (before 2026-10-05) prices.**
    - The event and batch endpoints return nothing for archived markets. The per-market `/historical/markets/{t}/candlesticks` endpoint needs 6 requests per event.
    - The shared Kalshi budget was saturated, with 429s and roughly 0.1–0.5 requests per second for us. The about 15k requests needed for one year across 7 cities were not feasible.
    - So the market backtest covers 61 days, about 1,200 city-days, and about 14k market snapshots.
- **`h2_minute.parquet`.** 1-minute candles around 119 sampled H2 signals.
- **`cli.parquet`.** NWS CLI daily high and low (2024-01-01 to 2026-12-04, 20 stations) from the IEM `json/cli.py` service.
- **Forecasts from Open-Meteo, without look-ahead.**
  - **`fc_*.parquet`, Previous Runs API.** `temperature_2m_previous_day1/2` from GFS, ECMWF IFS 0.25° and NBM CONUS, 2024-01 to 2026-12. The docs say the value was "predicted 24 h / 48 h before valid time". The archive starts in January 2024; NBM starts in October 2024 with about 27% gaps.
    - *Verification* (`04_verify_previous_runs.py`, `verify_previous_runs.csv`): we compared these values with individual runs from the Single-Runs API.
    - For GFS day1, every value matches a run initialized at least 24 h before valid time.
    - NBM and ECMWF matches are ambiguous: identical 0.1 °C values recur across runs, and only every third hourly run is archived.
    - We therefore used conservative decision times. Only hours whose initialization plus 8 h of latency fall before the decision time are used.
  - **HRRR in the Previous Runs API returned values identical to GFS.** That looks like a data bug or silent fallback, so HRRR was discarded.
  - **`single_runs_nbm.parquet`, Single-Runs API.** The exact archived NBM runs, available since 2026-04-02 every 3 h. For each day D from 2026-09-01 to 2026-12-04:
    - The 21Z run of D-1, used for the EVE decision. It is published about 1–1.5 h after initialization, before the earliest EVE decision at 01Z.
    - The 12Z run of D, used for the MORN decision.
    - 2 of the 190 requests failed.
- **`asos_obs*.parquet`.** IEM `asos.py` routine and special METARs, 2026-08-28 to 2026-12-05.
  - The 5-minute HF-METAR rows carry no temperature in IEM.
  - The CLI high is at least the max of the whole-°F METAR temperatures over the LST day in 99.6% of station-days. The exceptions were 5 of 1,230; one was −6 °F at SDF.
- **`orderbooks/*.jsonl`.** Full order-book snapshots of all 468 open temperature markets from `06_orderbook_collector.py`, which uses the multi-orderbook endpoint with 100 tickers per call. Only a few overnight snapshots were collected, so depth figures are indicative only.
- **Open-Meteo licensing.** The free API is non-commercial only (open-meteo.com/en/terms). For live use, use NOAA NBM GRIB files instead (free, on NOMADS or AWS).

## Methods
- **Truth.** We use Kalshi's `result` for P&L, and the CLI value (from IEM) for forecast scoring.
- **H1, version 1 (`08_model.py`, `09_backtest_h1.py`).**
  - Per city, a walk-forward linear regression on GFS, ECMWF and NBM daily max (or min), refit monthly on a trailing 730 days.
  - The predictive distribution comes from empirical residuals within ±60 days of the target day-of-year, smoothed with a Gaussian kernel (bandwidth 0.6 °F).
  - Probability of a CLI value k: P(k−0.5 ≤ T < k+0.5).
  - Diagnostics for 2025–2026: MAE 2.22 °F at EVE and 1.87 °F at MORN; PIT is close to uniform with a slight warm bias.
- **H1, version 2 (`15_h1_fresh.py`), with the freshest data available at decision time.**
  - EVE forecast: the max of NBM run 21Z D-1 over all LST hours of D.
  - MORN forecast: the larger of (the max of NBM run 12Z D over hours 9–23 LST) and (the METAR max between 00:00 and 08:59 LST).
  - Bias correction: a shrunk per-city bias over a trailing 45 days. The residual distribution pools all cities over a trailing 60 days, using only truth available before D-1.
- **Executable quotes.** We use the candle ending exactly at the decision time, taking the worse of its close and the next candle's open. YES is bought at the ask; NO at 1 − bid. One contract per signal; the per-contract fee is included.
- **Trade rule.** Trade if (model probability − price − fee) > θ, for θ ∈ {0, .03, .05, .10, .15, .20}.
- **Split.** Validation is events before 2026-11-05; the test is events from 2026-11-05 to 12-04. The test was not used to choose anything.
- **Number of variants tried.**
  - H1: 2 models × 2 decision times × 6 thresholds × 2 sides.
  - 19 price buckets × 2 decision times × 2 sides for the naive rules.
  - H2: 2 margins × 2 sides × 3 minimum edges.
- **Further H1 checks.**
  - Market-implied forecast (`17_market_implied.py`): the normalized ladder mids give a market mean.
  - We regressed the outcome on market logit and model logit: fitted on validation, then applied to test.
- **H2 (`11_h2_obs_lag.py`, `12_h2_minute.py`).**
  - The running daily max (or min) is computed from whole-°F METAR values over the LST day.
  - A market is "dead" (certain NO) once its YES range lies entirely below the running max minus a margin of 0 or 1 °F. "Greater than" markets that are already met count as certain YES.
  - Quote timing: the first top-of-hour at least 3 minutes after the observation, so about 7–9 minutes after a :51/:53 METAR.
  - Drill-down: 1-minute bids from 90 minutes before to 30 minutes after the observation, for a seeded random sample of 120 signals where the bid was ≥5¢ in the hour before.
- **H3 (`13_h3_ladder.py`).** At every hourly close we sum asks and bids over the 6 legs, including fees per leg.

## Results

### H1: model vs market (20 high series)

**Version 1, previous-runs models.**
- Brier score of the market mid against the model: EVE 0.111 vs 0.151; MORN 0.123 vs 0.171.
- Every θ, split and side loses (see `h1_results.csv`).

**Version 2, freshest NBM** (`h1_fresh_results.csv`):

| decision | split | θ | n | mean P&L per contract | 95% CI | win rate |
|---|---|---|---|---|---|---|
| EVE | val | 0.05 | 2066 | −4.6¢ | (−6.0, −3.1) | 0.24 |
| EVE | test | 0.05 | 1978 | −2.4¢ | (−3.9, −0.9) | 0.24 |
| MORN | val | 0.05 | 2128 | −3.8¢ | (−5.1, −2.5) | 0.21 |
| MORN | test | 0.05 | 1905 | −3.4¢ | (−4.8, −1.9) | 0.20 |
| EVE / MORN | test | 0.20 | 660 / 700 | −2.8¢ / −2.6¢ | upper bound of CI ≈ 0 | |

- No θ is positive in any split. 0 of 20 series are positive in validation; 4 are positive in test, which is noise.
- **Market vs model skill, same events:**

  | decision | events | market MAE | model MAE | market log-score | model log-score |
  |---|---|---|---|---|---|
  | EVE | 1,019 | 1.15 °F | 1.86 °F | −1.04 | −1.53 |
  | MORN | 1,087 | 0.98 °F | 1.68 °F | −0.90 | −1.44 |

  The market is sharper in **every city**.
- **Combining model and market.** In a logistic regression fitted on validation, the coefficient on market logit is 1.29 (EVE) and 1.18 (MORN). The coefficient on model logit is −0.27 ± 0.08 and −0.24 ± 0.07. Test Brier: market alone 0.1134, combined 0.1143. The model adds nothing.
- **Naive calibration rules.** The market is well calibrated.
  - Buying cheap YES (mid ≤ 0.05) loses about 1.5¢ per contract.
  - "Buy favorites, mid ≥ 0.5, at EVE" made +4.9¢ in validation (n=365, CI 0.1–9.6) but **−0.8¢ in test** (n=376). It did not replicate.
- **Lows** (KXLOWTNYC only). Too little data, and it is also negative.

### H2: observation lag
- 2,356 dead-NO signals in highs and 108 in lows. At the hourly quote about 8 minutes later, **4 of 2,356** still had a positive bid, each at 1¢.
- 1-minute drill-down (119 signals with a bid ≥5¢ in the prior hour):

  | time vs METAR valid time | −30 min | −10 min | −1 min | +1 min | +2 min | +3 min |
  |---|---|---|---|---|---|---|
  | mean bid | 17.2¢ | 10.4¢ | 5.7¢ | 3.9¢ | 1.9¢ | 0 |
  | share of signals with bid ≥ 2¢ | 72% | 47% | 29% | 20% | 11% | 0% |

- 74% of bids collapsed (fell below 2¢) before the observation's valid time, so competitors have faster or higher-frequency data.
- Disseminating a METAR takes about 1–3 minutes. Any residual is therefore a seconds-scale race that a retail setup polling NWS would lose.
- Settlement tail risk: the CLI high was below the METAR max on 0.4% of station-days, which could cost up to $1 per contract.

### H3: ladder coherence
33,482 event-hours. The sum of asks has a median of 1.07 (IQR 1.05–1.09); the sum of bids has a median of 0.96 (IQR 0.93–0.99). By series, the median sum of asks is 1.05–1.08 for liquid cities and 1.14 (SAN), 1.17 (SDF), 1.17 (TTN) for obscure ones. Only 25 event-hours show an apparent edge, the largest +2.0¢, and these are artefacts of comparing closes that are not simultaneous. No arbitrage exists.

## Costs and capacity
- **Traded notional per day, Oct–Dec 2026:**
  - LAX $61k, NYC $54k, MIA $28k, CHI $21k, SFO $17k, AUS $15k, DEN, PHL, PHX and DAL about $10–13k.
  - SEA, BOS, HOU, MSP and DC about $7–10k; SAT and MSY about $5k.
  - SDF $2.4k, SAN $2.1k, TTN $1.2k.
- **Depth at the touch** (few snapshots, overnight): median $2–15 per market. Within 5¢ of the touch: $10–240. The low-temperature series are thinner: $0.5–3.6 at the touch, with spreads of 5–13¢.
- **Capacity.** Even a genuine edge would likely be capped at roughly $50–300 per day of fills across all cities. Since the edge is negative, capacity is moot.
- **Running costs** would be $0, using NOAA NBM plus the public Kalshi API. Open-Meteo would need a paid plan for commercial use.

## Risks and failure modes
- **Short sample.** 61 days, all in autumn. However, the gap between model and market is large (MAE 1.86 vs 1.15 °F) and consistent across all 20 cities and both splits. It is unlikely to flip in other seasons.
- **Better models exist than ours**, for example station MOS, ensembles, or the Weather Company's own forecast. Matching the market would require forecast skill of about 1 °F MAE the day before, which is at or beyond the state of the art for station highs. The market seems to aggregate professional-level information.
- **Settlement-source change.** Since August 2026 the source is The Weather Company. "Last fair price" resolutions and revisions add idiosyncratic risk.

## What would change the verdict
- A forecast source with a day-ahead MAE for the station CLI max well below 1.1 °F, demonstrated out of sample.
- A latency setup (direct 1-minute or 5-minute ASOS feeds and a co-located bot) that wins the sub-minute race of H2. This is not appropriate for the stated retail constraints.
- Evidence that passive quoting in obscure or low-temperature ladders (spreads 5–13¢, no maker fee) earns the spread net of adverse selection.

## Recommended next step
Do not pilot any weather strategy. If the coordinator wants to pursue W4 (maker), hand it to team 08 together with:
1. `06_orderbook_collector.py` running every 5–10 minutes for 4+ weeks on the obscure and low-temperature series.
2. Trade prints for the same series.
3. A conservative queue-position simulation, with markouts at 5, 30 and 120 minutes and at settlement.

## Bugs and notes for `pm/` and the other teams
- `pm/fees.py` still uses ceil-to-cent per order, which is out of date. We used $0.0001 rounding.
- `pm.kalshi.batch_candlesticks` returns `{}` for historical-tier tickers, and event candlesticks return empty lists for archived events. Historical prices need one request per market. Field names differ between tiers; `02_fetch_candles.py` handles both.
- The Open-Meteo Previous Runs API returned HRRR values identical to GFS.
- Kalshi 429s and the shared limiter cut our throughput to about 0.1–0.5 requests per second. My background fetchers also died without warning once.

## Reproduce
Run from the project root (ROOT), in order:
```
python research/04_weather/scripts/01_fetch_markets.py
python research/04_weather/scripts/02_fetch_candles.py <SERIES,...> 2026-10-05
python research/04_weather/scripts/03_fetch_truth_forecasts.py
python research/04_weather/scripts/04_verify_previous_runs.py
python research/04_weather/scripts/07_fetch_asos.py
python research/04_weather/scripts/07_fetch_asos.py 2026-08-28 2026-10-04 _sep
python research/04_weather/scripts/10_fetch_single_runs.py 2026-09-01 2026-12-04
python research/04_weather/scripts/05_build_features.py
cd research/04_weather/scripts
python 08_model.py; python 09_backtest_h1.py; python 15_h1_fresh.py; python 16_calibration.py
python 17_market_implied.py; python 11_h2_obs_lag.py 3; python 12_h2_minute.py 120
python 13_h3_ladder.py; python 14_depth.py; python 18_volume.py
```
`06_orderbook_collector.py [interval_s] [hours]` is the prospective depth collector. Everything immutable is cached via `pm.http`.

## Files
- `research/04_weather/strategies.json` — 6 strategies: W1a, W1b (model vs market), W1c (favorites rule), W2 (observation lag), W3 (ladder arbitrage): Rejected. W4 (maker in obscure ladders): Requires additional data.
- `research/04_weather/scripts/` — 18 numbered scripts plus `common.py`, `stations.py` and `progress.py`.
- `research/04_weather/` — results: `out_*.txt`, `h1_results.csv`, `h1_fresh_results.csv`, `market_implied_vs_model.csv`, `calibration_by_bucket.csv`, `h2_minute_summary.csv`, `volume_by_series.csv`, `depth_by_series.csv`, `verify_previous_runs.csv`.
- `data/raw/04_weather/` — the datasets (33 MB, not in git).
