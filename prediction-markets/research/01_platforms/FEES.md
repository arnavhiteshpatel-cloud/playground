# Verified fee formulas (as of 2026-12-05)

Team 01. Code: `pm/fees_verified.py` (new module; `pm/fees.py` left untouched).
Raw copies of every cited page are under `data/raw/01_platforms/docs/`.

**TL;DR for modellers**
- **Kalshi taker** = 0.07 × C × P × (1−P) × `fee_multiplier`. **Kalshi maker** = 0 unless the series `fee_type` is
  `quadratic_with_maker_fees` (0.25 × taker formula = 0.0175 coefficient) or `quadratic_with_combo_maker_fees`
  (0.5 × = 0.035). **Rounding has changed:** for a direct member (account opened on kalshi.com / API key from
  kalshi.com) the fee is charged at $0.0001 precision, **not** rounded up to the cent. So 1 contract at $0.50 pays
  $0.0175, not $0.02. The old cent round-up per order (what `pm/fees.py` does) applies only to members whose
  accounts are held through an FCM (Robinhood, Webull and similar brokers). For a direct-member bot it overstates
  the cost of small orders.
- **Polymarket international** cannot be used to open new positions by anyone in the US (US is "close-only"), so
  its fees do not matter for this project. For reference: taker fee = C × feeRate × p × (1−p) with feeRate between
  0 and 0.05 by category, and makers pay nothing.
- **Polymarket US** taker fee = Θ × C × p × (1−p), banker's-rounded to the cent on each fill. API traders pay
  Θ = 0.0695 and get **70% of it back through 2026-12-31**, so the net Θ is about 0.021. App traders below $10k of
  30-day volume pay Θ = 0.11. Maker rebates start only at $10M of 30-day maker volume, so a retail maker pays
  zero and earns zero. A 2% deposit fee applies to card and PayPal deposits since 2026-12-01; ACH has no fee.
- **IBKR ForecastEx:** $0.00 commission plus a $0.01 per-contract exchange fee on each side, at any price. Open
  positions also earn a 3.38% APY "incentive coupon".

## 1. Kalshi (KalshiEX LLC)

| Item | Value | Source (accessed 2026-12-05) |
|---|---|---|
| General taker coefficient | 0.07: "the Base Taker Fee per contract is $0.0175 (0.07 × 0.50 × 0.50)" | Kalshi CFTC filing "Event Contracts Taker Rebate Program", 2026-10-14, cftc.gov/filings/orgrules/rules10142633445.pdf (local: `docs/cftc/kalshi_taker_rebate_program_20261014.txt`, lines 315-330) |
| Fee types | `quadratic` = General Trading Fees Table; `quadratic_with_maker_fees` = general table plus Maker Fees section; `quadratic_with_combo_maker_fees` = "the same maker-fee structure with a 0.5 maker multiplier instead of 0.25"; `flat` = Specific Trading Fees Table | docs.kalshi.com/api-reference/market/get-series.md (FeeType description) |
| `fee_multiplier` | "floating point multiplier applied to the fee calculations". Observed values: 1.0 (17,409 series), 0.5 (MLB props and game markets, 19 series), 0.0 (14 long-dated political/macro series, e.g. KXTRUMPOUT, KXGDPYEAR) | public GET /series census, `research/01_platforms/scripts/kalshi_fee_census.py`, `data/raw/01_platforms/kalshi_series_fees.parquet` |
| Series with maker fees | 159 series `quadratic_with_maker_fees` (1 more at multiplier 0.5: KXMLBGAME). These are mostly sports game, season and futures markets (NFL/NBA/NHL/MLB/NCAA/soccer/tennis/golf), plus KXCPI, KXCPIYOY, KXFED, KXFEDDECISION, KXGDP, KXPAYROLLS, KXU3, KXRATECUTCOUNT, KXINXY, KXNASDAQ100Y, KXBTCMAX125/150, KXAAAGASM, KXEGGS, the GPU-rental series (KXH100*, KXA100*, KXB200*, KXRTX5090*) and others. 3 series are `quadratic_with_combo_maker_fees` (KXMVECROSSCATEGORY*, KXMVESPORTSMULTIGAMEEXTENDED). None are `flat`. | same census; full list printed by the script |
| Event-level overrides | `GET /events/fee_changes` can override the series fee_type/multiplier for a single event. Check it for the events you trade. | docs.kalshi.com/api-reference/events/get-event-fee-changes.md |
| Scheduled changes | `GET /series/fee_changes?show_historical=true` returned 107 changes (2025-10-04 to 2026-09-03). None were scheduled after 2026-11 at fetch time. | `data/raw/01_platforms/kalshi_fee_changes.json` |
| Rounding (current) | trade fee = model fee rounded up to $0.000001. The balance change (revenue − fee) is floored to the member's precision: **$0.0001 for direct members, $0.01 for non-direct (FCM) members**. The difference is charged as a "rounding fee", and a per-order accumulator rebates overpayment so that a multi-fill order converges to the cost of one equivalent fill. Net fee is always ≥ 0. | docs.kalshi.com/getting_started/fee_rounding.md |
| Prices and sizes | Prices are fixed-point dollars with up to 4 dp, on a per-market grid (`price_ranges`); 3,996 of 4,000 sampled open markets use `linear_cent` ($0.01 ticks). Contract counts have 0.01 granularity where fractional trading is enabled. | docs.kalshi.com/getting_started/fixed_point_migration.md; sample of GET /markets?status=open, 2026-12-05 |
| Settlement, deposit, withdrawal | No settlement fee was found. ACH deposits and withdrawals are free (minimum deposit $10). **Debit-card deposits "may incur a 2% processing fee"**; debit-card withdrawals are free. Crypto deposits may carry provider and gas fees. Wire is for withdrawals above $500k. | help.kalshi.com articles 13823798, 13823803, 13823795, 13823802, 13823799 |
| Interest | **3.50% APY** on cash plus open positions. Requires an average monthly balance of at least $250. Accrues daily and is paid monthly. The rate is variable. | help.kalshi.com/en/articles/13823847-apy-on-kalshi |
| Taker rebate program | From 2026-10-27 to 2027-12-31, **self-clearing members only** (direct retail accounts may qualify as self-clearing members, but the tier thresholds put it out of reach). Tiers are set by monthly "Effective Volume" = Σ C·p(1−p): Tier 1 at ≥2,000,000 (15% rebate), Tier 2 at ≥20M (30%), Tier 3 at ≥100M (50%, enhanced so the net fee is about $0.005). A series pays out only if your maker volume there is >0.5% of all maker volume in the series and exceeds your taker volume. Effective Volume of 2M is about 8M contracts (about $4M of notional) traded at 50¢, so this is **irrelevant for retail**. | CFTC filing rules10142633445.pdf, Appendix A |

**Unresolved:** the official PDF (kalshi.com/docs/kalshi-fee-schedule.pdf) returned HTTP 429 to this
environment (kalshi.com blocks the sandbox IP; docs.kalshi.com and help.kalshi.com work). Third-party
summaries of the 2026-02-05 PDF say S&P 500 (INX*) and Nasdaq-100 (NASDAQ100*) markets use a 0.035
coefficient. The API, however, reports KXINX, KXINXU, KXNASDAQ100 and similar series as `quadratic` with
multiplier 1.0. Use 0.07 for those series (the conservative choice) until someone checks the PDF from a normal
browser. The `flat` table is also unverified, but no live series uses it.

Worked examples, direct member (`pm.fees_verified.kalshi_fee`):

| Order | Fee |
|---|---|
| 1 @ $0.50, taker | $0.0175 (legacy cent rule: $0.02) |
| 1 @ $0.05, taker | $0.003325 → $0.0034 (legacy: $0.01, about 3× higher) |
| 10 @ $0.10, taker | $0.063 (legacy: $0.07) |
| 100 @ $0.50, taker | $1.75 |
| 100 @ $0.50, maker on a maker-fee series | $0.4375 |
| 100 @ $0.50, maker on a normal series | $0 |

For an FCM customer (e.g. Robinhood or Webull), the exchange fee still lands on the cent grid, and the broker
adds its own commission. IBKR charges $0.01 commission plus $0.01 exchange fee per Kalshi contract
(interactivebrokers.com/en/pricing/commissions-events.php). Robinhood reportedly moved on 2026-06-01 to a
commission of 10% × p(1−p) × C (5% with Gold), capped at $0.01 per contract, plus the exchange fee. That figure
is from secondary sources only.

## 2. Polymarket international (docs.polymarket.com) — NOT usable by US persons

- Geoblock: the **United States (US) is "Regulatory-Restricted (Close-Only on Frontend and API)"**, i.e. no new
  positions (docs.polymarket.com/api-reference/geoblock.md). Using a VPN is a ToS violation and is excluded from
  this project.
- Taker fee = C × feeRate × p × (1−p), with feeRate by category: 0.05 for BTC 5m/15m up/down, sports, finance,
  tech, election politics, combos and other; 0.01 for other crypto, non-election politics, economics, culture,
  weather and mentions; 0 for geopolitics. Makers never pay. Fees are rounded to 5 decimals.
  (docs.polymarket.com/trading/fees.md)
- Maker rebates: 0% below $200k of 30-day maker *weighted* volume (wV = C·p(1−p)). Tiers above that pay 3/7/10/15%
  of the taker fees generated by your fills (docs.polymarket.com/programs/maker-rebates.md).
- Liquidity rewards: a quadratic spread score S = ((v−s)/v)², the min of two-sided scores (single-sided
  liquidity counts at 1/3 when the midpoint is in [0.10, 0.90]), 1,440 random samples per UTC day, $1 minimum
  payout (docs.polymarket.com/programs/liquidity-rewards.md).
- Taker rebates: 0% below $200k of 30-day wV (docs.polymarket.com/programs/taker-rebates.md).

## 3. Polymarket US (QCX LLC d/b/a Polymarket US; DCM + DCO) — docs.polymarket.us/fees.md

| Item | Value |
|---|---|
| Standard fee | Fee = Θ × C × p × (1−p) |
| Taker Θ, API | **0.0695 flat**, with no volume minimum, and **70% of API taker fees rebated** (paid daily) from 2026-11-21 00:01 ET **through 2026-12-31** ("We intend to extend the program based on how it performs"). Effective net Θ ≈ 0.02085, but the fee is debited at the trade. Exchange notice: polymarketexchange.com "Fee Change for API Takers (2026.11.21)". |
| Taker Θ, app/web | Tier 1 (<$10k 30-day taker volume) 0.11; Tier 2 ($10k–50k) 0.10; Tier 3 ($50k–250k) 0.09; Tier 4 (≥$250k) 0.0695. New accounts pay 0.0695 for days 1–7. |
| Maker | No maker fee. Rebate Θ is 0 below $10M of 30-day maker volume (Tier 1); −0.0035/−0.0070/−0.0104 at $10M/$50M/$200M. **Retail makers get nothing.** |
| Taker rebate tiers | 0% below $250k of 30-day taker volume; then 3/5/10/15/30%. These are separate from the API 70% promo. |
| Volume measure | Buy: C·p; sell: C·(1−p) |
| Rounding | Banker's rounding (half to even) to $0.01 **per fill**. The total across an order's fills is capped at the banker's rounding of the cumulative exact fee. Small fills near 0 or 1 can round to $0. |
| Combos | Maker pays 0.03·C·p(1−p). Taker pays C·p·[Θ(1−p) + 0.06(1−p)⁴]. No maker rebate. |
| Deposits | Since 2026-12-01: card/Apple Pay 2.00%, PayPal 2.00%, Cash App 2.00%, stablecoin 0.05%. ACH and wire are not listed (no fee). The first deposit is waived. Withdrawals are free and must go back to the original funding source. |
| Min tick | `orderPriceMinTickSize` is per market (0.001 seen on sports markets). Contracts are fractional. |

## 4. Other venues (fees only; see REPORT.md for access)

| Venue | Fee | Source |
|---|---|---|
| IBKR ForecastTrader (ForecastEx DCM) | Commission $0.00 plus exchange fee $0.01/contract on each side. Positions earn a 3.38% APY incentive coupon, paid monthly on closing market value. | interactivebrokers.com/en/pricing/commissions-events.php; forecastex.com/faq; forecasttrader.interactivebrokers.com/en/learn.php |
| IBKR, Kalshi or CME event contracts | $0.01 commission plus $0.01 exchange fee per contract | same IBKR page |
| DraftKings Exchange (DKEX; draft filing 2026-09) | Taker: $0.005 at 1¢/99¢, $0.0085 at 2¢, $0.01/contract at 3–98¢ (the total is rounded up to the cent). Maker: $0.0025/contract; combo maker round-up 0.035·C·p(1−p). Marked "DRAFT FOR INTERNAL REVIEW", so treat as indicative only. | cftc.gov/filings/orgrules/rules09172627157.pdf (local `docs/cftc/dkex_fee_schedule_20260917.txt`) |
| ProphetX | Reportedly 2% of net winnings on settled markets (secondary source) | defirate.com (unverified) |
