# Audit A: Team 08 claim K-LIP-FARM (Kalshi Liquidity Incentive Program)

Auditor: independent adversarial audit, 2026-12-05 (data pulled 02:13–02:51 UTC). Public data only; all Kalshi calls went through `pm.http.get_json`, about 330 requests in total.

## Verdict: **WEAKENED**

**What holds up:**
- The reward mechanics, units and pool structure are correct. Pools are **per market, not shared**, so the Polymarket-US error is not repeated here.
- Team 08's scoring code is right: my independent implementation of the rule text matches it on all 20,800 market-snapshots, with 0 differences above 1 cent.
- Fresh books still pay about 90% of the static estimate two hours later.

**What fails:**
- **Adverse selection is not modelled.** The "conservative" portfolio has essentially zero modelled fill cost because it selects markets with zero 24-hour volume. Measured adverse selection is about 60× higher than the team's model implies.
- **The monthly figures can't be earned in time.** The program ends 2027-01-01 05:00 UTC. A responsible build plus a 2-week paper test leaves about 9 live days, over Christmas.
- **The "planning figures" (10% of the static result) are arbitrary.** They are not derived from any measurement.
- **The top-ROC set is fragile.** It is dominated by weekly event markets close to resolution (Rotten Tomatoes scores, Hormuz/Suez transit counts, Trump photo/act counts) whose programs roll every 1–7 days. At $100 the portfolio is a single market.

**The steady-state economics are not refuted.** My own model gives higher, not lower, monthly figures than the team's planning numbers, but only if the program continues. The project goal is a sustained ≥$100 per month. That **cannot be met by this strategy unless Kalshi files an extension**, and none was found.

## 1. Rules from primary sources

Sources (all fetched 2026-12-05):
- help.kalshi.com/en/articles/13823851 (updated 2026-11-04)
- help.kalshi.com/en/articles/16076644
- docs.kalshi.com/api-reference/incentive-programs/get-incentives.md and get-incentive-schedules.md (API v3.39.0)
- CFTC rules10142633813.pdf (2026-10-14; copy in `data/raw/08_calibration_mm/sources/`)

| Question | Finding | Source |
|---|---|---|
| Per market or shared pool? | **Per market.** The help article says "Daily rewards: $1–$1,000 per market, per day". The schedules endpoint says the reward is "What each market earns per window, in centi-cents, as period_reward is on an incentive program". The where-to-find article says each program has its own market and pool, and that the Rewards-page event table "may combine the pools for those markets". The data agrees: 84 multi-market events have *different* period_reward values across their markets, which a replicated shared pool could not produce. Scores are normalised per book side, so one snapshot is worth at most 2.0 per market. One caveat: the CFTC filing defines "Eligible Market" as a sub-category, and its hypothetical example shows $15k for a whole sub-category. All operational documents nonetheless say per market. | help 13823851; API schedules; help 16076644 |
| Units and period | `period_reward` is in centi-cents per whole period (÷1e4 gives $). Live periods run 1–7 days, median 6.45 days; the filing caps them at 7 days. Team 08's conversion to $/day (period_reward/1e4 ÷ period days) is correct. Per-market rates of $7–$169/day sit inside the documented $1–$1,000 per market per day. Total is $742k per period, about $160k/day. `max_reward_per_account` is null on all 8,732 live programs. | API docs; live `/incentive_programs` |
| Termination | **Confirmed: 2027-01-01.** The filing says the program is effective "until the earlier of January 1, 2027…". The help page says "Program end: January 1, 2027". All 656 `/incentive_schedules` entries end 2027-01-01T05:00Z or earlier and are labelled "Expected to continue; not promised". The previous version ended 2026-09-01 and was extended, so an extension is plausible but would need a new 40.6(a) filing. None was found (web search, 2026-12-05). The DLP program runs to 2027-12-01 but requires a Market Maker Agreement. | CFTC filing; help; API |
| Eligibility | "All Kalshi members" except Kalshi affiliates, IB/FCM customers transacting via the IB/FCM, non-US users, and holders of an MM/LP agreement in that market. Direct API retail accounts are **not** excluded. An SSN is required above IRS thresholds. Rule 5.17 bona-fide-order surveillance applies and status can be revoked. | filing §3, §6–8; help |
| Minimum payout | $1.00 **per market program**, rounded down. Sub-dollar programs are not aggregated. | help 13823851 |
| Snapshots | One per second, at a random time within the second. A snapshot counts only if **both** sides reach the Target. Reward = share × period reward × (valid ÷ total snapshots). Target is 1,000 and DF 0.5 on every live program. The reference price is the first level where cumulative size ≥ Target/5. The whole crossing level qualifies. | filing §5; help |

## 2. Re-derived reward shares

- **Independent scorer.** `lipscore.py` was written from the filing text. Re-scoring Team 08's 3 snapshots × 6,949 markets (`a4_rescore_team08.py`): **0 of 20,800 market-snapshots differ by more than 1c/day**, for both reward and capital. There are no unit, double-counting or side-capital bugs. Capital is S·(YES ref price + NO ref price), which is the correct cost of two resting bids.
- **Fresh books** (`a2_book_monitor.py`, 60-second polling, 37 snapshots over 36 minutes, about 2 hours after Team 08's snapshots). The sample was 30 uniformly random incentivised markets plus Team 08's top-20 conservative picks.

| Group | Fresh reward/day (100-lot per side at ref) | Team 08 static | Capital | Fresh gross ROC per month, median |
|---|---|---|---|---|
| Random 30 (29 scored) | $17.7 | $19.6 | $2,349 | 13% |
| Team 08 top-20 | $90.1 | $94.4 | $1,072 | 275% |
| Team 08's own `lip_monitor` (150 markets) | $424 | $497 | $10.3k | n/a |

- **Persistence.** Within my 36-minute window, the first 10 minutes vs the last 10 minutes gave Spearman 0.99 and a total of $110 → $106/day. Fresh/static ratio overall is **0.90**. Persistence over days and weeks is unmeasured. All of this data comes from a Friday-night US window.
- **ROC inflation from cheap quotes (minor).** Team 08 excludes "extreme" markets by *best bid* ≤3c, not by *placement* price. 164 markets have a reference-price placement ≤3c on one side but are not excluded. Team 08's #1 conservative pick, KXMFT-26DEC08-T88, rests its YES bid at 1–2c with $7.67 of capital. This has little effect on the dollar totals.

## 3. Adverse selection and fills

**Team 08's model.** Fills per day = vol24/2 × S/(depth+S), divided by 4, priced at 5c per fill. Their conservative portfolio picks vol24 = 0 markets (100% at $100, 70% at $1k). As a result, modelled fills are **0 per day at $100** and the adverse-selection cost is **$18.66 per month for 20 markets at $1k**, about **$0.03 per market-day**. In effect, adverse selection is not modelled.

**My test** (`a3_fetch_tape.py`, `a6_fills_markouts.py`):
- Data: public prints plus 1-minute candles for the 50 live sample markets (last ~5 days) and 37 random markets whose LIP program closed and which have settled (program window).
- Bot model: re-quotes each minute at the previous minute's best bid minus k ticks.
- Fill rule: filled only if a print is **strictly through** its price, which under-counts fills. After a fill, that side pauses for 1 hour.

| k (ticks below best) | Fills | Mean per-fill markout to settlement/last mid | Median | p10 | Share of fills losing >20c |
|---|---|---|---|---|---|
| 0 | 176 | −2.8c | −2.5c | −38c | 23% |
| 1 | 91 | −6.9c | −3.5c | −50c | 32% |
| 2 | 71 | −9.4c | −4.0c | −50c | 38% |

- **Fill rate.** Pooled k=1 gives **0.28 fills per market-day** (settled markets 0.45). Most markets have none; the risk is concentrated in jumps. The worst cases were a NO bid at 95c swept when Imanaga signed with Texas, Nordstrom foot-traffic data, and a NY Senate leader race.
- **Cost.** Expected adverse-selection cost for a 100-lot is **$1.92 per market-day [95% CI −0.04, 4.27]**. That is about **60× Team 08's implied $0.03**.
- **The 5c figure.** "5c per fill" is roughly the right mean for k=0–1, but the distribution has a standard deviation of about 40c, and the real error is fill *frequency*, not price.
- **Deeper quotes fare worse per fill.** The fills that reach a deeper quote are the big moves.
- **Sample mismatch.** Team 08's top-20 group showed slightly positive markouts (+2c, 16 fills), but the tape window ends before their scheduled resolutions. For example, the RT score for KXRT-ZER resolves Dec 14, and Hormuz/Suez weekly counts are continuously informed by AIS data. The jump risk for exactly these markets is still ahead.

## 4. Time remaining and realizable total

- 27.1 days remain (2026-12-05 02:50 UTC → 2027-01-01 05:00 UTC).
- Realistic schedule: account/KYC/ACH funding plus bot build takes about 3–4 days. A 2-week paper test then runs to about Dec 23, leaving **about 9 live days (Dec 23 → Jan 1, holidays)**.
- A paper test cannot observe actual payouts. It can only replay public books, as this audit does.
- **Team 08's own planning figures × 9/30:** $7 / $25 / $42 / $122 at $100 / $500 / $1k / $5k.
- **Build + test + pilot is feasible only in a compressed form.** Rewards for the final periods are paid around Jan 1–2. There is no time to iterate after the pilot.

My Monte Carlo totals for the 9-day pilot are in the next table.

## 5. Corrected estimate (`a7_estimate.py`)

**Model:**
- **Portfolio:** greedy by reward per $ over all 6,949 re-scored markets. Placements ≤3c are excluded. Each market must clear the $1 minimum per program.
- **Gross:** static reward × 0.90 (fresh/static ratio) × competition factor ~U(0.25, 0.95) × uptime ~U(0.8, 1.0).
- **Adverse selection:** a Poisson fill model, bootstrapped over the 87 tape markets, with empirical per-fill losses plus maker fee.
- 5,000 simulations.

**These figures assume the program continues at current pools.** They are not a forecast for 2027.

| Capital | Markets | Static gross/month | **Net month, mean [p10, p90]** | P(month ≥ $100) | P(month < 0) | Stress, 2× AS: mean [p10] | 9-day pilot total, mean [p10, p90] | 23 days (no paper test), mean |
|---|---|---|---|---|---|---|---|---|
| $100 | 1 | $475 | **$171 [5, 334]** | 0.72 | 0.09 | $110 [−164] | $52 [−21, 119] | $133 |
| $250 | 2 | $908 | **$323 [48, 602]** | 0.85 | 0.07 | $202 [−236] | $101 [−11, 208] | $245 |
| $500 | 5 | $2,138 | **$751 [180, 1,336]** | 0.93 | 0.04 | $458 [−363] | $229 [16, 439] | $571 |
| $1k | 12 | $4,477 | **$1,493 [329, 2,703]** | 0.94 | 0.04 | $787 [−884] | $457 [43, 867] | $1,123 |
| $2k | 24 | $7,507 | **$2,219 [220, 4,274]** | 0.92 | 0.07 | $784 [−2,057] | $676 [−4, 1,352] | $1,707 |
| $5k | 65 | $13,826 | **$2,916 [−1,268, 7,099]** | 0.80 | 0.19 | −$925 [−7,574] | $884 [−481, 2,258] | $2,202 |

A settled-markets-only adverse-selection variant gives $159 / $300 / $679 / $1,289 / $1,907 / $2,046 per month. Above about $2k, per-market adverse selection grows faster than reward, because extra capital goes into lower-reward markets.

**Model risks not captured:**
- **Persistence:** only 2 hours of persistence were observed, and other farmers can arrive. The top-ROC markets have programs that end within hours to days, so a bot must keep rotating into new markets.
- **Execution:** 1-minute ref-price tracking without errors is assumed.
- **Adverse selection mismatch:** the AS sample is not drawn from the top-ROC markets, which are near scheduled resolution.
- **Concentration:** at $100–$250 the portfolio is 1–2 markets.
- **Account-level risks:** surveillance or revocation for quote-stuffing.

I give the model itself roughly a 50% chance of holding up under live conditions.

**Probability that a calendar month nets ≥ $100.** Formula: P(LIP extended into 2027 with similar pools, about 0.4–0.5, no filing found) × P(model holds, about 0.5) × the model's P(month ≥ $100):

| Capital | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| P(month ≥ $100) | ~0.15 | ~0.20 | ~0.22 | ~0.23 | ~0.22 | ~0.18 |
| P(Dec-23→Jan-1 pilot total ≥ $100), (0.5 × MC) | ~0.09 | ~0.26 | ~0.39 | ~0.44 | ~0.43 | ~0.39 |

## 6. Bottom line for the strategies.json entry

- **Keep:** "low confidence", and drop the "per month" framing.
- **Replace:** the planning figures should become a finite-horizon total, for example a 9-day pilot of about $50 / $230 / $460 / $880 (mean) at $100 / $500 / $1k / $5k, with p10 below zero at $100 and $5k.
- **Add an explicit dependency:** the strategy only matters if Kalshi extends LIP beyond 2027-01-01.
- **Reword "suitable for prospective paper trading":** it is only worth running as a free public-book monitor (`lip_monitor.py` plus a trade-through fill model like `a6`), pending an extension filing.
- **Fix two items in `analyze_incentives.py`:**
  1. Fills should come from trade-throughs or price moves, not instantaneous vol24.
  2. The extreme-quote filter should be applied to the *placement* price.

## Reproduce

Run from `ROOT/research/audit_A_kalshi_lip/`:

`python a1_fetch_programs.py && python a2_book_monitor.py 60 60 && python a3_fetch_tape.py && python a4_rescore_team08.py && python a5_score_monitor.py && python a6_fills_markouts.py && python a7_estimate.py [base|settled_only|as_x2]`

- Raw data: `ROOT/data/raw/audit_A_kalshi_lip/`
- Outputs: `out/`

No bugs were found in `pm/`. Note that pandas datetime→int64 now yields microseconds, which bit my first pass; this was fixed in `a6`.
