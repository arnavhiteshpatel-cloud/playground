# Prediction-market profit discovery — final report

Date: 2026-12-05. Scope: one US adult retail participant, $100–$5,000 capital, < 5 h/week, Apple-Silicon Mac,
no paid LLM. All research used public data only; no account was opened, no money moved, no order was placed.

## 1. Executive verdict

**No strategy is strong enough for a live pilot.** After 8 research teams (55 strategies) and 3 independent
adversarial audits, nothing shows a statistically defensible edge that survives realistic fills, current fees and a
correction for the number of variants tried. Four candidates remain open, and the cheapest way to resolve them is
already running: a paper-trading bot and public-data collectors. The recommendation is **paper-trade and collect
data for 4–8 weeks; fund nothing now.**

| Question | Answer |
|---|---|
| Is there a statistically defensible opportunity? | **No, not yet.** The best candidates have confidence intervals that include zero once realistic fills (worse-of quote, +0.5–1¢ slippage) are used, or depend on rules that can only be confirmed with an account. |
| Which platform and market to investigate further? | (1) **Polymarket US Liquidity Incentive Program** — resting two-sided quotes in thin rewarded markets. (2) **Kalshi 15-minute crypto up/down, buying the YES favourite at a 95–98¢ ask**. (3) **Kalshi Rotten Tomatoes (KXRT), near-certain side 24 h before close.** |
| What is the source of the advantage? | (1) Exchange-funded liquidity rewards — non-predictive, paid for resting size near the best price. (2)/(3) A small near-certainty premium: near-certain outcomes priced a little below their realised frequency. Neither is an information edge; every information/speed edge tested (models, news, audio, weather, data releases, cross-venue arbitrage) was already priced. |
| How strong is the evidence? | Weak. (1): 2 h of books + 7 days of 1-minute BBO; the scorer reproduces exactly, but the pool-split rule is ambiguous and adverse selection is unmeasured. (2): out-of-sample and fresh-asset data are positive (+0.87¢, CI +0.13 to +1.51¢) but the edge is ~4 ticks and vanishes at 0.5¢ slippage. (3): +1.5¢/contract at realistic fills, CI −0.3 to +2.8¢, 92 films. |
| Can it realistically make $100/month after all costs? | **Possibly, but less likely than not at any capital level.** Audited probabilities that a month nets ≥ $100: Polymarket US rewards ≈ 0.10 ($100) to ≈ 0.35 ($5k); Rotten Tomatoes rule ≈ 0.47 at $1k and ≈ 0.67 at $2k *if* its small edge is real (its CI includes zero); crypto favourite cannot be estimated until live fills are measured. Operating costs are ~$0 (free data, your Mac). |
| How much capital? | No level guarantees it. The most plausible paths to $100/month need **$1,000–$2,000** (Polymarket US rewards or RT rule), and even then with roughly 25–65% monthly odds *conditional on* the paper test confirming the edge. $100–$250 cannot reach $100/month with any candidate except on optimistic assumptions. |
| Realistic downside? | Losses are tail-heavy in every candidate: one RT loss erases ~30 wins (≈ $90 per 100 contracts); one crypto-favourite loss costs ~97¢/contract; one adverse liquidity-reward fill at 1,000 contracts can cost $300–400. Audits put a losing month at ~20–40% and a worst-decile month at −$75 (base) to −$950 (stress) at $1–2k. The bot's limits (daily/weekly loss halts, exposure caps) bound this. |
| Weekly work? | Paper phase: ~15–30 min/week reading the dashboard/report. Live (if ever approved): ~1 h/week plus monthly rule/changelog checks. |
| Without a paid Claude subscription? | **Yes.** Everything is deterministic Python on free public APIs, run by launchd on your Mac. No LLM is in the loop. |
| What evidence is missing? | (1) Polymarket US: how pools are split across markets, real fill markouts, whether payouts are withdrawable cash — only an account can show these; plus 1–2 weeks of books. (2) Crypto favourite: real executable fills over ≥ 1,000 entries. (3) RT: depth and loss rate over ≥ 25 more films (3–4 months). |
| Proceed, collect more data, or abandon? | **Paper-trade and collect more data.** Stop if the testing-plan gate fails after 4–8 weeks. The single most informative next step, *only with your explicit approval*, is a tiny Polymarket US account-based reward test (20–50 contracts in 3–5 thin markets, ≤ $200 at risk) — see §6. |

## 2. What was investigated

| Team | Area | Verdict | Report |
|---|---|---|---|
| 01 | Platforms, fees, legality, incentive programs | Kalshi + Polymarket US are the only usable regulated venues with APIs; Polymarket international is close-only for US persons; interest (3.5% APY) is the hurdle | `01_platforms/REPORT.md`, `FEES.md` |
| 02 | Kalshi short-duration crypto (15-min, hourly) | Negative for models/latency; favourite rule → paper only | `02_kalshi_crypto/REPORT.md` |
| 03 | Cross-platform arbitrage (Kalshi ↔ Polymarket US ↔ PredictIt) | Negative; 15-min box unresolved without accounts | `03_cross_platform/REPORT.md` |
| 04 | Weather markets | Negative (market beats free forecasts: MAE 1.0–1.15 °F vs 1.7–1.9 °F) | `04_weather/REPORT.md` |
| 05 | Structural arbitrage, economic releases | Negative ($21 of total capturable edge in 1,033 events) | `05_econ_structural/REPORT.md` |
| 06 | Sports, exchanges, sportsbook promos | Negative (calibrated; 0 of 172 variants positive on test) | `06_sports/REPORT.md` |
| 07 | News, speech-to-text, computer vision, alt data | Negative (markets reprice in ~2 s); RT tail → paper only | `07_info_altdata/REPORT.md` |
| 08 | Calibration, maker vs taker, market-making, Kalshi rewards | Takers lose ~2¢/contract; back-of-queue making loses; Kalshi rewards → see audit A | `08_calibration_mm/REPORT.md` |
| 09 | Polymarket US liquidity rewards (coordinator) | Requires additional data | `09_pmus_lip/REPORT.md` |
| Audit A | Kalshi liquidity rewards | **Weakened** (fill costs ~60× higher than modelled; program ends 2027-01-01) | `audit_A_kalshi_lip/AUDIT.md` |
| Audit B | RT tail and crypto favourite rules | **Both weakened** (edges fragile to fills; multiple testing) | `audit_B_tail_rules/AUDIT.md` |
| Audit C | Polymarket US liquidity rewards | **Weakened** (pool-split ambiguity, outlier market, unmeasured adverse selection) | `audit_C_pmus_lip/AUDIT.md` |

Full per-strategy table: `STRATEGY_COMPARISON.md` (generated from every team's `strategies.json`).

## 3. Final ranking (after audits)

Ranked by realistic expected profit × evidence quality, penalised for risk and fit to your constraints.

| # | Strategy | Platform | Edge source | Evidence | Est. net $/month at $100 / $500 / $1k / $5k | Capital for $100/mo | Risk | Hours/wk | Confidence | Final category |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Liquidity-reward farming, thin non-in-game markets | Polymarket US | Exchange rewards | 2 h books + 7 d BBO; scorer reproduced | 20 / 96 / 200 / 779 (no outlier, 0¢ adverse selection); negative at −3¢/fill | ~$1k (P≈0.25) | Medium-high, tail fills | ~1 | Low | **Requires additional data** (decisive test needs an account) |
| 2 | YES favourite at 95–98¢ ask, minutes 1–14 | Kalshi KX{BTC,ETH,SOL,XRP}15M | Near-certainty premium | Out-of-sample + fresh assets positive; dies at 0.5¢ slippage | Not defensible until fills are measured | Unknown | High tail (−97¢ per loss) | <0.5 | Low | **Suitable for prospective paper trading** (running) |
| 3 | Near-certain side 24 h before close | Kalshi KXRT | Near-certainty premium | 219 trades / 92 films; CI incl. 0 at realistic fills | 6 / 32 / 64 / 130–310 (depth-limited) | ~$1.5–2k | Tail (1 loss ≈ 30 wins) | <0.5 | Low | **Suitable for prospective paper trading** (running) |
| 4 | Liquidity-reward farming | Kalshi | Exchange rewards | Reward maths reproduced; fills measured | Moot: program ends 2027-01-01 (≈9 live days after a paper test) | — | Medium | ~1 | Low | **Requires additional data** (only if Kalshi extends the program) |
| 5 | BTC/ETH 15-min cross-venue box | Kalshi + Polymarket US | Transient price gaps | 4 opportunities in 0.74 h | Not defensible | $1–2k split across venues | Legging risk | ~1 | Low | **Requires additional data** (needs authenticated feeds on both venues) |
| 6 | Sportsbook sign-up bonus hedged on Kalshi | Sportsbooks + Kalshi | Promotional bonuses | 509 NFL games | One-time ~$300–1,200 total, not monthly | — | Low, manual, 21+ | one-off | Medium | Theoretically interesting but unsupported (not a recurring system) |
| 7 | Passive quoting in obscure weather ladders | Kalshi | Spread capture | Untested | — | — | Adverse selection likely | — | Low | Requires additional data (low prior) |
| — | 39 others (models vs market, latency, news, speech-to-text, vision, structural arbitrage, gas/CPI nowcasts, sports, back-of-queue market-making, taker calibration rules, Polymarket international, volume programs, interest) | — | — | Tested; negative or impossible | ≤ $0 | — | — | — | — | **Rejected** |

No strategy is in the top category ("strong enough to consider a limited live pilot").

## 4. Financial model

**Benchmark.** Cash in Kalshi earns 3.5% APY: $0.29 / $0.73 / $1.46 / $2.92 / $5.83 / $14.58 per month at
$100 / $250 / $500 / $1k / $2k / $5k. $100/month from interest alone needs ~$34k.

**Costs.** Data $0 (public APIs); software $0; hardware: your Mac (keep it awake) or an optional $5–20/month VPS;
deposits by ACH are free (cards 2%). Trading costs are inside every estimate below (Kalshi taker fee
0.07·p(1−p) per contract at $0.0001 precision; Polymarket US maker fee 0).

**Audited monthly estimates** (mean net $ / P(month ≥ $100)). These are conditional models, not forecasts.

| Capital | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| Polymarket US rewards — without outlier, 0¢ adverse selection | 20 / 0.02 | 61 / 0.29 | 96 / 0.42 | 200 / 0.63 | 361 / 0.74 | 779 / 0.84 |
| Polymarket US rewards — audit's overall P (credence-weighted) | ≈0.10 | ≈0.15 | ≈0.20 | ≈0.25 | ≈0.30 | ≈0.35 |
| Polymarket US rewards — at −3¢ per fill | < 0 | < 0 | < 0 | < 0 | < 0 | < 0 |
| RT tail rule (worse-of fill +1¢, uncertain loss rate) | 6 / 0.00 | 16 / 0.003 | 32 / 0.15 | 64 / 0.47 | 131 / 0.67 | 130–310 / 0.65–0.75 |
| Crypto favourite — if edge +0.25¢ ± 0.30 (audit's sizing: full bankroll each window) | 221 / 0.65 | 547 / 0.74 | 793 / 0.74 | 882 / 0.68 | 1,030 / 0.63 | 1,383 / 0.59 |
| Crypto favourite — if edge is zero (same sizing) | 32 | 127 | 149 | −45 | −365 | −1,097 |
| Kalshi rewards — 9-day pilot total before 2027-01-01 (mean) | 52 | 101 | 229 | 457 | 676 | 884 |

Notes: the crypto rows use the audit's aggressive sizing (36–52% chance of losing the whole stake within 12
months); the bot's paper config instead caps each entry at $50 and total exposure at $500. Kalshi pilot totals
assume the reward model holds (audit credence ~0.5) and need account setup plus a 2-week paper test first.

**Taxes and records.** Kalshi issues 1099-INT (interest) and 1099-MISC (rewards) but no 1099-B for event
contracts; treatment of event-contract gains is unsettled (capital vs Section 1256 vs gambling). Keep the bot's
SQLite ledger (every order, fill, fee, settlement) and monthly statements, and ask a tax professional.

## 5. Why the strongest rejected candidates failed

- **Fair-value models (crypto, weather, gas, CPI, sports):** the market was more accurate than every model built
  from free data (e.g. weather MAE 1.0–1.15 °F market vs 1.7–1.9 °F model; gas RMSE 0.28¢ vs 0.95¢; crypto
  log-loss 0.4755 market vs 0.4758 best model). Disagreeing with the market lost money.
- **Speed (news, speech-to-text, broadcasts, weather observations, score feeds, crypto lead-lag):** prices move
  within ~0–3 s; a home pipeline acts 3–30 s later. Economic-release markets close before the release.
- **Arbitrage (structural, cross-venue, PredictIt):** books are held inside the after-fee no-arbitrage band;
  what remains is tiny (≈$0.02 per event), long-dated (below the 3.5% interest rate), or needs authenticated feeds
  on two venues with legging risk.
- **Market-making without rewards:** a back-of-queue order gets filled mainly when the price is about to move
  through it (−3.5¢ per contract to settlement).
- **Taker calibration rules:** the favourite-longshot bias exists but is smaller than fees; 0 of 211 segments
  survived multiple-testing correction.

## 6. What is built and what to do next

Built (see `docs/`): paper-trading bot `system/pmbot` with the two paper-only strategies (`crypto15_fav`,
`rt_tail`), risk system (daily/weekly loss halts, exposure caps, stale-data and duplicate-order checks, kill
switch), live module disabled behind three gates, local dashboard, launchd install for macOS, tests, and the
public-data collectors. Docs: `INSTALL_MAC.md`, `ACCOUNTS_AND_APIS.md`, `SECURE_CONFIGURATION.md`,
`RISK_MANAGEMENT.md`, `TESTING_PLAN.md`, `MAINTENANCE.md`, `HANDOFF.md`.

**Next 4–8 weeks (no money needed):**
1. Install on your Mac (`docs/INSTALL_MAC.md`) and let the paper bot run. Review weekly. Gate: crypto favourite
   ≥ 1,000 entries with mean ≥ +0.3¢ after real paper fills; RT ≥ 25 films with loss rate < 2.5%. Stop either if it
   fails — don't re-tune on the same data.
2. Run the Polymarket US collector for 1–2 weeks (`research/09_pmus_lip/collect_targeted.py`) and re-score with
   `research/audit_C_pmus_lip/c6_rescore.py`; diff polymarket.us/rewards daily for program changes.
3. Ask Polymarket US support (no account needed): are retail API accounts eligible for the Liquidity Incentive
   Program, are rewards paid as withdrawable cash, and is a pool split per market, per event or per program?

**Only with your explicit approval, after step 3:** a small Polymarket US account-based reward test — quote
20–50 contracts two-sided in 3–5 thin markets (≤ $200 at risk), compare `/v1/incentives/earnings` with the
scorer, and stop if realised rewards are < 50% of predicted or net is negative after 30 fills. Building that quoter
needs a Polymarket US API client (not yet written; the bot currently trades only Kalshi).

**Abandon** if the paper gates fail and Polymarket US support confirms program-wide pool splitting.

## 7. Compliance notes
All candidates are on CFTC-regulated exchanges (Kalshi; Polymarket US / QCX LLC) open to US adults 18+ in most
states (Kalshi: not UT/LA; sports restricted in several states. Polymarket US: not UT/LA/NV per primary sources,
MI sports closed). No VPN, no Polymarket international, no sportsbook automation, no data redistribution (Kalshi
Developer Agreement §3.1/§3.7), no automated scraping of sites whose terms forbid it (Rotten Tomatoes). API keys:
read + trade scopes only, never transfer; stored in the macOS Keychain or environment, never in files.
