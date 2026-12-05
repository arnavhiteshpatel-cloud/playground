# Team 03 — Cross-platform arbitrage (Kalshi ↔ Polymarket US) and short-duration crypto Up/Down

All data was collected on 2026-12-05 (UTC) from public, unauthenticated endpoints. No accounts were opened and no orders were placed. Every venue fact was checked against a primary source on 2026-12-05 (§10).
(Saved by the coordinator from the team's final hand-back; the harness blocked the team's own write.)

## 1. Summary verdict

**Riskless cross-venue arbitrage between Kalshi and Polymarket US (PM-US) is not a dependable $100/month strategy for one retail person. One niche (15-minute crypto Up/Down) is unresolved and needs a prospective paper test with accounts.**

**Matched pairs and what they showed.** I matched 1,905–1,970 Kalshi ↔ PM-US pairs with verified settlement rules. Over 7 sweeps in about 1.2 hours (26,282 pair-direction observations):
- **Pre-game sports moneylines** (910 pairs, 12,452 observations): **0** net-positive observations under any fee regime.
- **CPI ladders** (37 pairs): **0**.
- **Crypto range ladders** (615 pairs): **0**.
- **Crypto above/below ladders** (765 pairs): positive in only 0.07–0.23% of observations. The median executable size was **0.1 contracts** and the median net was $0.001.
- **Fed decision**: three long-dated gaps (March and April 2027 meetings) lasted through all 7 sweeps. They were worth $0.06–0.81 net each on 8–95 contracts, with 100–145 days of lock-up. That is about 2%/yr, below Kalshi's 3.5% APY on idle balances. **Rejected.**

**PredictIt ↔ Kalshi (2028 elections).** The best box was 4.0¢ gross and 3.1¢ net after PredictIt's 10% profit fee. Over 2.93 years that is **1.1%/yr**. **Rejected.**

**Polymarket international.**
- US persons are **close-only** there (docs.polymarket.com geoblock table; our IP returned `{"blocked":true,"country":"US"}`).
- Its 15-minute Up/Down markets settle on the **Chainlink BTC/USD 60-s TWAP stream**, not CF Benchmarks BRTI.
- Over 1,324 windows, its outcomes disagreed with Kalshi in **0.91% of BTC windows and 0.83% of ETH windows**. Every disagreement came in a near-flat window (BTC move ≤ $7.49).
- **It is a signal source only.**

**Kalshi and PM-US 15-minute contracts are the same contract.** Kalshi KX{BTC,ETH}15M and PM-US `cpc-*-updown-15m` both use the CF Benchmarks RTI 60-s average, the same window, and tie → Up. Over 1,320 windows the open and close index values were **identical to the cent in 100% of cases, with 0 outcome disagreements**.

**The unresolved niche: the 15-minute Up/Down box.**
- **History (14 days, BTC and ETH, 1,293 windows each, top of book only, an upper bound):**
  - Mid-price band (10–90¢): a net-positive gap still present one minute later appeared in 0.14–0.16% of minute marks. That is about **0.6–0.7 windows per day per asset**, at a median of about 1–2¢ per contract (API fee regime).
  - Price tails (<10¢ or >90¢, mostly the last minutes): about 10–11% of minute marks, about 10–12 windows per day per asset, but only **0.34¢ per contract**. This is a tick-size artefact: Kalshi quotes in deci-cents there, while PM-US uses a 1¢ grid.
- **Live test on fresh books (0.74 hours, 88 fresh PM-US snapshots):**
  - Gaps that held on both Kalshi reads appeared in **6.8% of fresh snapshots with API promo fees, 4.5% with API list fees, and 2.3% with app fees (Θ = 0.11)**.
  - There were 4 such opportunities (API promo). The median was **$1.80 net on 134 contracts, about 1% of the capital used**; the mean was $3.27.
  - Only **17%** were still present on the next fresh snapshot (about 30 s later).
  - All 4 came in the first 20 minutes of a volatile period; there were none in the following 40 minutes. A per-day dollar figure can't be supported from this.

**Why it is not locked-in arbitrage:**
1. **Legging risk.** The two legs are independent taker orders on different venues, placed in the most volatile minutes. A missed second leg leaves a naked $0/$1 binary.
2. **No real-time public data.** PM-US REST order books are Cloudflare-cached for up to 30 s. Real-time books need the authenticated WebSocket, which needs an account.
3. **Capital drifts between venues.** Winnings land on whichever leg won. PM-US withdrawals go only to the original funding source and deposits take 3–4 business days to clear.
4. **Fees depend on a promotion.** The PM-US 70% API taker rebate ends **2026-12-31**.

**Verdict: "Requires additional data".** All other strategies in this area are **Rejected**.

## 2. Questions investigated

1. **Q1:** Do identical events show executable price gaps after fees on venues a US person can legally use?
   - Main comparison: Kalshi vs PM-US. Spot check: PredictIt.
   - IBKR ForecastEx, Crypto.com and Robinhood expose no public order-book data, so they were not evaluated.
   - Measured: frequency, size, duration, capital lock-up and legging risk.
2. **Q2:** Are "same-window" 15-minute crypto contracts really equivalent across Polymarket international, PM-US and Kalshi? What are Polymarket's current fees and rebates?
3. **Q3:** Is any gap locked-in arbitrage, or correlated speculation?
4. **Q4:** Can a US resident use Polymarket international? Does PM-US have a public API, and what does it list?

## 3. Data

All data is under `data/raw/03_cross_platform/` (49 MB, not in git).

| Dataset | Source | Coverage | Files |
|---|---|---|---|
| Matched pairs with rule texts | Kalshi `/markets` (24 series); PM-US gateway `/v1/markets` | 1,905–1,970 pairs per refresh | `pairs/pairs_*.json` |
| Broad book sweeps | Kalshi `/markets/orderbooks` (batch); PM-US `/v1/markets/{slug}/book` | 7 sweeps, 00:41–01:49 UTC; 26,282 rows | `snapshots/sweep_*.parquet`, `snapshots/v1_no_pm_age/`, raw books in `books/*.jsonl.gz` |
| Fast 15-min collector (BTC/ETH/SOL/XRP) | Same endpoints; Kalshi read twice around a fresh PM-US book | From 01:17 UTC | `fast15/fast15_*.parquet`; `fast15/v1_cached_books/` holds the first version, written before the cache problem was found |
| Settlement basis | Kalshi settled 15M markets (`result`, `floor_strike`, `expiration_value`); Gamma `/events`; PM-US `priceToBeat` / `settlementPrice` | 2026-11-21 → 12-04, 1,324 windows per asset | `basis/basis_{btc,eth}.parquet` |
| 1-minute history | Kalshi batch candles (yes_bid / yes_ask); PM-US `/v1/price-history` (longPrice = best Yes ask, shortPrice = 1 − best Yes bid) | 14 days, 1,293 windows, about 17.4k minute marks per asset | `hist15/hist15_{btc,eth}.parquet` |
| PredictIt ↔ Kalshi | `predictit.org/api/marketdata/all/` | 1 snapshot, 85 rows | `predictit/` |

**Limitations**

- **Short session.** About 1.2 hours of broad sweeps and 0.74 hours of the fast collector, on one evening. BTC was volatile that evening (it fell from about $50k to $45k).
- **The PM-US REST gateway is cached.**
  - It sits behind Cloudflare with `Cache-Control: public, max-age=30`; I confirmed `cf-cache-status: HIT` and Age headers up to 30 s. Any book can be up to 30 s stale.
  - `transactTime` is the time of the last book change, not the time the cache was filled.
  - So broad-sweep gaps in fast markets (in-play sports, 15-minute crypto) are unreliable. The fast collector only uses books whose `transactTime` is ≤ 2 s old, and ≤ 3 s old when Kalshi is read.
- **PM-US price-history timestamps.** Points are labelled with the **start** of their 1-minute bucket, while Kalshi candles are labelled with the end.
  - With the PM point shifted by −60 s, the median |Kalshi mid − PM mid| is 0.0085; unshifted it is 0.054.
  - An earlier misaligned run showed fake "gaps" in 80% of minutes. It has been superseded.
  - Some timing jitter within each minute remains, so the history numbers are upper bounds.
- **No historical depth** on either venue.
- **The hot re-poll loop in `collector.py` never fired.** Sweeps took 424–764 s against a shared, congested Kalshi rate budget (with 429 errors), longer than the sweep interval. Gap duration therefore comes from persistence across sweeps and from the fast collector.

## 4. Methods

### 4.1 Matcher (`matcher.py`)

Rule texts for both legs are stored with each pair.

| Class | Kalshi | PM-US | Equivalence |
|---|---|---|---|
| crypto_updown15 | KX{BTC,ETH,SOL,XRP}15M | `cpc*-updown-15m-<start>` | Same 60-s RTI average, same window, tie → Yes/Up. **Empirically identical** (§5.1). Caveat: Kalshi shows XRP/SOL targets at 4 decimals, PM-US at 5 (0.7208 vs 0.72083); untested. |
| crypto_above | KX{BTC,ETH,SOL,XRP}D (hourly; daily 17:00 ET; weekly Friday 17:00 ET) | `cpc*-above-{hr,day,wk}` | Kalshi: average > X − 0.01. PM-US: average rounded to 2 dp ≥ X. They differ only on a half-cent sliver. Data-gap tail differs: Kalshi XRP resolves No, PM-US defers. |
| crypto_range | KXBTC / KXETH / KXSOLE / KXXRP | `cpc*-range-*` | Same bounds; boundary rounding can differ by less than one tick. |
| sports_ml | KX{NBA,NFL,NHL,NCAAMB,NCAAWB,NCAAF}GAME, KXUFCFIGHT | `aec-<league>-...` moneylines | Overtime included; NFL and college basketball ties → $0.50 on both. Postponement: 48 h on both, then each exchange sets its own "fair price". Two pairs per game, because Kalshi's team-A NO book and team-B YES book are separate books. Matched by team code (198) or by date plus both names (738); a sample was audited. |
| fed | KXFEDDECISION {H26, H25, H0, C25, C26} | `rdc-usfed-fomc-*` {hike50, hike25, nochng, cut25, cut50} | Same meeting and bucket. Cancellation and odd-size-move rules differ slightly. |
| cpi | KXCPI, KXCPIYOY, KXCPICORE, KXCPICOREYOY | `cpic-*` | Both use the first-published BLS 1-decimal figure, strictly above the strike, revisions ignored. Data-delay tails differ. |

### 4.2 Executable box and fees (`xplib.py`)

**The box.** For each pair and both directions: buy one side on one venue and the complement on the other, both at the asks. Kalshi YES ask = 1 − best NO bid; PM-US NO ask = 1 − best long bid. A greedy depth walk takes levels only while the marginal net (1 − pK − pPM − fees) stays positive.

**Fees.** These match Team 01's `pm/fees_verified.py`.
- **Kalshi taker:** 0.07·C·p(1−p), charged at $0.0001 precision for direct members.
- **PM-US taker:** Θ·C·p(1−p), banker's-rounded to $0.01, under three regimes:
  - API promo: Θ = 0.0695 with 70% rebated, about 0.02085 effective, valid through 2026-12-31.
  - API list: 0.0695.
  - App tier 1: 0.11.
- **Makers** pay nothing in these series.

**Break-even gross gap (both legs as taker):**

| Price | Kalshi only | + PM-US app | + PM-US API promo | + PM-US API list |
|---|---|---|---|---|
| 50¢ | 1.75¢ | 4.50¢ | 2.27¢ | 3.49¢ |
| 25/75¢ | 1.31¢ | 3.38¢ | 1.70¢ | 2.62¢ |
| 10/90¢ | 0.63¢ | 1.62¢ | 0.82¢ | 1.26¢ |
| 5/95¢ | 0.33¢ | 0.86¢ | 0.43¢ | 0.66¢ |

### 4.3 Collectors and studies

- **`collector.py`:** chunks of 12 PM slugs, Kalshi batch read first; median Kalshi-to-PM skew 2.7 s.
- **`fast15.py`:** polls the four live 15-minute PM books every 1.5 s. When a book changed within the last 2 s, it reads Kalshi twice. A gap counts as confirmed only if it is positive on both Kalshi reads, and the dollar size is the minimum of the two.
- **`basis.py`:** compares settlement values and outcomes across the three venues.
- **`hist15.py`:** pairs each Kalshi candle ending at T with the PM point labelled T−60. A gap counts as persistent only if it survives to T+60, using the worse of the next Kalshi candle's open and close.
- **Variants tried:** live, 3 fee regimes × 2 directions × 7 categories; historical, 3 regimes × 3 price bands; PredictIt, 4 markets. Nothing was tuned on outcomes, and there is no predictive model, so no train/test split applies.

## 5. Results

### 5.1 Settlement equivalence (2026-11-21 → 12-04)

| Comparison | Windows | Outcome disagreements |
|---|---|---|
| Kalshi BTC 15M vs PM-US BTC 15m | 1,320 | **0** (open and close values identical to the cent in 100%) |
| Kalshi ETH vs PM-US ETH | 1,320 | **0** (identical in 100%) |
| Kalshi BTC vs Polymarket-intl (Chainlink TWAP) | 1,324 | **12 (0.91%)**, all with \|move\| ≤ $7.49 (median $1.19); such small moves occur in 5.5% of windows |
| Kalshi ETH vs Polymarket-intl | 1,324 | **11 (0.83%)**, all with \|move\| ≤ $0.17 (3.6% of windows) |

**Polymarket-intl fees** (Gamma `feeSchedule` and docs):
- BTC 5- and 15-minute markets: taker rate 0.05, taker-only; makers pay 0.
- `rebateRate` is 0.2, i.e. 20% of taker fees are rebated to makers.
- Other crypto markets: 0.01.
- Maker rebates need at least $200k of 30-day weighted volume.
- Data API v1 was retired on 2026-11-02; v2 lives under `/v2` with cursor pagination.

### 5.2 Broad live sweeps (7 sweeps, about 1.2 h)

| Segment | Pairs | Obs | Gross < $1 | Net > 0 (API promo) | Net > 0 (app) | Episodes (promo) | Lasted ≥ 2 sweeps |
|---|---|---|---|---|---|---|---|
| Sports, pre-game | 910 | 12,452 | 0.31% | **0%** | **0%** | 0 | – |
| Sports, in-play | 62 | 772 | 4.8% | 3.0% | 2.6% | 23 | **0** (median $10.8 on 1,275 contracts; consistent with stale PM books) |
| Crypto above/below | 765 | 6,878 | 0.96% | 0.23% | 0.07% | 16 | 0 (median 0.1 contracts, $0.001) |
| Crypto range | 615 | 5,340 | 0% | 0% | 0% | 0 | – |
| Crypto 15-min (cached books) | 20 | 42 | 26% | 24% | 14% | 10 | 0 (unreliable; see §5.4) |
| Fed | 20 | 280 | 10% | 7.5% | 7.5% | 3 | 3 of 3: $0.06–0.81 on 8–95 contracts, 100–145 days to close, about 2%/yr |
| CPI | 37 | 518 | 0% | 0% | 0% | 0 | – |

The median top-of-book gross box was −1¢ for Fed, CPI and in-play sports, −2 to −3¢ for pre-game sports, and −4 to −5¢ for crypto ladders. **The two venues' top-of-book prices are tightly arbitraged.**

### 5.3 History: 15-minute Up/Down, 14 days (top of book, upper bound)

| Asset | Price band | Minute marks | Instant net > 0 (promo) | Persistent (promo) | Windows/day with a persistent gap (promo / app) | Median net per contract (promo / app) |
|---|---|---|---|---|---|---|
| BTC | 10–90¢ | 12,939 | 3.3% | 0.14% | **0.7 / 0.2** | 1.09¢ / 6.9¢ (n = 10 / 3) |
| BTC | Tails | 4,522 | 32.6% | 10.4% | 21.6 / 18.8 | **0.34¢ / 0.25¢** |
| ETH | 10–90¢ | 12,803 | 3.1% | 0.16% | **0.6 / 0.4** | 1.9¢ / 1.4¢ (n = 9 / 5) |
| ETH | Tails | 4,574 | 32% | 11.2% | 21.8 / 19.3 | **0.34¢ / 0.25¢** |

- Gaps cluster in the last 2–3 minutes. The share of minutes with an instant positive net rises from about 2% in minutes 1–3 to 27–54% in minutes 12–14.
- **Tail gaps.** Kalshi tail ticks are deci-cent (for example YES bid 99.5¢ / NO ask 0.5¢) while PM-US quotes 99¢, so the box costs 99.5¢. That leaves about 0.34¢ after fees: real in principle, but tiny, with unknown PM depth at 99¢, and it needs two taker fills in the fastest minute.

### 5.4 Live test on fresh books (fast15, 0.74 h, 88 fresh snapshots: BTC 17, ETH 9, SOL 4, XRP 14)

Median PM book age at the first Kalshi read was 1.8 s.

| Regime | Confirmed in fresh snapshots | Confirmed in stale snapshots | Opportunities | Median net / contracts | Median net ÷ cost | Still there on next fresh snapshot |
|---|---|---|---|---|---|---|
| API promo | **6.8%** (mid band 8.9%, tails 3.6%) | 3.8% | 4 | $1.80 / 134 | 1.0% | 17% |
| API list | 4.5% | 2.5% | 4 | $1.42 / 171 | 0.9% | 0% |
| App Θ = 0.11 | 2.3% | 1.3% | 2 | $0.97 / 142 | 0.7% | 0% |

The four API-promo opportunities:
- BTC 1,543 contracts, $9.49 net, with 265 s to go;
- ETH 121 contracts, $1.64;
- XRP 147 contracts, $1.95;
- BTC 1 contract, $0.00.

Naive capital-capped extrapolations range from about $55 to $420 per day. **They are not defensible:** they rest on 4 events clustered in 20 minutes of one volatile evening, and they assume both taker legs fill at the displayed prices.

### 5.5 PredictIt ↔ Kalshi

Of 85 rows, 23 had a gross box below $1 and 17 were positive after worst-case fees. The best was Beshear (PredictIt NO + Kalshi YES): 3.1¢ net over 2.93 years, 1.1%/yr. The rest were ≤ 0.8%/yr. **Rejected** (risk-free alternatives pay more).

## 6. Costs and capacity

- **Capital.** Both venues must be funded, so I assumed the box can use at most C/2 of capital C. Balances then drift: PM-US withdrawals go back only to the original funding source (FIFO, 3–4 business days for ACH/debit, 1 day for wire, 2% fee on cards). Effective usable capital is about half of nominal, or less.
- **Lock-up.** Minutes for 15-minute crypto; about 2 days on the Kalshi side for sports; months for Fed/CPI; years for PredictIt. Annualized returns on 15-minute boxes look like 100×+ per year, which is meaningless. The real limit is opportunities × depth.
- **Depth.** PM-US 15-minute top levels typically hold 2–500 contracts, against thousands on Kalshi. PM-US is the binding side.
- **Cost.** Software is free (Python on a Mac). Trading requires KYC'd accounts with API access on both venues, plus an always-on machine.

## 7. Risks and failure modes

1. **Legging and partial fills.** There is no atomic cross-venue execution. Gaps usually last under about 30 s, in the most volatile minutes. PM-US can reject orders with its 5-second "Order Processing Max Delay". One failed leg can wipe out 30–300 successful boxes.
2. **Stale-data illusions.** The PM-US REST book cache (≤ 30 s) and the price-history bucket labels both produced large fake arbitrages during this study (80% of minutes; 30¢ ETH gaps).
3. **Settlement divergence.**
   - BTC/ETH 15-minute between Kalshi and PM-US: zero.
   - Non-zero for: sports postponement "fair price" (set by each exchange), data-outage tails, and XRP/SOL target decimals.
   - Never pair Kalshi with Polymarket-intl (0.8–0.9% outcome disagreement).
4. **Fee regime.** When the PM-US promo ends on 2026-12-31, opportunities fall by about one third. At app tier 1 they fall by about two thirds.
5. **Platform risk.** Both are CFTC designated contract markets (PM-US is also a clearing house), but both are young, and state litigation over sports contracts is ongoing.
6. **Eligibility.**
   - PM-US is app/API only. Secondary sources say it is unavailable in AZ, IL, MA, MD, MI, MT, NJ, NV and OH, with a minimum age of 18 or 21 depending on the source. Unverified.
   - Kalshi sports markets are restricted in some states.
   - Polymarket international is close-only for US persons (primary source).
7. **Venues not evaluated.**
   - IBKR ForecastEx needs an IBKR session, and its docs say there is no historical trade data.
   - Crypto.com and Robinhood (via Kalshi and its own MIAXdx-based exchange) have no public order books.

## 8. What would change the verdict

**Positive** would need an account-based paper test on both authenticated WebSockets, showing that:
- at least 80% of confirmed 15-minute gaps are executable on both legs within about 1 s;
- the cost of failed legs is small;
- there are at least about 10 opportunities per day at ≥ $1 each.

Even then, $100/month would need $1–2k split across the venues, and only while the promo lasts.

**More negative:**
- the promo ends;
- PM-US adopts deci-cent crypto ticks;
- more PM-US market makers quote these books.

## 9. Recommended next step

1. **Fund nothing.** If accounts are approved, run a 2-week paper test of the BTC/ETH 15-minute box: `fast15.py` logic on authenticated WebSocket books, with a 0.5–1 s latency fill model.
2. **Share the zero-basis equivalence** (Kalshi KX*15M ≡ PM-US `cpc-*-updown-15m`) with Team 02 as a second liquidity or hedge venue.
3. **Re-check PM-US fees after 2026-12-31.**

**Reproduce** (from `research/03_cross_platform/`):
- `python matcher.py`
- `python collector.py --hours 4 --sweep-min 7`
- `python fast15.py --hours 4 --tick 1.5 --fresh 2`
- `python basis.py --days 14`
- `python hist15.py --days 14`
- `python pi_compare.py`
- `python analyze.py`
- `python analyze_fast15.py`

## 10. Sources (all accessed 2026-12-05)

**Polymarket US**
- docs.polymarket.us: `fees.md` (Θ 0.11 / 0.10 / 0.09 / 0.0695; API flat 0.0695 with 70% rebate through 2026-12-31; banker's rounding), `getting-started/what-is-polymarket-us.md`, `api-reference/market/overview.md`, `api-reference/rate-limits.md` (25 req/s), `faqs/crypto-faqs.md` (BRTI 60-s average over [T−60 s, T), tie → Up), `api-reference/price-history/get-price-history.md`, `api-reference/websocket/markets.md` (auth required), `learn/deposits/withdraw-funds/rules.md`, `learn/trading/access-and-limits/trading-restrictions.md`.
- Live gateway responses (Cache-Control max-age=30).

**Polymarket international**
- docs.polymarket.com: `trading/fees.md`, `programs/maker-rebates.md`, `api-reference/geoblock.md` (US close-only), `migrate/data-api-v1-to-v2.md`.
- `polymarket.com/api/geoblock`; Gamma `feeSchedule`.

**Kalshi**
- docs.kalshi.com: `getting_started/fee_rounding.md`, `get-multiple-market-orderbooks.md`.
- Series metadata and market rule texts (stored in `pairs/*.json`).
- 0.07 coefficient: CFTC filing `rules10142633445.pdf` via Team 01 `FEES.md` (the kalshi.com fee PDF returned 429).
- 3.5% APY via `pm/fees_verified.py`.

**PredictIt**
- Public API. Fee details come from secondary sources (cryptoslate.com, coinstats.app) and are unverified.

**Other venues**
- IBKR Web/TWS API docs; Robinhood newsroom 2025-11-25; theblock.co.
- PM-US state list: secondary sources (football365.com, saturdaydownsouth.com, cryptoslate.com).

## 11. Notes for pm/ maintainers

- `pm/fees.py` rounds Kalshi fees up to the cent. That is outdated: direct members are charged at $0.0001. Use `pm/fees_verified.py`.
- `gateway.polymarket.us` is not in `HOST_RATES`; this team set 5–8 req/s at runtime. Its REST responses are CDN-cached for up to 30 s, so check `transactTime` and the `Age` header before treating a book as live.
- PM-US `/v1/price-history` points are labelled with the bucket start; add 60 s to align them with Kalshi candles.
