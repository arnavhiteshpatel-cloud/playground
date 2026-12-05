# Audit C: Polymarket US Liquidity Incentive Program farming (team 09 candidate)

**Scope.** Independent adversarial audit, 2026-12-05. Data was pulled 03:05–04:30 UTC.

**Data used:**
- Team 09's shadow books: 01:04–03:07 UTC. That is a single Friday-evening window in US time, 89 markets, about 129 market-hours.
- My own public pulls:
  - `/v1/events`: 48 requests.
  - `/v1/market/slug`: 89 requests.
  - `/v1/price-history`: 1-minute BBO for 7 days on 52 markets, about 300 requests.
  - polymarket.us/rewards, rendered with Playwright.
  - The exchange's CFTC notices.

All gateway calls went through `pm.http`. No account was used and no orders were placed.

## Verdict: **WEAKENED**

### What survives
1. **The rules permit retail farming.**
   - The CFTC filing makes the program open to all "Eligible Participants in good standing", who are auto-enrolled.
   - Retail API keys can place GTC/post-only orders.
   - Makers pay no fee on straight contracts.
   - Team 09's scoring code is arithmetically correct. On 7,845 snapshot-sides with identical inputs, my scorer differs by 0.
2. **Static reward shares are high and stable over 2 hours.**
   - In thin non-sports markets, incumbents' implied yield is very high: median 1.8% of capital per day under the per-event reading.
   - Over the 2 hours, the top-12 markets kept their rank order (Spearman 0.92 between the two halves).

### What fails or is unproven
1. **Team 09 used the wrong pool divisor.**
   - It divides each pool by all of the program's markets.
   - The rewards page, its tooltips and the changelog say the pool is **per event (per game)**.
   - For multi-event programs this understates rewards by up to 200×. Team 08's per-market summing overstated them.
   - The truth is not observable without an account (§1).
2. **The "portfolio" is essentially one market.**
   - `apdc-kimpow-nvda-vp-2026-12-31` is a bespoke $100/day single-market program. It expires within 26 days.
   - It supplies 60–90% of modelled reward at every capital level. Without it, P(month ≥ $100) at $100–$500 collapses (§5).
3. **Adverse selection cannot be measured from public data.**
   - There is no public trade tape: the markets WebSocket needs a key, and `/v1/report/trades` needs participant context.
   - Under the plausible range of per-fill markouts (0 to −3c), the sign of monthly P&L flips (§3, §5).
4. **Evidence base and competition.**
   - Everything rests on a single 2-hour Friday-evening window.
   - Competition response is unmodelled. The opportunity relies on joining dust-priced or empty books, which a single rival can halve (§4).

## 1. Rules and semantics (primary sources, fetched 2026-12-05)

| Item | Finding | Source |
|---|---|---|
| **Pool per what?** | **Per time period per event (game), shared by that event's markets in the program. Not per program, and not per market.** <br>• Rewards page glossary: "Reward pool, discount factor, target size and max spread are set per program (per time period) and apply to every market in it — they are not summed across markets" and "shared across the program's markets — never summed per market". <br>• The period column reads **"Daily (per event)"**, and its tooltip says "A per-day pool on an event". <br>• Changelog v0.0.65: "Politics: $500/day → $250/day per event, pro-rated across all markets within the event". The changelog also gives per-game pools for WNBA, MLB and the World Cup, and Nathan's: "$2,500 … distributed pro-rata across eligible instruments". <br>• The program-wide reading is absurd for many programs: "Esports Props PRE Game" is $1 across 316 markets, and "Politics T4 Coverage" is $2 across 1,529 markets. <br>• **Unresolved:** whether "pro-rata" within an event means an equal split per market (consistent with "each side normalized to 1.0 per snapshot") or a split by score across the event's markets. The first favours thin markets; the second does not. | polymarket.us/rewards (rendered; `data/raw/audit_C_pmus_lip/rewards_page.txt`, `rewards_faq.txt`); docs.polymarket.us changelog (`pmus_llms_full.txt` l.6656–6720, 6816, 6946) |
| **Team 09 divisor** | `nunique(slug)` per (programId, period). This is the program-wide count, not the event count. <br>Examples for the same market (program count → event count): kpic 131 → 5–6, culture_low 958 → 6–40, politics_t4 1,529 → 7–9, technology 109 → 10–13, UFC 11 → 1, climate 90 → 6. <br>Single-event programs are unaffected: BTC above-day (100 → 100), golf R3 (20 → 20), and all single-market programs. | `c6_rescore.py`, `c3_event_map.py` |
| **Period windows** | API `start` is the **template's** creation date (e.g. 2026-09-24 for every UFC fight). Every period of a market is listed `active` at once. <br>The actual windows are: Early (listing → event − 6h), Day-of (−6h → start), Live (start → settlement), Daily (midnight–midnight ET). <br>**Team 09 bug:** `drop_duplicates("slug")` keeps one period per market, picked by pool per hour. For UFC and Liga MX this kept `day_of`, which was not in-window, so those markets scored $0. The early period, which *was* active, was ignored. | API `/v1/incentives`; rewards FAQ |
| **`rewardPool` unit** | USD per period. For daily periods, per ET day. | API reference l.747 |
| **Min order size** | None in the LIP rules. `rewardsMinSize` is a vestigial `/v1/markets` filter: values of 1 and 100,000 return identical results. Minimum trade quantity is 0.01. | live test |
| **Eligibility** | Filed T&C (CFTC 40.6, amended 2026-04-07): "applies to all Eligible Participants … in good standing … automatically enrolled". <br>The docs overview lists LIP under "Institutional Incentive Programs" but marks it **Open: "no signup or application needed"**. <br>Retail API supports order placement. No statement excludes retail API users. | `notices/Amended_Market_Liquidity_Incentive_Program__2026.04.07_.txt`; docs incentives/overview |
| **Anti-gaming** | The program is disqualified for activity that "violates the Exchange Rulebook". The NFA and Control Desk monitor. The exchange "may cancel or withdraw the Program if it suspects abuse". <br>Two-sided resting orders at the touch are bona fide. Self-matching, layering and quote-stuffing are not. Flickering quotes to dodge fills would be. <br>The new Liquidity Provider Program (effective 2026-12-17, for professionals with ≥$1M per month and ECP status) **excludes its members from all other incentives, including LIP**. This may *reduce* professional LIP competition. | LPP notice 2026-12-03 |
| **Payout** | Calculated within 5 business days of period end, then credited within 2 business days. Rewards under $1.00 are not paid. Earnings are reported per (market, ET date). <br>**Open risk:** the User-Incentive page says incentives are "promotional trading credits … may not be withdrawn as cash". Nothing says this applies to LIP, which pays out as `ACTIVITY_TYPE_LIQUIDITY_PROGRAM` balance changes. Verify with the first payout. | docs |
| **Fees** | Straight-contract maker: no fee. Maker rebate is 0 below $10M per month. <br>Unwinding inventory as a taker costs Θ = 0.0695 × C·p(1−p). The 70% API taker rebate runs only to 2026-12-31. | docs fees |
| **Maintenance** | The trading-hours page now says Thursday 6–8 AM ET. The changelog had moved it to 2–6 AM on 2026-07-09. Either way, about 1.2% of the week. | docs |
| **States** | Emergency rules: **Utah and Louisiana have all trading restricted; Michigan has sports closed.** Age and other state limits should be checked at onboarding. | notices 2026-11-13, 2026-11-26 |
| **Termination** | No end date. The exchange may modify prospectively, and pools have been cut repeatedly (Jul 2, Jul 13). | filing §3 |

## 2. Re-derived reward shares (`lipscore_pmus.py`, `c6_rescore.py`, `c11_crosscheck.py`)

- **Scorer.** Written independently from the docs. It reproduces all the doc examples (70.6%; 25k at best with 20k target; the max-spread 49/57 and 47/54 cases). It matches team 09's `side_eval` exactly.
- **Ticks.** Team 09 infers tick from book gaps, which is wrong in 3.7% of snapshot-sides and moves share by only 0.3%. My version uses `orderPriceMinTickSize`: 3 markets at 0.1c, 1 at 0.5c.
- **Fixes applied:** (i) the per-event divisor; (ii) every active period per market; (iii) fills capped by Δ`sharesTraded`. Team 09 filled the full q on any trade-through, even when 0.02 contracts traded.

**Placement modes:**
- **A** (team 09): join the best price even if it is a dust order. For example, `apdc-kimpow` has a best bid of 0.02 contracts 99% of the time. This yields DF⁰ weight while incumbents sit at DF¹.
- **B**: join the first level that has ≥1% of target behind it.

**Static reward per day, summed over 73 scorable markets.** These are 2-hour averages projected to 24 hours.

| q (contracts per side) | A, program divisor | A, event divisor | B, program divisor | B, event divisor |
|---|---|---|---|---|
| 50 | $48 | $98 | $25 | $61 |
| 200 | $107 | $233 | $76 | $181 |
| 1,000 | $232 | $592 | $203 | $508 |

Team 09's own run gives about $98/day: $11.5 from the stratified set plus $86 from the targeted set. It used the program divisor, mode A, and zero for UFC and Liga MX.

**The top markets (q = 200, B, event divisor):**
- `apdc-kimpow-nvda-vp` $31/day.
- Crypto 1-day up/down markets: $10–28/day each. Excluded (see §3).
- `gfrc-usbirth-gfr-2026-gte52pt0` $6.8/day.
- kpic, AI and union markets: $3–5/day.
- Most others: under $1/day, often below the $1 per market-day payout floor.

**Persistence.** In-window first half vs second half: $134 → $156/day, Spearman 0.92. Persistence over days, weekends and US daytime is **not observed**.

## 3. Fills and adverse selection

**No public tape.**
- The markets WebSocket needs an API key.
- `/v1/report/trades/stats` returns 401 without participant context ("no public/retail substitute", docs l.8256).
- REST books are cached by Cloudflare for up to 30 seconds.
- Evidence is therefore limited to two sources:
  - **Collector volume counter.** The median selected market traded **0 contracts** in about 2 hours, and the 75th percentile is 570 per day. Fills in thin LIP markets are rare, but when they happen they are jump-driven.
  - **7 days of 1-minute BBO** (`/v1/price-history`, custom 24-hour ranges, `c7`/`c9`). A "fill" is counted whenever the best bid falls below our bid (or the ask rises above our ask). That is an **upper bound**, because cancels also clear levels.

**BBO results.** For tight-spread (≤2c) non-crypto markets: 1,010 events across 38 markets.
- Mean 24-hour markout is **+0.2c per contract**, with a market-cluster bootstrap 95% CI of [−0.6, +1.0]c.
- The tail is heavy: p10 −6.5c, p1 −32c, and 13% of events are below −5c.
- This estimate is **biased toward 0** because cancels are mixed in.
- Audit A measured **−2.8c per fill at k=0 on Kalshi from real prints**, which I use as the stress case.

**Crypto up/down and BTC-above-day.**
- These are 1-day binaries on spot: 150–170 level-clears per day and a 49–52c range in 5 hours.
- In team 09's own shadow run, MTM over 1.7 hours (−$9 net across 4 markets) wiped out the reward.
- Excluded. Quoting them is a latency game against spot.

**Per-fill size and frequency used in the MC:**
- Fills per day = clip(observed volume ÷ 2q, 0.2, BBO upper bound).
- Each fill is q contracts.
- Loss per fill is bootstrapped from the BBO markouts, minus a shift of 0, 1c or 3c.

## 4. Competition dynamics

**Dust orders at the best price.**
- These do **not** change the relative shares of the others, since everyone behind them is discounted by DF equally.
- They do let a newcomer who *joins* the dust level score DF⁰ against the incumbents' DF¹. Team 09's mode A relies on this.
- The same move is open to any incumbent: post size one tick better, or simply add size at our level.
- One equal-sized rival halves our share. An incumbent pennying us with size cuts our share by a factor of DF (0.15–0.5).
- The equilibrium response is tighter and larger quotes, i.e. more fills and more adverse selection. That is the program's purpose.

**Concentration** (`out/competition.csv`). Incumbents' median DF-weighted scored size within target, by category:
- Sports: 6.3k
- Politics: 3.9k
- Crypto: 2.0k
- Finance: 1.3k
- Science: 423
- Geo and tech: 55–73. These are nearly empty books.

**Incumbent yield per $ per day** (event divisor, median 1.8%):
- Sports, where professionals compete: about 0.4%.
- Thin event markets: 10–10,000%. These are an artefact of near-empty books.

Yields that high in some markets mean one of two things: (a) almost nobody farms these markets, or (b) the payout semantics are less generous than the per-event equal-split reading. Under the program-wide divisor the median incumbent yield is 0.24% per day, much closer to the sports level, which is mild evidence *for* team 09's divisor. **This is the key open question.**

## 5. Capital and portfolio P&L (`c10_portfolio_mc.py`, 5,000 sims per row)

**Model:**
- Mode B, crypto up/down excluded.
- Capital per market 1.25q. Two resting buys lock about q·(1 − spread); the extra 0.25 covers inventory.
- Greedy selection by reward per $.
- $1 floor per market-day.
- Competition and persistence haircut U(0.2, 0.9), with per-market lognormal noise σ = 0.5.
- Uptime U(0.85, 1), Thursday maintenance.
- Divisor: per-event with probability 0.6, otherwise per-program.
- Rotation into equivalent markets as programs expire is **assumed**, which is optimistic.

**Table A. Including `apdc-kimpow`, markout shift 0.**

| Capital | Markets | Static gross/month (event / program divisor) | Mean | p10 | P(≥$100) | P(<0) |
|---|---|---|---|---|---|---|
| $100 | 1 | $320 / $320 | $184 | $37 | 0.74 | 0.04 |
| $250 | 1 | $931 / $931 | $566 | $73 | 0.88 | 0.07 |
| $500 | 5 | $1,177 / $982 | $625 | $82 | 0.89 | 0.06 |
| $1k | 7–10 | $1,554 / $1,061 | $726 | $143 | 0.92 | 0.04 |
| $2k | 7–10 | $2,624 / $2,130 | $1,279 | $134 | 0.91 | 0.07 |
| $5k | 18 | $3,922 / $2,424 | $1,690 | $326 | 0.93 | 0.06 |

**Table A1. The same, with shift −1c.**

| Capital | Mean | P(≥$100) | P(<0) |
|---|---|---|---|
| $100 | $64 | 0.33 | 0.34 |
| $250 | $109 | 0.46 | 0.43 |
| $500 | $110 | 0.47 | 0.43 |
| $1k | $185 | 0.53 | 0.39 |
| $2k | $740 | 0.74 | 0.22 |
| $5k | $1,010 | 0.78 | 0.19 |

**Table A3. The same, with shift −3c.** Mean is negative at every level, P(<0) is 0.64–0.96 and P(≥$100) is at most 0.33.

**Table B. Excluding the single outlier market** (it is bespoke, ends 2026-12-31, and dominates everything else).

| Capital | Static gross/month (event / program divisor) | Mean (shift 0) | p10 | P(≥$100) | P(<0) | Mean, shift −1c (P≥100) | Mean, shift −3c (P≥100) |
|---|---|---|---|---|---|---|---|
| $100 | $78 / $15 | $20 | −$9 | 0.02 | 0.32 | $17 (0.02) | $11 (0.02) |
| $250 | $246 / $51 | $61 | −$33 | 0.29 | 0.22 | $3 (0.19) | −$112 (0.12) |
| $500 | $430 / $101 | $96 | −$29 | 0.42 | 0.20 | $24 (0.28) | −$119 (0.17) |
| $1k | $763 / $156 | $200 | −$32 | 0.63 | 0.15 | $106 (0.46) | −$84 (0.32) |
| $2k | $1,177 / $266 | $361 | −$55 | 0.74 | 0.15 | $220 (0.57) | −$62 (0.39) |
| $5k | $2,364 / $567 | $779 | −$75 | 0.84 | 0.12 | $513 (0.69) | −$19 (0.42) |

**How to read these figures.**
- They are conditional on (i) the 2-hour Friday-evening books being representative and (ii) payout semantics holding.
- Neither is verified. My credence that the model's reward picture survives live trading is about 0.35–0.45.
- It must survive three things: a per-event equal split vs a score split, entry by competitors, and dust or empty-book conditions persisting.
- Folding that in, with the stress cases weighted, gives the overall estimate:

| Capital | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| **P(calendar month ≥ $100)** | ≈0.10 | ≈0.15 | ≈0.20 | ≈0.25 | ≈0.30 | ≈0.35 |

**Downside:**
- The p10 month is −$30 to −$75 in the base case and −$400 to −$950 in the −3c stress.
- Single jump events run to 30–40c × q per side. At q = 1,000 that is −$300 to −$400 in one fill.

## 6. What would settle it

**Without an account (cheap, 1–2 weeks):**
- Run `collect_shadow` continuously across weekdays and weekends, with the event-divisor and all-periods fixes. Use the depth >15 levels where target needs it.
- Re-render `polymarket.us/rewards` daily and diff the pools. This tests program churn, especially the bespoke single-market programs.
- Track whether the dust and empty books in the top markets fill up. That is the competition response.
- None of this can measure true fills, or which divisor and pro-rata rule applies.

**With an account (decisive, about 2–3 weeks, $100–$250 at risk):**
- Quote q = 20–50 two-sided, post-only, in 3–5 thin event markets: one where the event has 1 market and others where it has 5–10.
- Compare `GET /v1/incentives/earnings` per (market, date) to the scorer's prediction under the per-event equal, per-event score-weighted and per-program rules. This settles the divisor within a few days.
- Fills from the private WebSocket then give real per-fill markouts for PM-US.
- Confirm that the payout arrives as withdrawable cash, not promotional credit.
- Pre-register the stop rule: stop if realized reward is under 50% of predicted, or if net is below 0 after 30 fills.

## Bugs found in team 09 code (`research/09_pmus_lip/`)
1. **Divisor** = program-wide market count (`evaluate_shadow.load`, `collect_targeted.select`). It should be the event (game) count within the program.
2. **One period per slug** (`collect_shadow.select` `drop_duplicates("slug")`, `sels.drop_duplicates("slug")`). The active period is dropped. UFC and Liga MX early-period rewards were lost, and the targeted collector chose UFC markets for a day-of pool that is not active until −6h.
3. **Fills not capped by traded volume.** On trade-through, `fill = q` even when Δvolume is 0.02 contracts. `apdc-kimpow` had 19 "fills" while volume rose by 234 contracts.
4. **Tick inferred from book gaps.** Minor: 3.7% of cases.
5. **Dead `walk()` function** returning `None`.
6. **No settlement or jump risk.** MTM is taken at the final mid of a 2-hour window.
7. **Mode-A placement** credits joining dust levels at the touch. The share is real while it lasts, but trivially contestable.

Team 08's §5.4 is overstated by n_event and also counts every period as live-now. Team 09's correction overshoots in the other direction.

## Reproduce
Run from `ROOT/research/audit_C_pmus_lip/`:
```
NODE_PATH=$(npm root -g) node c1_render_rewards.js ../../data/raw/audit_C_pmus_lip
NODE_PATH=$(npm root -g) node c4_rewards_faq.js ../../data/raw/audit_C_pmus_lip
python3 c3_event_map.py && python3 c5_market_meta.py && python3 lipscore_pmus.py && python3 c6_rescore.py
python3 c7_fetch_bbo.py 7 && python3 c9_fills_bbo.py && python3 c8_competition.py && python3 c11_crosscheck.py
python3 c10_portfolio_mc.py 0.6 1 0 [--exclude=kimpow] [--show]   # args: P_EVENT FILL_SCALE SHIFT
```

Run `python3 c12_volume_rate.py` before `c10` to build `out/volume_rate.csv` (Δ`sharesTraded` over the collector window, per market).

Raw data is in `ROOT/data/raw/audit_C_pmus_lip/`:
- `notices/`: CFTC filings
- the rendered rewards page and FAQ
- `event_map.parquet`
- `market_meta.parquet`
- `bbo_1m.parquet`
