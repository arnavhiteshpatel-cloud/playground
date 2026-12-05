# Team 06 — Sports event contracts & betting exchanges (as of 2026-12-05) — FINAL

*(Final report text produced by the Team 06 research agent and saved by the coordinator because the agent's
harness blocked the write. The earlier interim version is kept as `REPORT_interim.md`. Verdicts rest on
NFL + NHL; NBA/MLB/NCAA candles and combo-vs-legs were still downloading — see Addendum.)*

## 1. Summary verdict: NEGATIVE — no realizable recurring sports strategy for one US retail participant
| Question | Finding | Verdict |
|---|---|---|
| Q1 Kalshi game-winner calibration/biases | NFL (515 games) & NHL (724) well calibrated pre-game and in-play (logit slope 0.93–1.17, all within 1 SE of 1; Brier T−5m 0.219 NFL / 0.236 NHL; 1c spread). 176 variants tested: test-set 0/172 with CI > 0, 16 significantly negative | **Rejected** |
| Q2 Kalshi vs sportsbook | NFL (509): Kalshi T−5m vs ESPN-displayed no-vig close (DraftKings/ESPN BET) corr 0.997, MAD 1.1 pt, both Brier 0.219; value rule −0.9c/contract (CI −9.5..+9.0, n=78) | **Rejected** |
| Q3 Combos | YES buyers −22%/$ (13 days, day-clustered CI −50%..+34%); ≤2c combos −67%/$ (vol-weighted CI −94%..−14%) — earned by RFQ market makers, not capturable by retail | Theoretically interesting but unsupported |
| Q4 In-play latency | NFL scoring plays: Kalshi completes 50% of the move a median 8.3 s after ESPN's own play timestamp; live test: ESPN public scoreboard median 9.7 s *behind* Kalshi live data | **Rejected** |
| Q5 Exchanges & promos | Hedging sportsbook bonus bets on Kalshi converts median 55% of bonus (64% on ≥+200 underdogs) → ~$300–1,200 one-time, manual, 21+, legal states | Not a recurring strategy |

## 2. Questions investigated
Q1 calibration at T−24h, −6h, −1h, −15m, −5m and in-play (T+30…+120m); favourite/longshot, home, popular-team,
late-drift biases after fees out-of-sample. Q2 Kalshi vs sportsbook consensus. Q3 combo consistency/replication.
Q4 in-play lag vs public feeds. Q5 US exchanges/sportsbooks and legal matched-betting value.

## 3. Data (raw in `data/raw/06_sports/`)
- 36,978 settled Kalshi game-winner markets (NFL, NBA, MLB, NHL, NCAAF, NCAAMB), Apr 2025 → 4 Dec 2026.
- Start times from 32k Kalshi milestones; fallback expected_expiration − 3h (exactly 3.0h median in all six
  series); 18,416 two-team events.
- 1-min bid/ask candles, one team market per game, T−24h05m → T+150m (other team priced as NO at 1 − bid,
  conservative): NFL all 555; NHL 724 (all 424 recent + 300 sampled older). NBA/MLB/NCAA still downloading.
- ESPN odds (undocumented core API): open/close moneylines of the book ESPN displays (ESPN BET 2025 →
  DraftKings), matched 548/555 NFL and 1,831/1,838 NBA. Not sharp; close time not stated; unofficial
  endpoint; ESPN ToS not reviewed.
- ~84k settled combo markets (cross-category series: 13 sample days; multi-game series: 1 day, discontinued Aug 2026).
- NFL in-play: ESPN scoring plays with timestamps + Kalshi trades within ±240 s.
- Live feed log: ESPN scoreboard ~1 s polling vs Kalshi live data every 5 s, 2026-12-05.
- Order-book snapshots of open games (`scripts/collect_live.py`).

Data pitfalls (affect other teams): (1) batch `GET /markets/candlesticks` returns empty for markets settled before
the historical cutoff — use `/historical/markets/{t}/candlesticks` (1 market/request, ≤5,000 periods);
(2) historical-tier candles use `close`/`volume`/`open_interest` vs live-tier `close_dollars`/`volume_fp`/
`open_interest_fp` (now handled by `pm.kalshi.normalize_candle`); (3) Kalshi `game_stats` play timestamps are
unusable as historical event times (1,400–6,800 s before ESPN's); (4) `pm/fees.py` cent rounding overstates fees
for direct members ($0.0001 alignment, docs.kalshi.com/getting_started/fee_rounding.md).

Fees (verified via GET /series and /series/fee_changes): NBA/NHL/NFL games `quadratic_with_maker_fees` mult 1 →
taker 0.07·P(1−P), maker 0.0175·P(1−P) (NFL maker fees since 2026-01-01); MLB games multiplier 0.5 since
2026-08-07; combos `quadratic_with_combo_maker_fees` since 2026-08-20. (Fee-schedule PDF returned 429.)

## 4. Methods
- Signals use the 1-min candle ending ≤ decision − 60 s; execution at the worse of open/close of the next minute
  (fallback last close). Buy A at ask_A; buy B at 1 − bid_A. PnL/contract = outcome − cost − taker fee.
- Calibration: logistic regression of outcome on logit(mid), Brier, favourite win-rate gap; one obs per game; spread ≤ 10c.
- Strategy families: favourite/underdog in bands 0.5–0.65 / 0.65–0.8 / 0.8–0.95; home/away; momentum/reversal on
  T−24h→T−1h moves > 3/6/10 pts traded at T−1h and T−5m; fade the 5 highest-volume teams (train period);
  random-side baseline; 9 offsets per league.
- Chronological 60/20/20 split per series; a variant is a candidate only if its train bootstrap 95% CI > 0;
  test set evaluated once.
- Kalshi vs book: proportional vig removal vs Kalshi T−5m price.
- In-play: first trade after which all later trades have completed ≥50% (90%) of the move from median price
  [−180, −20] s to median [+90, +300] s around ESPN's play timestamp.
- Combos: realised return at last trade price, day-clustered bootstrap.
- Promo conversion: bonus $B at decimal odds D hedged with B(D−1) Kalshi contracts on the other side; locked
  profit B(D−1)(1 − Kalshi cost − fee).

## 5. Results
### 5.1 Calibration (`results/calibration.csv`)
| League | Offset | Games | Brier | Logit slope (SE) | Fav. mean price | Fav. win rate |
|---|---|---|---|---|---|---|
| NFL | T−24h | 489 | 0.218 | 0.95 (0.13) | 0.660 | 0.644 |
| NFL | T−5m | 515 | 0.219 | 0.94 (0.12) | 0.658 | 0.639 |
| NFL | T+60m | 511 | 0.187 | 0.92 (0.09) | 0.728 | 0.718 |
| NHL | T−24h | 475 | 0.239 | 1.01 (0.23) | 0.583 | 0.560 |
| NHL | T−5m | 723 | 0.236 | 1.14 (0.18) | 0.586 | 0.598 |
| NHL | T+60m | 718 | 0.205 | 0.97 (0.10) | 0.678 | 0.674 |
Median spread 1c at every offset; no favourite-longshot bias; deviation signs differ by league.

### 5.2 Strategy backtests (`results/strategies_bt.csv`) — pooled pre-game PnL per contract
| Strategy | NFL | NHL |
|---|---|---|
| Buy home | −5.7c | −5.1c |
| Buy away | +1.6c | +0.6c |
| Buy favourite | −4.1c | −2.0c |
| Buy underdog | −0.1c | −2.6c |
| Random side | −1.5c | −1.3c |
| Fade popular | +5.3c (n=264) | −11.6c (n=202) |
| Momentum | −4.3c (n=142) | +7.2c (n=226) |
| Reversal | 0.0c | −11.6c |
Four variants were train-significant and none survived: NHL momentum >6pt had 1 validation and 1 test trade
(untestable); NFL popular-fade lost 9.8c on test (CI −24c..+5c). Test set: 0/172 with CI > 0, 16 with CI < 0.
In-play favourite/underdog bands (62–452 games per cell) range −10c..+4c, none significantly positive.

### 5.3 Kalshi vs sportsbook (`results/kalshi_vs_book.csv`)
NFL 509 games: corr 0.997, MAD 1.1 pt, Brier 0.219 both. Value rule −0.9c/contract (CI −9.5..+9.0, n=78);
with a 1-pt threshold only 20 trades and the sign flips (train −2.6c, test +17c on 4 trades), and the rule
benefits from look-ahead (book close ≥ Kalshi decision time). Kalshi and US retail books are effectively one
market. A sharp reference (Pinnacle/Circa) needs a paid feed or API key (not obtained).

### 5.4 Combos (`results/combo_calib_by_series.csv`)
Cross-category (51,777 combos, 13 days): YES buyers −22%/$ (day-clustered CI −50%..+34%), volume-weighted −13%;
≤2c combos −67%/$ (vol-weighted CI −94%..−14%) across 47M contracts; >70c combos ≈ fair (+0.4%). Multi-game
series: one day (+2.5%), single cluster, no conclusion. Combo vs product-of-legs: pending (`combo_vs_legs.py`).
Sequential parlays can be replicated by rolling proceeds leg to leg; simultaneous-game combos are not a static
portfolio of legs (only approximate delta hedging). The longshot-parlay overpricing accrues to RFQ market makers;
quoting needs API automation, ≤3 s confirmation (docs.kalshi.com/getting_started/rfqs.md), a correlation model,
capital for correlated tail losses, and competing with professionals.

### 5.5 In-play latency (`results/inplay_lag_KXNFLGAME.csv`, `live_feed_compare.csv`)
NFL: 6 games, 56 scoring plays, 30 with ≥3c jumps; 93% moved in the scoring team's direction. Half-move time vs
ESPN play timestamp: p10 −21 s, p25 5.0 s, median 8.3 s, p75 12.9 s; 13% moved before ESPN's timestamp
(consistent with the timestamp marking the snap). Live test 2026-12-05 ~01:00–01:15 UTC, 21 NBA score changes:
ESPN scoreboard showed new scores a median 9.7 s after Kalshi live data (IQR 5.8–14.4 s); ESPN median 14.4 s
behind Kalshi's provider timestamp. Most of the move completes within ~10 s of the play — before any TV viewer or
ESPN poller can act. No retail latency edge.

### 5.6 Exchanges, sportsbooks, promotions (secondary sources, 2026-12-05 — verify on operator sites)
- Novig: CFTC-registered via Ludlow Exchange, live 2026-08-04; ~47 states (not AZ, MI, NV; CT & MO cease letters); 21+; no public trading API found.
- ProphetX: registered exchange/DCO since June 2026, real money; 48–49 states (not NV, possibly not MN); third
  parties describe trading/market-data/parlay-RFQ APIs for verified accounts (not verified on ProphetX docs).
- Sporttrade: closed its state-licensed exchange May/June 2026; CFTC application pending; no usable API.
- Kalshi: 18+ (a $2,500/month deposit cap for under-21s reported Oct 2026). Sports litigation: 2nd Cir. (NY, CT)
  and 6th Cir. (OH, TN) allow state enforcement; 3rd Cir. (NJ) sided with Kalshi; Nevada unsettled; 20+ suits pending.
- Sportsbooks: online in ~31 states + DC (not e.g. CA, TX, GA, AL, SC, UT, MN, OK, ID, HI, AK); 21+; ToS ban
  automation; accounts that hedge promos or win get limited/voided.
- Matched betting (509 NFL games): bonus-bet conversion hedged on Kalshi median 55% (p10–p90 47–68%); ≥+200
  underdogs (191 games) median 64% (IQR 60–69%); hedged qualifying cash bet costs ~6% of stake. Dec-2026 offers
  e.g. DraftKings "bet $5 get $200", FanDuel ~$200–250 bonus bets → 4–6 offers × $150–250 × ~60% ≈ $350–900;
  plausible $300–1,200 one-time for a 21+ resident of a legal state, ~5–10 hours. Not recurring (one sign-up bonus
  per person; reloads ~$10–50/month until limited); manual; taxable.

## 6. Costs & capacity
NBA/NFL books: 1c spread, hundreds–thousands of contracts at the touch; NHL ~2c, tens–100+. Capacity is not the
constraint; edge is. Taker fee at 0.50 = 1.75c (MLB 0.875c); spread + fee ≈ 2.75–3.5c > the 1–2 pt calibration gaps.

## 7. Risks & failure modes
With 100–700 games per cell only ±4–5c biases are detectable; a real 1–2c bias would be missed but is below trading
costs anyway. Fee regimes change (maker fees 2026; MLB halved Aug 2026). Legal access changes by state. Age:
18+ Kalshi; 21+ sportsbooks/Novig/ProphetX. Combo quoting: correlated tails, adverse selection, slow-confirm penalties.

## 8. What would change the verdict
A cheap sharp-odds feed showing Kalshi > 3c away with depth (forward collection; template `scripts/collect_live.py`);
proof that retail API users can quote combo RFQs plus a paper-traded quoting model with positive markouts; a stable
> 3c post-fee bias in NBA/MLB/NCAA data.

## 9. Recommended next step
Do not pilot any sports strategy. Optional: run `collect_live.py` every 10 min for a month and re-run the backtest when
the remaining leagues finish downloading. Matched betting is a manual one-off for an eligible user.

## 10. Reproduce
```
python research/06_sports/scripts/fetch_meta.py
python research/06_sports/scripts/build_events.py
python research/06_sports/scripts/fetch_candles.py <SERIES> [max_hist]   # resumable
python research/06_sports/scripts/fetch_espn.py 2000
python research/06_sports/scripts/fetch_combos.py 30 0
python research/06_sports/scripts/fetch_combos_live.py 12 2
python research/06_sports/scripts/fetch_combo_legs.py
python research/06_sports/scripts/fetch_inplay.py KXNFLGAME 20
python research/06_sports/scripts/live_latency.py 150
python research/06_sports/scripts/live_latency.py --trades
cd research/06_sports/analysis
python build_snapshots.py KXNFLGAME KXNHLGAME KXNBAGAME KXMLBGAME KXNCAAFGAME KXNCAAMBGAME
python calib_strats.py ; python kalshi_vs_book.py ; python promo_value.py
python combo_calib2.py ; python combo_vs_legs.py ; python inplay_lag.py KXNFLGAME ; python live_feed_compare.py
```

## Addendum: pending data
NBA (500-game sample), MLB (300), NCAAF (150), NCAAMB (150) candles and combo-leg candles were still downloading;
the live latency logger runs until ~03:27 UTC. Re-running the §10 analysis lines adds them; the verdict is expected
to stand.
