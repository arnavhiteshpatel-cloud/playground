# AUDIT B: "buy the near-certain side" tail rules (Team 07 Rotten Tomatoes, Team 02 15-min crypto)

Auditor: independent adversarial audit, 2026-12-05. Public data only, no accounts, no orders. Every Kalshi request went
through `pm.http.get_json` (shared rate limit); cached responses were reused wherever possible.
Scripts and logs are in this directory; derived data is in `data/raw/audit_B_tail_rules/`.

## Verdicts

| Claim | Verdict | One line |
|---|---|---|
| (1) Team 07, RT tail rule (KXRT, 24 h, ask ≥0.85 / bid ≤0.15) | **Weakened** | The published test (+3.5¢, n=102, 0 losses, CI +2.8 to +4.2) came from an **incomplete download**. On complete data the test is +2.5¢ with **1 loss**, and Team 07's own unchanged script now gives +2.4¢. A small premium is plausible, but under realistic fills (+1¢) and multiple-testing correction it is not statistically established. The realistic mean is about $64/month at $1k, with roughly 1 losing month in 5. |
| (2) Team 02, crypto 15-min YES favourite at mid 95–98¢ | **Weakened (fragile; most of the edge is execution)** | Reproduced exactly (+0.43¢, n=5,064). It also **replicated on fresh data Team 02 never used** (+0.87¢ [+0.13, +1.51], n=1,604). But the whole edge is about 4 ticks: it disappears with +0.5¢ of slippage and turns to −1.4¢ if you fill at the worst ask of the following minute. Touch depth outside BTC is 25–100 contracts. Under 28-cell correction it is not significant on the original sample. |

### Corrected monthly estimate (audit central case; mean $/month, with P(month ≥ $100) in brackets)

| Capital | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| RT tail rule (worse-of fill + 1¢, posterior loss rate) | $6 [0%] | $16 [0.3%] | $32 [15%] | $64 [47%] | $131 [67%] | $130–310 [65–75%], depth-limited |
| Crypto favourite rule (edge +0.25¢ ± 0.30, touch-capped, Team 02's full-bankroll sizing) | $221 [65%] | $547 [74%] | $793 [74%] | $882 [68%] | $1,030 [63%] | $1,383 [59%] |
| Crypto, same but null edge (0 ± 0.30) | $32 [42%] | $127 [52%] | $149 [52%] | −$45 [47%] | −$365 [44%] | −$1,097 [42%] |

- The 5–95% band of monthly outcomes is roughly ±4× the mean (RT) or ±10× the mean (crypto).
- Losing months: about 20% (RT) and 22–40% (crypto).
- P(cumulative loss ≥ capital within 12 months): about 7% (RT) and 36–52% (crypto at Team 02's sizing).
- The crypto rows are **conditional on an edge that the candle data cannot separate from 1–2 ticks of execution error**. Do not plan on them before live paper fills.

Context: Team 08 found that buying 0.90–0.98 favourites across all of Kalshi loses −0.97% per dollar. However, its calibration table shows the 0.95–0.98 bucket is the one tail where YES takers *gain*: price 0.970, realized 0.980, +0.79¢. That fits a small, real premium very close to 1, which ordinary execution costs can wipe out.

---

## Claim (1): Rotten Tomatoes tail rule (Team 07 §5.3, H6)

### 1a. Reproduction: the headline test number came from incomplete data
- Team 07's `rt_tail_oos.txt` (written 02:03:21Z) reports TEST n=102, 0 losses. But `alt_candles_hourly.parquet` was rewritten at 02:04:29Z, and `08b_rt_all.py` was still downloading at 02:11Z. Its log shows `ERR … gave up after 8 retries` lines.
- Re-running **Team 07's unmodified `13_rt_tail_oos.py`** on their current file gives **TEST n=111, 49 events, +2.39¢, event-CI [+0.12, +3.85], 1 loss**.
- I rebuilt full OHLC candles from the shared HTTP cache, with no new requests (`a01`): 1,518 of 1,562 settled KXRT markets. These are identical to Team 07's rows where they overlap: 141,839 rows, 0 bid/ask mismatches.

| H=24 h, fill at ask/bid close (Team 07 method) | n | films | weekends | mean ¢/ctr | 95% CI, film-clustered | 95% CI, weekend-clustered | losses |
|---|---|---|---|---|---|---|---|
| Train (Jan–Jun 2026; the cleaner OOS) | 100 | 39 | 21 | +2.25 | −0.98 … +4.48 | −0.97 … +4.40 | 2 |
| Test (Jul–Nov 2026) | 119 | 53 | 22 | +2.47 | +0.30 … +3.79 | +0.29 … +3.91 | 1 (KXRT-ONS-55, NO at 0.97, final score 56 vs strike 55) |
| Pooled | 219 | 92 | 43 | +2.37 | +0.58 … +3.76 | +0.54 … +3.75 | 3 |

- **Clustering.** 219 trades come from 92 films (2.4 strikes per film, max 7) over 43 weekends. Team 07's "102 independent trades" were about 43–53 films over about 22 weekends. Film- and weekend-clustered CIs are almost identical.
- **The test CI was never informative about risk.** With 0 losses in the sample, a bootstrap cannot generate a loss. The width of +2.8 to +4.2 reflected only how the premium varies across trades, not tail risk.

### 1b. Look-ahead and execution realism
- **No look-ahead found.** The decision quote is the last hourly candle ending at or before close − 24 h. 84% of those candles end exactly at the decision time; the maximum staleness is 5 h. The fill uses that candle's close, which is the live quote at the decision time.
- **Stress test, pooled n=219 (¢ per contract, film-clustered CI):**

| Fill | +0¢ | +1¢ slippage |
|---|---|---|
| Ask/bid close (Team 07) | +2.37 [+0.58, +3.76] | +1.47 [−0.32, +2.86] |
| Worse of close and next-hour open | +2.24 [+0.45, +3.64] | **+1.45 [−0.34, +2.84]** |
| Worst ask in the following hour | +1.48 [−0.28, +2.84] | +0.77 [−0.98, +2.12] |

- On the clean train period alone, worse-of fill plus 1¢ gives +1.29¢ [−1.96, +3.52].
- Fees are 0.07·p(1−p), rounded up to $0.0001; the series reports `fee_type` quadratic with multiplier 1 (checked 2026-12-05). At p≈0.96 the fee is about 0.27¢, so fees do not decide the outcome; the fill price does.

### 1c. Loss rate versus break-even
- Losses were 3 of 219 trades (1.4%) and 3 of 92 films.
  - All three, and all seven losses at 48 h, were strikes within **1 point** of the final Tomatometer: 61 vs 62, 61 vs 60, 56 vs 55, 45 vs 45/46, 17 vs 18, 62 vs 62.
  - 49 of 1,562 settled markets ended exactly at the strike, and "above X" resolved NO.
- **Break-even loss rate** at the average entry price:

| Fill | Average entry | Break-even loss rate |
|---|---|---|
| Close | 0.960 | 3.74% |
| Worse-of + 1¢ | 0.970 | 2.84% |
| Worst-of-hour + 1¢ | — | 2.14% |

- **EV at the close fill by true loss rate:** 1% → +2.74¢; 2% → +1.74¢; 3% → +0.74¢; **4% → −0.26¢**; 5% → −1.26¢.
  - With +1¢ slippage, EV turns negative at a loss rate of about 2.9%.
- **Plausible loss rate.**
  - Per-trade Jeffreys 95% CI: [0.39%, 3.61%].
  - Treating films as the unit (design effect 2.4), the posterior is Beta(1.76, 91.24): mean 1.9%, 90% interval [0.3%, 4.6%].
  - P(true loss rate > break-even) is **10%** at close fills and **21%** at realistic fills.
  - Exact test against the break-even rate at the film level: P(≤3 losses in 92 | p=BE) = 0.55. The data cannot reject break-even once clustering is respected.

### 1d. Selection and multiple testing
- Team 07 lists about 38 relevant variants (36 exploratory alt-data cuts plus 2 RT horizons). The first exploratory look overlapped the test period.
- One-sided p-values (film bootstrap; these are optimistic because the bootstrap cannot create unseen losses):

| Sample | Close fill | Bonferroni ×38 | Worse-of + 1¢ |
|---|---|---|---|
| Train (clean) | p=0.070 | — | p=0.17 |
| Test | p=0.016 | 0.60 | p=0.065 |
| Pooled | p=0.006 | **0.24** | p=0.050 |

- **Mitigating:** every one of 32 descriptive cells (H ∈ {6…72 h} × threshold ∈ {0.80…0.95}) is positive on pooled data, at +0.75 to +3.3¢. This points to a broad near-certainty premium rather than a lucky choice of 24 h and 0.85. The cells overlap heavily, though, and the 48 h test had 5 losses in 177 trades (+0.66¢). So the premium is probably real but small (≈ +1 to +2¢ after costs), and its sign is not established.

### 1e. Capacity, from the live book at 2026-12-05 02:17Z (`a06`; 142 open markets)
- Only one event is near its decision window: Violent Night 2, 61 h to close. Two strikes qualify:
  - VIO-40 YES ask 0.85: 15 contracts at the touch, 2,063 within +1¢, 6,710 at ≤0.97.
  - VIO-45 NO ask 0.95: 706 at the touch, 3,317 within +1¢, 4,367 at ≤0.97.
- 21 of 142 strikes have **no ask at all on the near-certain side**: sure strikes sit at 0.98–0.99 bids with nobody selling. Those cannot be taken.
- Historical proxy: in the 6 h before decision, qualifying strikes traded a median of 691 contracts (per film 2,367; interquartile range 447–5,100).
- Fillable size is therefore about 1–5k contracts per film at ≤ +1¢, i.e. **$1–5k per weekend at most**. Above about $2k, expect at least 1¢ of slippage.
- **Bug in Team 07's snapshot table:** `rt_depth_20261205T0131.parquet` reports 536k "premium" contracts for KXRT-VIO, while its own raw books give about 4–11k. Its premium column does not match the code that is supposed to produce it. Their "10⁴–10⁵ contracts 1–4 weeks out" figure should not be used.

### 1f. Money (`a05`; 4,000 simulated 12-month paths)
- **Method.**
  - Weekend-block bootstrap of the 43 empirical weekends, Poisson 4.15 qualifying weekends per month.
  - Capital recycles weekly (settlement is Monday at about 11:30 ET).
  - The loss rate is drawn per path from Beta(1.76, 91.24).
- **Audit central case:** worse-of fill + 1¢, depth cap of 2,000 contracts per strike.

| Capital | Mean $/mo | 5–95% of months | P(month ≥ $100) | P(losing month) | Median 12-month max DD | p90 max DD | P(cumulative loss ≥ capital in 12 mo) |
|---|---|---|---|---|---|---|---|
| $100 | 6 | −27 … +26 | 0.0% | 20% | $32 | $102 | 7% |
| $250 | 16 | −66 … +67 | 0.3% | 20% | $80 | $250 | 7% |
| $500 | 32 | −133 … +134 | 15% | 20% | $161 | $523 | 7% |
| $1k | 64 | −263 … +267 | 47% | 20% | $319 | $1,005 | 7% |
| $2k | 131 | −526 … +532 | 67% | 20% | $638 | $2,045 | 7% |
| $5k | 311 (127 with a 500-contract cap) | −1,262 … +1,289 | 75% (65%) | 21% (24%) | $1,605 | $4,653 | 6% |

- **Comparison scenarios:**
  - Team 07 as claimed (close fills, empirical outcomes, 500 cap): $9 / $23 / $45 / $90 / $139 / $246 per month for $100 / $250 / $500 / $1k / $2k / $5k.
  - Their "$30–150 on $1–2k" is the right *order* for the mean, but it ignores that about 1 month in 5 loses, and that a single loss costs about 30 wins.
  - Minimum capital for a *mean* of $100/month is about $1.5–2k. Even there, a given month reaches $100 only about 60–67% of the time.

### 1g. Rule and settlement risks (`rules_primary` / `rules_secondary`)
- Resolution is "above X" against the Tomatometer at 10:00 AM ET on the Monday after wide release. A score exactly at X resolves NO, and every observed loss was within 1 point of the strike.
- Every market has `can_close_early=True`. Settlement came 1.05–1.6 h after close (once 28 h).
- RT methodology or score revisions, late reviews over the weekend, and the 1-point integer grid make losses cluster on the strike nearest the score.
- RT's terms forbid automated monitoring, so the rule can only use Kalshi prices.

---

## Claim (2): crypto 15-min favourite rule (Team 02 §5.4, `c13_favorite_rule.py`)

### 2a. Reproduction and look-ahead
- I rebuilt the quote panel directly from Team 02's raw 1-minute candles, without their Binance-joined panel (`a04`). It reproduces them exactly: **n=5,064, +0.43¢ [+0.01, +0.83]** by day-cluster.
  - Per asset: BTC +0.23, ETH +0.85, SOL +0.28, XRP +0.17¢. The mirrored NO rule gives −0.21¢.
- No look-ahead: the decision uses the candle ending at the decision minute; the fill is the worse of that close and the next minute's open; one entry per market. Entries happen mostly in minutes 8–14.
- Clustering by 15-minute window across assets (BTC, ETH, SOL and XRP co-move) widens the CI to **[−0.06, +0.90]**.

### 2b. Execution stress (pooled, Team 02 sample)

| Extra cost | Mean ¢ | 95% CI |
|---|---|---|
| +0¢ | +0.43 | +0.01 … +0.83 |
| +0.1¢ (1 tick) | +0.34 | −0.09 … +0.74 |
| +0.2¢ | +0.24 | −0.18 … +0.65 |
| +0.5¢ | −0.04 | −0.46 … +0.37 |
| +1¢ | **−0.50** | −0.93 … −0.10 |
| Fill at worst ask in the following minute | **−1.44** | −1.87 … −1.04 |

- The median spread at entry is 0.1¢ (the tick near the tails). The edge is about 4 ticks, and break-even slippage is about 0.45¢.
- Average entry is 0.966. The break-even loss rate is 3.17% against an observed 2.74%.

### 2c. Selection
- Team 02 scanned about 28 bucket×side cells. One-sided p=0.024, so Bonferroni ×28 gives 0.67 (day-clustered z=2.05).
- It is asymmetric: YES +, NO −; SOL's NO side was even significantly positive at +0.98¢.

### 2d. Fresh out-of-sample data (never used by Team 02)
- SOL/XRP for 2026-10-05..31 (fetched by `a03`, live tier, batch endpoint), plus all four assets for 2026-12-04..05 (already on disk, beyond Team 02's panel):

| Sample | n | mean ¢ | 95% CI (day) | +0.5¢ slippage |
|---|---|---|---|---|
| SOL/XRP Oct 5–31 | 1,521 | **+0.81** | +0.06 … +1.49 | +0.34 [−0.41, +1.02] |
| All 4 assets, Dec 4–5 | 83 | +1.94 | (2 days) | +1.48 |
| All fresh | 1,604 | **+0.87** | +0.13 … +1.51 | +0.40 [−0.34, +1.05] |
| Everything (seen + fresh) | 6,668 | +0.54 | +0.14 … +0.89 | — |

- This is the strongest evidence *for* Team 02: the rule held on a month and assets it was not fitted on. Weekly means were positive in 7 of 10 weeks.
- It still sits inside 1–2 ticks of execution error.

### 2e. Fill realism from actual trade prints (`a08`)
- **Sample:** 400 random triggered markets (100 per asset, closing after 2026-10-06). For each, I pulled every public trade print in the 60 s after the decision; 4% of BTC windows were truncated at 5,000 prints.
- **Liftability:** 97.8% had a YES-taker print at or below our assumed fill. The median was 753 contracts at or below our price (BTC 10.9k, ETH 711, SOL 346, XRP 368). The candle ask was real and liftable.
- **Adverse selection is visible but not measurable here.** The 9 of 400 "not fillable" markets were all winners (+3.68¢). With 9 cases this cannot be quantified, and on this sample it costs only about 0.08¢.
- **What actual takers earned.** YES-taker prints at (0.95, 0.98] in the same windows (99,200 prints, 395 markets) made **+0.01¢ per market** [−1.77, +1.53]. Count-weighted it is +1.49¢, driven by a few large BTC prints.
- **Rule PnL on this sample:** −0.11¢ (n=400; standard error about 0.8¢).
- So real fills in this zone earned roughly zero, with wide error. That neither confirms nor refutes the +0.4–0.9¢ candle edge.

### 2f. Capacity (`a07`, `a07b`)
- Favourite-side ask depth when the favourite's mid is in (0.95, 0.98]: 66 snapshots over 20 markets (Team 02's 12-05 samples plus an audit poll).

| Asset | Median at touch (p25) | Within +0.2¢ |
|---|---|---|
| BTC | 1,067 (419) | ~2,540 |
| ETH | 87 (32) | ~605 |
| SOL | 101 (72) | ~550 |
| XRP | 34 (21) | ~555 |

- During the 30-minute audit poll the market was falling, so most in-zone books were NO favourites. The figures above rely on mirror-symmetric NO-favourite books and Team 02's samples.
- The money simulation used caps of 1,087 / 85 / 100 / 26 contracts at the touch, from the first 55 snapshots.

### 2g. Money (`a05`; daily-block bootstrap of 62 four-asset days; 4 concurrent positions at K/4 each, capped at touch depth)
- Turnover is high: about 105 entries a day, so even a fraction of a cent adds up to a lot of money **if** it is real.
- Sizing is Team 02's: the full bankroll at risk in every window. That makes ruin likely: one window in which all four favourites fail loses about 97% of the capital deployed.

| Scenario | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| Edge +0.43¢ as claimed, touch fills: mean $/mo | 363 | 865 | 1,255 | 1,496 | 1,972 | 3,084 |
| Audit central: edge +0.25¢ ± 0.30 at touch: mean $/mo | 221 | 547 | 793 | 882 | 1,030 | 1,383 |
| Audit central: P(month ≥ $100) | 65% | 74% | 74% | 68% | 63% | 59% |
| Audit central: P(losing month) | 25% | 22% | 24% | 30% | 36% | 40% |
| Audit central: P(cumulative loss ≥ capital within 12 months) | 45% | 38% | 36% | 43% | 49% | 52% |
| Audit central with deeper book (+0.2¢ cost): mean $/mo | 70 | 182 | 403 | 787 | 1,338 | 819 |
| Null edge (0 ± 0.30): mean $/mo | 32 | 127 | 149 | −45 | −365 | −1,097 |

- The central edge of +0.25¢ is the all-data +0.54¢ shrunk for selection and reduced by about 0.25¢ for retail latency (REST/websocket at 0.2–1 s near expiry, where Team 02's H3 showed makers see the true BRTI).
- The ±0.30¢ uncertainty is drawn once per 12-month path.
- Capacity outside BTC binds from about $500 upward, which is why the $ do not scale with capital.
- At 1/4 of Team 02's sizing, the $ means are about 1/4 and ruin is much rarer.
- The money conclusion depends entirely on whether +0.2–0.5¢ survives live fills. That can only be settled by prospective, fill-level paper trading. The candle backtest cannot settle it.

### 2h. Rule risks
- Resolution compares the 60-second average of CF Benchmarks RTI at close with the average at open, and the test is "at least". Ties resolve YES, which slightly favours this rule.
- Market makers see live BRTI; retail sees Binance or Coinbase proxies (Team 02: about 2% disagreement with settlement near the money).
- The fee is 0.2¢ at 0.97, about half the edge, so any fee change matters.
- All of the data comes from one regime (Oct–Dec 2026 crypto drawdown).

---

## What would change these verdicts
- **RT:** 25 or more new films (about 3–4 months) logged prospectively at the 24 h mark, with book depth, at least 500 fillable contracts per strike at ≤0.97, and a loss rate under about 2% per strike.
- **Crypto:** 4–6 weeks of live paper fills using real-time order-book snapshots at decision time. A fill counts only if the displayed ask is still there one latency later. The criterion is a mean of at least +0.3¢ net on 2,000 or more markets.

## Reproduce (from this directory)
`python a01_rt_candles_ohlc.py` (cache only) → `python a02_rt_audit.py` → `python a02b_rt_pvalues.py` → `python a03_crypto_fetch_fresh.py` → `python a04_crypto_audit.py` → `python a06_capacity.py` (live RT snapshot) → `python a07_crypto_book_poll.py 30 15` → `python a07b_crypto_depth_summary.py` → `python a08_crypto_fill_check.py 400` → `python a05_money_sim.py`.
Logs: `a02_rt_audit.txt`, `a02b_rt_pvalues.txt`, `a04_crypto_audit.txt`, `a05_money_sim.txt`, `a06_capacity.txt`, `a08_crypto_fill_check.txt`.
