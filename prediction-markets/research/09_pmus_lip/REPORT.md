# Team 09 (coordinator): Polymarket US Liquidity Incentive Program — shadow evaluation

Date: 2026-12-05. Public data only; no account, no orders. Independent audit: `research/audit_C_pmus_lip/AUDIT.md`
(verdict **Weakened**) — read that first; its scorer and `c6_rescore.py` supersede `evaluate_shadow.py` here.

## Summary verdict: Requires additional data (decisive data needs an account)

Polymarket US (QCX LLC, CFTC DCM) pays liquidity rewards on ~70k markets in ~209 programs (~$44.5k per period
in total), most of them open-ended — unlike Kalshi's program, which ends 2027-01-01. Makers pay no fee. A small
two-sided resting quote can take a large share of the score in thin books, so on paper the reward per $ of
capital is high. But:

1. **Pool split is ambiguous.** The rewards page says a pool is "shared across the program's markets — never
   summed per market"; the changelog and the "Daily (per event)" label say pools are per event and "pro-rated
   across all markets within the event". The two readings differ by up to ~200× for multi-event programs. Only
   real earnings data (`/v1/incentives/earnings`, needs an account) can settle it.
2. **One outlier dominates.** A single-market $100/day program (`apdc-kimpow-nvda-vp-2026-12-31`, ends
   2026-12-31) supplies 60–90% of modelled reward at every capital level.
3. **Adverse selection is unmeasurable from public data.** No public trade tape; REST books are CDN-cached up
   to 30 s. The median selected market traded 0 contracts in 2 h. Proxy markouts from 1-minute BBO: +0.2c
   [−0.6, +1.0] per fill with a heavy tail (p1 −32c). At −3c per fill (the Kalshi audit's measured level) the
   strategy loses money at every capital level.
4. **Two hours of data** on one Friday evening; persistence over days is unknown.

## What was done
- `collect_shadow.py`: stratified sample of ~60 rewarded markets, public book every few seconds, 12 h.
- `collect_targeted.py`: 25 non-in-game markets with the highest pool per market-hour.
- `evaluate_shadow.py`: hypothetical q-contract quote at best bid/ask (back of queue), reward share per the
  documented scoring (DF^ticks × size up to targetSize, per-side normalisation, maxSpread test, $1 minimum),
  fills from the cumulative traded counter, inventory cap, mark-to-market. Errors found by the audit: pool divisor
  (program vs event), one period per market (the API `start` is template creation, so early/day_of periods of UFC
  and Liga MX were missed), fills not capped by traded volume.

## Results (see audit C §6 for the corrected Monte Carlo)
| Capital | $100 | $250 | $500 | $1k | $2k | $5k |
|---|---|---|---|---|---|---|
| Mean $/month, base incl. outlier | 184 | 566 | 625 | 726 | 1,279 | 1,690 |
| Mean $/month, without outlier, 0c adverse selection | 20 | 61 | 96 | 200 | 361 | 779 |
| P(month ≥ $100), audit's overall credence-weighted | ≈0.10 | ≈0.15 | ≈0.20 | ≈0.25 | ≈0.30 | ≈0.35 |

Downside: worst-decile month −$30 to −$75 (base) and to −$950 under stress; a single jump fill at 1,000
contracts can cost $300–400.

## Risks
Pool-split misreading; adverse selection; incumbents re-diluting a newcomer by adding size or improving a tick;
program churn (pools are cut or ended at short notice — several were halved in 2026); promotional-credit payout
risk (unconfirmed); Thursday maintenance cancels all orders; state restrictions (UT, LA; MI sports); the new
Liquidity Provider Program (2026-12-17) excludes its members from this program.

## What would change the verdict
Without an account: 1–2 weeks of continuous collection across weekdays/weekends with the audit's corrected
evaluator, plus daily diffs of the rewards page. With an account (decisive, needs your approval): quote 20–50
contracts two-sided in 3–5 thin markets (events with 1 market and with 5–10 markets), compare
`/v1/incentives/earnings` with the scorer under each split rule, measure real markouts from private fills, confirm
payouts are withdrawable cash. Stop if realised reward < 50% of predicted or net < 0 after 30 fills.

## Reproduce
```
cd research/09_pmus_lip
python collect_shadow.py 12 60          # stratified
python collect_targeted.py 12 25        # targeted
cd ../audit_C_pmus_lip                  # corrected evaluation (see AUDIT.md for order)
python c3_event_map.py && python c5_market_meta.py && python c6_rescore.py
python c7_fetch_bbo.py && python c9_fills_bbo.py && python c8_competition.py && python c10_portfolio_mc.py
```
