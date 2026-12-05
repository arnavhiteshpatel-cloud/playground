# Team 08 report: Kalshi calibration, maker vs taker, market-making and liquidity incentives

Data window: 2026-01-01 to 2026-12-03. Report date: 2026-12-05. Public data only; no account was opened and no order was placed.
(Saved by the coordinator from the team's final hand-back; the harness blocked the team's own write.)

> **Coordinator note (2026-12-05).** §5.4's Polymarket US figures ("$2.73M in live-now pools", "about $31 per period
> on about $95 of capital") treat each market's `rewardPool` as its own pool. polymarket.us/rewards states the pool is
> "shared across the program's markets — never summed per market", so those figures overstate per-market rewards by
> roughly the number of markets in each program. See `research/09_pmus_lip/` for the corrected analysis.

**How to reproduce** (run from `ROOT/research/08_calibration_mm/`):
1. Collect data:
   `python collect_tape.py && python fetch_markets.py && python collect_candles.py && python sample_orderbooks.py && python poly_us_incentives.py`
2. Run the analyses:
   `python analyze_calibration.py > out/calibration_stdout.txt && python backtest_strategies.py > out/strategies_stdout.txt && python analyze_markouts.py > out/markouts_stdout.txt && python mm_feasibility.py > out/mm_feasibility_stdout.txt && python analyze_incentives.py > out/incentives_summary.txt && python analyze_polyus.py > out/polyus_stdout.txt`
3. Optional prospective LIP monitor: `python lip_monitor.py 150 300 24`

Raw data is in `ROOT/data/raw/08_calibration_mm/` (153 MB, not in git).

## 1. Summary verdict

- **Makers beat takers per print, in every 2026 quarter.**
  - Taker: −1.96c per contract net of fees [−2.29, −1.63], ROI −4.1%.
  - Maker: +0.80c [+0.49, +1.14], ROI +1.6%.
  - Weighted by contracts, the maker edge disappears: maker 0.00c [−0.77, +0.70], taker −0.93c [−1.62, −0.17].
  - Large prints are informed: on taker prints over 1,000 contracts, the maker gets −0.73c. The maker edge belongs to whoever fills small, uninformed flow first, i.e. front-of-queue incumbents.
- **Favorite-longshot bias is real but mild.** Takers paying 2–5c win 2.6% of the time on an average price of 3.5c; favorites above 95c are about fair.
  - No simple taker rule beats fees: 211 strategy×segment tests gave 0 Benjamini–Hochberg survivors.
  - All-period returns per $: favorites 0.90–0.98 −0.97%; NO on YES≤10c −0.58%; NO on YES≤5c −0.32%; buying longshots ≤10c −43%. **Rejected.**
- **Passive market-making for a small account is rejected.** Prints where the touch then moved through the price — which is when a back-of-queue order gets filled — mark −3.50c per contract to settlement.
  - A back-of-queue 100-lot loses about $1.08/day in Sports and $9.50/day in Crypto.
- **Kalshi LIP is the only positive-expectancy candidate.** Verdict: **suitable for prospective paper trading, low confidence**.
  - Pools total $161k/day. On static books, a resting 100-lot at the reference price earns a median 5.5% of capital per month gross.
  - The program **ends 2027-01-01**, and competition and jump risk are not modelled. Realistic earnings are tens of dollars a month, not the hundreds the static model shows.
- **Polymarket US LIP:** static estimate only; deferred to `research/09_pmus_lip`.

## 2. Questions investigated

- **Q1, calibration:** Is Kalshi calibrated by price, category, time to close and taker side? How large is the favorite-longshot bias? Does Bürgi–Deng–Whelan (2025) hold in 2026, and does it persist out of sample?
- **Q2, taker rules:** Do simple taker rules make money after fees and sub-cent ticks, under chronological splits and BH correction?
- **Q3, market-making:** Can a small passive market maker profit? Covers markouts at 1, 5 and 60 minutes and to settlement, a queue proxy, depth at the touch, and maker fees.
- **Q4, incentives:** What can $100–$5,000 earn from Kalshi LIP? Polymarket US is covered statically.

## 3. Data

- **Trade tape:** 4 uniform random timestamps per day. At each, the newest ≤1,000 prints in a 1-hour window from `/historical/trades` or `/markets/trades` (cutoff 2026-10-05).
  - 1,348 chunks: **1,218,504 prints**, 181,866 markets, 109,789 events.
  - Each print is weighted by 1/chunk duration, because trade intensity rose about 10× over 2026 (median chunk duration 48 s in January, 4 s in December).
  - Intensity-weighted contract shares: Sports 57%, Crypto 23%, Combos 16%, Commodities 1.8%.
- **Markets:** 184,399 from `/historical/markets` and `/markets?tickers=` (182,689 finalized). Combo (KXMVE) markets are a 15% hash sample.
- **1-minute candles:** batch `/markets/candlesticks`, live tier only. 198,195 prints have candles; 183,418 are valid non-combo prints.
- **Order books:** all incentive markets plus 1,500 random traded control markets. 3 snapshots on 2026-12-05, about 40 minutes apart; 25,337 market-snapshots.
- **Incentive programs:** 8,587 active, from `/incentive_programs`.
- **Series fees:** fee type and multiplier for 17,445 series, plus `/series/fee_changes`.
- **Polymarket US:** public gateway `/v1/incentives` and `/v1/markets/{slug}/book`. 28,882 programs and 245 books.

## 4. Methods

- **Fees.**
  - Taker fee: 0.07·P(1−P)·mult at $0.0001 precision (direct members).
  - Maker fee: 0.0175·P(1−P) on `quadratic_with_maker_fees` series; 0.035 on combo-maker series.
  - Maker net = −(taker gross) − maker fee.
  - Confidence intervals use an event-cluster bootstrap.
- **Strategy tests.**
  - One entry per event, at the first sampled print meeting the rule, at the actual price plus fee.
  - Splits: train Jan–Jun, valid Jul–Sep, test Oct–Dec. The test set was touched once.
  - 7 rules × (all non-combo + top 10 categories) × 4 time-to-close buckets, n≥30 → 211 tests.
  - Each test is a Poisson-binomial z-test of wins against the break-even probability p+fee, with BH at q=0.10 on train.
  - Sensitivity: a 1c worse fill. Drawdowns use a $10 stake per entry.
- **Markouts.**
  - s = +1 if the taker bought YES, otherwise −1.
  - Markout at horizon h: mo_h = s·(p − mid_{t+h}), using the 1-minute candle mid.
  - A print is "cleared" if the maker-side touch moved through the print price within 1 minute. Only cleared prints are assumed to fill a back-of-queue newcomer (conservative).
  - Fills per day ≈ min(100, vol24/2·100/(depth+100)) per side.
- **LIP simulator** (exact rules from the CFTC filing and help article 13823851):
  - Snapshots every second.
  - The reference price is the first level where cumulative size ≥ Target/5.
  - All bids are counted until the level that reaches the Target, and that whole level counts.
  - Score = size·0.5^(ticks below the reference price), normalised per side.
  - A snapshot counts only if both sides reach the Target. Minimum payout $1.
  - A hypothetical S-lot is inserted at the best bid or the reference price, using each market's tick structure.
  - Adverse-selection cost per fill = max(1c, category cleared markout).
  - Markets where quotes would sit at ≤3c are excluded (2,418 markets).
  - Conservative portfolio: quiet markets (vol24<100), reference-price quotes, 50% competition haircut, 5c adverse selection per fill.
- **Variants tried:** 211 strategy segments; 3 calibration weightings; LIP 5 sizes × 2 placements; Polymarket US 4 sizes.

## 5. Results

### 5.1 Calibration by taker price (intensity-weighted; taker and maker net in cents per contract)

| Price bucket | n prints | Average paid | Win rate [95% CI] | Taker net | Maker net |
|---|---|---|---|---|---|
| ≤0.02 | 48,269 | 0.0058 | 0.0037 [0.0008, 0.0086] | −0.25 | +0.20 |
| 0.02–0.05 | 42,326 | 0.0349 | 0.0261 [0.015, 0.039] | −1.12 | +0.84 |
| 0.05–0.10 | 65,902 | 0.0779 | 0.0759 [0.050, 0.102] | −0.69 | +0.13 |
| 0.10–0.20 | 109,364 | 0.153 | 0.141 | −2.06 | +1.08 |
| 0.20–0.30 | 107,949 | 0.255 | 0.219 [0.191, 0.249] | −4.84 | +3.42 |
| 0.70–0.80 | 92,828 | 0.754 | 0.802 [0.777, 0.828] | +3.55 | −4.91 |
| 0.90–0.95 | 54,949 | 0.929 | 0.908 [0.874, 0.935] | −2.57 | +2.08 |
| 0.95–0.98 | 43,690 | 0.970 | 0.980 [0.969, 0.989] | +0.79 | −1.01 |
| 0.98–1.00 | 35,761 | 0.9934 | 0.9949 [0.989, 0.998] | +0.10 | −0.15 |

- YES contracts at 2–5c are priced at 3.64c but resolve 2.21% of the time. Middle buckets carry ±3–4c CIs because of event clustering.
- **By taker print size** (taker / maker net): ≤10 contracts −1.99c / +0.81c; 10–100 −2.07c / +0.90c; 100–1,000 −1.59c / +0.54c; over 1,000 −0.03c / −0.73c [−2.11, +0.83].
- **Per-print by quarter** (taker / maker net): Q1 −2.27c / +0.94c [+0.33, +1.38]; Q2 −1.69c / +0.51c [−0.16, +1.17]; Q3 −2.15c / +1.04c [+0.52, +1.47]; Q4 −1.83c / +0.68c [+0.15, +1.28]. The result holds out of sample.
- **Maker net by category, per print:**
  - Mentions +4.99c [+3.16, +6.61]; Elections +4.89c [+2.08, +8.13]; Politics +3.94c [+1.19, +6.68].
  - Entertainment +2.26c; Commodities +1.42c; Combos +1.19c; Sports +0.93c [+0.43, +1.41].
  - Crypto +0.45c [−0.13, +0.98]; Climate −0.04c.
  - Taker ROI is −10% to −14% in Mentions, Elections and Politics.
- **Taker net by time to close:** <1h −0.88c; 1–6h −1.02c; 6–24h −1.99c [−3.10, −0.81]; 1–7d +1.15c (not significant).
- **Comparison with Bürgi, Deng & Whelan (2025)** (CEPR DP 20631, https://ideas.repec.org/p/cpr/ceprdp/20631.html):
  - Confirmed in direction per print, at a much smaller magnitude: taker ROI about −4%.
  - Not confirmed contract-weighted.
  - The favorite-longshot bias holds only in the low tail.

### 5.2 Taker strategies (one entry per event; return per $ with event-bootstrap CI; drawdown at $10 per entry)

- **Favorites 0.90–0.98.**
  - By split: train −1.04% [−1.53, −0.50] (n=9,296); valid −1.03% [−1.85, −0.25] (n=4,447); test −0.79% [−1.72, +0.14] (n=2,808).
  - All data: −0.97% [−1.36, −0.61] (n=16,507).
  - Win rate 93.8%. Average win +$0.56 against a loss of −$10. Profit factor 0.84.
  - With a 1c worse fill: −1.94%. Maximum drawdown $1,651. Profitable in 1 of 12 months.
- **NO when YES ≤10c.**
  - All data: −0.58% [−1.00, −0.16] (n=12,287); test −0.12% [−1.03, +0.76].
  - Win rate 95.0%; profit factor 0.88; 1c worse −1.52%; maximum drawdown $789.
- **NO when YES ≤5c.**
  - All data: −0.32% [−0.71, +0.03] (n=8,349); train −0.36%, valid −0.58%, test +0.29% [−0.45, +0.99] (not significant).
  - 1c worse −1.22%. Win rate 97.2%; average win +$0.26 against a loss of −$10.
- **Other rules (all data):**
  - YES favorites 0.90–0.98: −1.13% [−1.70, −0.56].
  - Favorites 0.80–0.90: −2.39% [−3.12, −1.69].
  - Favorites 0.98–1.00: −0.49% [−0.82, −0.18]; profit factor 0.65.
  - Buying longshots ≤10c: −43.1% [−48.0, −37.8].
- **Segment screen:** 211 tests, 0 BH survivors on train (`out/strategy_segments.csv`).
- **Payoff shape:** one loss erases 18–38 wins.

### 5.3 Market-making markouts (live tier, Oct–Dec 2026: 183,418 prints, 15,508 events)

- **All prints:**
  - Median spread 1c; half-spread +0.54c.
  - Markouts: 1 min +0.31c, 5 min +0.19c, 60 min +0.39c [−0.88, +1.47].
  - To settlement: +0.19c [−1.25, +1.34].
  - 44% of prints are cleared. Cleared prints mark **−3.50c** to settlement; non-cleared prints +3.12c.
- **Sports:** half-spread +1.07c; 60 min +0.85c; to settlement +0.16c [−1.98, +2.43]; cleared −2.03c, not cleared +1.54c.
- **Crypto:** half-spread −0.05c; 60 min −0.31c; cleared −4.75c, not cleared +5.22c.
- **Commodities:** cleared −4.90c.
- **Prints at taker price ≤10c:** 60 min −6.8c.
- **Back-of-queue 100-lot, per day** (from control books; Sports median spread 2c and depth 100, Crypto 3c and 288):
  - Sports −$1.08; Crypto −$9.50; Commodities −$1.97; Economics −$0.95.
  - Climate/Weather +$2.79 and Politics +$2.21, but these rest on 70 and 7 markets; the CIs include large losses.
- Maker fees average only 0.08c per contract.

### 5.4 Kalshi LIP

- **Rules** (CFTC rules10142633813, 2026-10-14; help article 13823851, updated 2026-11-04):
  - All 8,587 programs use Target 1000 and DF 0.5; periods are ≤7 days.
  - Market-maker-agreement holders and FCM-routed customers are excluded.
  - **Terminates 2027-01-01.** The Volume Incentive Program has ended. DLP requires a Market Maker Agreement.
- **Pools:** $161,212/day in total.
  - By category: Entertainment $40.7k, Financials $31.8k, Politics $20.2k, Economics $17.0k, Elections $14.8k, Science/Tech $10.2k, Crypto $8.6k, Sports $7.6k.
  - Median market pool about $14/day.
- **Current state:**
  - 80.8% of markets are valid now, holding $131k of $158k/day.
  - Median depth at best: Elections 78k, Crypto 21k, Entertainment 2k, Science/Tech 319.
  - Most incentivised markets had zero 24-hour volume.
  - Rank correlation across snapshots is 0.98 over 40 minutes. Persistence over days is not measured.
- **Simulated 100-lot at the reference price** (non-extreme markets), gross reward per month as % of capital: q25 0%, median 5.5%, q75 32.6%, q90 70.6%.
- **Conservative static portfolio** (monthly net): $100 → $242; $250 → $533; $500 → $838; $1,000 → $1,398; $2,000 → $2,108; $5,000 → $4,076.
  - The greedy version without the haircut gives $645/month at $100.
  - **These are upper bounds.** Returns of 70–290% a month cannot be an equilibrium: farmers will add size.
- **Planning figures** (10% of the conservative figures): about **$24, $84, $140 and $408 a month at $100, $500, $1k and $5k**. Capital for $100/month is roughly $650.
  - Lower anchor: median 5.5% × 50% ≈ 2.75%/month, i.e. about $27/month at $1k.
- **Polymarket US** (static; see coordinator note at top):
  - $2.73M in live-now pools; 73.9% of books are valid without our order.
  - A 100-lot gets a median 10.5% share, about $31 per period on about $95 of capital.
  - "Live" periods pay about $172 but carry severe adverse selection.
  - Deferred to team 09.

## 6. Costs and capacity

- Taker fees average about 1.1c per contract, more than the whole favorite-longshot bias. Maker fees apply on about 160 series.
- **LIP capacity:** our share is S/(S + existing qualifying depth). Marginal return falls from about 290%/month in the best 2 markets to about 70% across 73 markets (static).
- **Operating cost:** a VPS at about $5–20/month and 2–4 hours/week. Requoting through the API is required.

## 7. Risks and failure modes

- **LIP:**
  - It ends 2027-01-01.
  - Jump risk from news: Rotten Tomatoes, Hormuz and Trump-action markets can move 50c or more.
  - Shares get diluted as competitors add size.
  - Bona-fide quoting review is a risk; quotes at ≤3c were excluded.
  - FCM and market-maker-agreement accounts are excluded.
- **Taker rules:** a 1c slip makes every rule negative, and the payoff profile has catastrophic tails.
- **Sampling caveats:** 4 hourly chunks per day; markouts cover the live tier only; combos are a 15% sample.
- **Problems found in `pm/`:**
  - `pm/fees.py` rounds fees up to the cent; direct members actually pay at $0.0001 precision.
  - Under pandas 3, timestamps are `datetime64[us]`, so `astype('int64')/1e9` is off by a factor of 1,000. Use `(ts - pd.Timestamp(0, tz='UTC')).dt.total_seconds()`.

## 8. What would change the verdict

- **LIP:** the program is extended, and a run of `lip_monitor.py` for at least 2 weeks shows all of:
  - modelled shares persist at ≥50% of the static estimate;
  - fills stay below 5% of resting size per day;
  - no single jump costs more than a week of reward.

  If all hold, run a pilot with $250–$1k.
- **Taker rules:** a segment that survives BH on train and is positive on valid and test even with a 1c worse fill.
- **Market-making:** getting front-of-queue access (MMA/DLP).

## 9. Recommended next step

Run `python lip_monitor.py 150 300 168` for one week (public data only) and re-score the LIP assumptions. Do not deploy unless Kalshi extends LIP beyond 2027-01-01. Drop the taker rules and back-of-queue market-making.

## 10. Sources

All read 2026-12-04/05; copies are in `data/raw/08_calibration_mm/sources/`.
- cftc.gov/filings/orgrules/rules10142633813.pdf — Kalshi LIP, including the termination date.
- cftc.gov/filings/orgrules/rules10142633803.pdf — Kalshi DLP.
- cftc.gov/filings/orgrules/rules10142633445.pdf — Kalshi taker rebate (self-clearing members only).
- Kalshi help article 13823851.
- https://docs.kalshi.com/getting_started/fee_rounding and `research/01_platforms/FEES.md`.
- cftc.gov/filings/orgrules/rules11032642173.pdf (PMX-2026-70) and https://docs.polymarket.us/incentives/liquidity.
- Bürgi, Deng & Whelan, CEPR DP 20631.

## Files

- `strategies.json` (7 entries: K-FAV-TAKE, K-NO-LONGSHOT, K-SEG-BH, K-PASSIVE-MM rejected; K-LIP-FARM suitable for prospective paper trading, $24 / $84 / $140 / $408 a month at $100 / $500 / $1k / $5k, low confidence; K-LIP-EXTREME rejected; PMUS-LIP requires additional data).
- Scripts: `collect_tape.py`, `fetch_markets.py`, `collect_candles.py`, `sample_orderbooks.py`, `poly_us_incentives.py`, `common.py`, `analyze_calibration.py`, `backtest_strategies.py`, `analyze_markouts.py`, `mm_feasibility.py`, `analyze_incentives.py`, `analyze_polyus.py`, `lip_monitor.py`.
- Outputs in `out/`.
