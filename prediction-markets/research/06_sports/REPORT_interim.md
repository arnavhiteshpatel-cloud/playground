# Team 06 – Sports event contracts & betting exchanges (INTERIM; analysis incomplete)

## Summary verdict (provisional)
No sports strategy is supported for a retail account at this time. The calibration and bias backtests (Q1/Q2) are NOT finished: the candle downloads were still running when this report was written. Partial evidence:
- Combos (Q3): over a 13-day sample (n≈51.8k settled KXMVECROSSCATEGORY combos), YES buyers lost about 22% per $ at the last trade price. The 95% CI clustered by day is wide (-50% to +34%). Combos priced at 2c or less lost about 67% per $ (volume-weighted -78%, CI -94% to -14%). The losses go to RFQ market makers. A retail participant cannot capture this without running an RFQ quoting operation. On combo markets the confirm window is 3 s and the execute window is 1 s (docs.kalshi.com/getting_started/rfqs, 2026-12-05).
- In-play (Q4, 2 NFL games, 6 scoring plays with a price jump of at least 3c): half of the Kalshi price move was complete a median of about 9 s after ESPN's play wallclock (range 5–16 s). That beats any public-feed plus human-reaction path. Kalshi's game_stats `wall_clock`/`first_seen` values are unreliable for history: they sit 1,400–6,800 s before ESPN's play times, so they cannot be used for timing.
- Matched betting (Q5): legal in states with online sportsbooks (about 31 plus DC), 21+ only, manual, and one-time. Estimate below.

## Data (data/raw/06_sports)
markets.parquet (36,978 settled game-winner markets, 6 series), milestones.parquet (start times), events.parquet, candles/<series>/ (1-min, one ticker per event, window T-24h05m..T+150m; in progress), espn_odds.parquet (ESPN-displayed book open/close moneylines; NFL 548/555 matched; NBA in progress), combos.parquet + combos_live.parquet, combo_gw_* (in progress), inplay_*_KXNFLGAME.parquet, live/ (orderbook snapshots), live_latency_* (real-time ESPN vs Kalshi live-data logger, running).
Rate-limit findings:
- The Kalshi batch candlestick endpoint returns EMPTY for markets archived before the historical cutoff (2026-10-05). Those markets need one request each to /historical/markets/{t}/candlesticks, which allows at most 5,000 periods.
- pm/fees.py rounds fees per order to the cent. Per docs.kalshi.com/getting_started/fee_rounding, direct-member balances are now rounded to $0.0001, so the per-order cent rounding overstates fees.
- Fees verified against the live API: /series/fee_changes. KXNBAGAME, KXNFLGAME and KXNHLGAME are quadratic_with_maker_fees with multiplier 1 (taker 0.07·P(1−P), maker 0.0175·P(1−P)). KXMLBGAME has multiplier 0.5 from 2026-08-07. Combos are quadratic_with_combo_maker_fees.
- Observed depth (2026-12-05): NBA/NFL game markets have a 1c spread with hundreds to thousands of contracts at the touch. NHL is about 2c with smaller size.

## Q2 bookmaker odds
Free source: the unofficial ESPN core API (sports.core.api.espn.com .../odds). It gives the open and close moneyline from ESPN BET (2025) or DraftKings, not from a sharp book. It is undocumented and the ToS has not been reviewed, so use it only for low-rate personal research. The Odds API needs a key (not signed up). Pinnacle has no free public API. A prospective collector exists: scripts/collect_live.py.

## Q5 exchanges / sportsbooks
- Novig: CFTC DCM via Ludlow Exchange, live since Aug 2026, about 47 states, 21+. No public trading API was found.
- ProphetX: DCM+DCO approved June 2026, about 48–49 states. Third-party sources say it has trading, market-data and parlay-RFQ APIs for verified accounts; this was not checked against official docs.
- Sporttrade: exited US sportsbook operations May–June 2026 and has a DCM application pending. No API.
- Sportsbooks: automation is prohibited, and winning or bonus-hedging accounts get limited.
- Kalshi sports legality: contested in court (2nd and 6th Circuits allow NY/CT/OH/TN enforcement; NV is unsettled). Kalshi's minimum age is 18; sportsbooks are 21+.
- Bonus-bet conversion: hedging a bonus bet on a +200 to +400 underdog with a Kalshi NO/YES position converts about 65–75% in theory: (D−1)(1−c−fee). The data-based estimate is in analysis/promo_value.py; it was not yet run.
- One-time value: about $500–1,500 for a resident of a state with many books (assumes roughly 4–8 books × $100–300 bonus × ~70%). This is not recurring. Reload promotions are small, and accounts get limited.

## Reproduce
scripts/fetch_meta.py → scripts/build_events.py → scripts/fetch_candles.py SERIES [n] → analysis/build_snapshots.py SERIES... → analysis/calib_strats.py; scripts/fetch_espn.py; scripts/fetch_combos.py, fetch_combos_live.py → analysis/combo_calib2.py; scripts/fetch_inplay.py KXNFLGAME 20 → analysis/inplay_lag.py KXNFLGAME; scripts/live_latency.py MIN then --trades; analysis/promo_value.py.

## Next step
Finish the candle downloads, then run build_snapshots and calib_strats (pre-registered: favorite/longshot bands, home/away, momentum/reversal, popular-team fade; 60/20/20 chronological split; test set used once). Then run promo_value, the live_latency trade join, and combo-vs-leg-product pricing (combo_gw_*).

## UPDATE 2 (2026-12-05 ~01:05 UTC): first results from the live-tier data
Bug found and fixed: candles from Kalshi's historical tier use the keys `close`, `volume` and `open_interest`. The live tier uses `close_dollars`, `volume_fp` and `open_interest_fp`. My parser read only the live-tier keys, so every historical candle was stored as NaN. The fixed parser is `scripts/fetch_candles.py::g`, and the historical re-download is running. The docstrings in `pm/kalshi.py` describe only the live-tier fields.

**Q1 calibration (results/calibration.csv).** Only events that settled after 2026-10-05 have usable data so far: NFL n=117 and NHL n=424.
- Pre-game logit calibration slope is 1.11–1.16 for NFL (SE about 0.27) and 1.09–1.30 for NHL (SE about 0.24). Both are consistent with 1, i.e. well calibrated, with a weak hint that favourites are slightly underpriced (by 1.5–4 points).
- Brier score at T-5min is 0.202 for NFL and 0.232 for NHL, against 0.25 for a coin flip.
- The median spread is 1c.

**Q1 strategies (results/strategies_bt.csv).** 176 variants were evaluated on the train split, after fees, using executable prices.
- Pooled across pre-game offsets, the average P&L per contract was: buy favourite +1.8c, buy away +2.2c, buy home −6.4c, buy underdog −5.6c, random side −3.6c, fade popular teams −4.6c.
- Momentum (+28c) and reversal (−32c) are each based on only 124 trade-variant observations. Their individual cells have n ≤ 53, and every 95% CI includes 0.
- Only 2 variants were significant on train, and neither held up on the test split (test CIs include 0; one had a negative mean).
- Conclusion: no edge on current data. NBA, MLB, NCAA and the historical NFL/NHL events are still pending.

**Q4 in-play.** 6 NFL games, 30 scoring plays with a price jump of at least 3c; the direction of the move matched the scoring team 93% of the time.
- 50% of the Kalshi price move happened a median of 8.3 s after ESPN's play wallclock (interquartile range 5.0–12.9 s). In 13% of plays it happened before the wallclock.
- Live test (NBA, 01:04 UTC): Kalshi's live-data feed showed a score about 15 s before ESPN's public scoreboard JSON did.
- So the public ESPN feed is slower than both the market and Kalshi's own feed. Verdict: Rejected.

**Q5 bonus conversion, measured on real prices.** 117 NFL games, using the ESPN-displayed book close and Kalshi's executable T-5min price with fees.
- Converting a bonus bet on the best side of each game kept a median of 56% of the bonus (10th–90th percentile: 48–70%).
- For underdogs at +200 or longer (n=47), the median was 64% (interquartile range 60–70%).
- Hedging a qualifying cash bet costs about 5.7% of the stake.
