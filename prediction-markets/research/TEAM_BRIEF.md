# Common brief for every research team (READ FULLY BEFORE STARTING)

Project root: `/home/user/playground/prediction-markets` (call it ROOT).
Today is 2026-12-05. Your training data may be stale: Kalshi and Polymarket have
changed a lot (fractional contracts, sub-cent ticks, Kalshi historical API tier,
Polymarket Data-API v1 retired, Polymarket US launched, new fee programs...).
**Verify every platform fact against current primary sources (official docs/APIs)
and cite URL + date.** Never rely on memory for fees, limits, eligibility, or rules.

## Goal of the whole project
Find whether a *realizable, risk-adjusted* strategy can net >= $100/month for one
US-based adult retail participant (state unknown; flag state/age restrictions),
with capital scenarios $100/$250/$500/$1k/$2k/$5k, < 5 h/week human time, minimal
recurring costs, running on an Apple-Silicon Mac without a paid LLM subscription.
A well-supported NEGATIVE result is a valid, valued outcome. Do not oversell.

## Hard rules
1. No account creation, no authentication, no orders, no deposits. Public data only.
2. All HTTP for exchanges/data vendors goes through `pm.http.get_json/get_text`
   (`sys.path.insert(0, ROOT)`), which enforces a GLOBAL cross-process rate limit
   shared with other teams running right now. Do not bypass it for Kalshi or
   Polymarket. If you need a host not in `pm/http.py:HOST_RATES`, it defaults to 2 req/s.
   Use `cache=True` for immutable data (settled markets, historical trades/candles).
3. Never fabricate data or present synthetic backtests as evidence. If data does not
   exist, say so and design a prospective collector instead.
4. Keep raw data under `ROOT/data/raw/<your_team_dir>/` (parquet preferred), <= ~4 GB.
   Code under `ROOT/research/<your_team_dir>/`. Scripts must be re-runnable.
5. Do not edit files in another team's directory. You may READ them. Shared library
   `ROOT/pm/` may be extended by adding NEW modules; don't change existing function
   signatures (others depend on them). If you find a bug in pm/, note it in your report.
6. Be time-efficient. Aim to deliver a substantive, evidence-backed report. Prefer a
   focused, rigorous test of the 1–3 most promising hypotheses in your area over a broad
   superficial survey. Record negative results too.

## Evidence standards for any backtest
- Chronological train / validation / test split; final test set touched ONCE.
  Walk-forward where feasible. No look-ahead: features use only data timestamped
  strictly before the decision time, plus a realistic latency.
- Executable prices only: buy YES at the YES ask, sell YES at the YES bid (or buy NO
  at 1 - YES bid). Never fill at midpoint or at last-trade price for aggressive orders.
  Kalshi candlesticks (1-min) include yes_bid/yes_ask OHLC — the `close` of the ask in
  a minute is a reasonable executable proxy only if your decision uses data from the
  previous minute; be conservative (e.g. use the worse of open/close).
- Passive (maker) fills: a trade print at your price does NOT mean you were filled
  (queue position, adverse selection). If you simulate maker strategies, model queue
  position conservatively and measure adverse selection (markouts).
- Size: cap fills by displayed depth / traded volume; model partial fills.
- Fees: model the platform's *current* fee formula, including per-order rounding.
  `pm/fees.py` has a draft Kalshi model — verify it.
- Report: n trades, total & monthly net PnL, mean/trade with bootstrap 95% CI, win
  rate, avg win/loss, profit factor, max drawdown, worst month, % profitable months,
  capacity (how much $ per day before you move the price/exhaust depth), sensitivity
  to fees/latency/thresholds, and a comparison to a naive baseline.
- Multiple-hypothesis awareness: report how many variants you tried. Don't cherry-pick.

## Deliverables (in `ROOT/research/<your_team_dir>/`)
1. `REPORT.md` — findings, with sections: Summary verdict; Questions investigated;
   Data (provenance, coverage, resolution, limitations); Methods; Results (numbers,
   CIs); Costs & capacity; Risks & failure modes; What would change the verdict;
   Recommended next step (incl. prospective data collection if needed).
2. `strategies.json` — list of candidate strategies you evaluated, each:
   `{"id","name","platform","market_category","edge_source","evidence_summary",
     "evidence_quality":"none|anecdotal|historical_backtest|out_of_sample|live",
     "est_monthly_net_usd":{"capital_100":..,"capital_500":..,"capital_1000":..,"capital_5000":..},
     "capital_required_for_100_per_month", "risk", "automation_potential",
     "complexity", "operating_cost_monthly_usd", "human_hours_per_week",
     "confidence":"low|medium|high", "failure_modes":[..], "legal_feasibility",
     "verdict":"Rejected|Theoretically interesting but unsupported|Requires additional data|Suitable for prospective paper trading|Strong enough to consider a limited live pilot after approval",
     "key_files":[..]}`
   Use null where a number cannot be defended. Do not invent precision.
3. Re-runnable scripts and a short `README` line in REPORT.md on how to reproduce.

## Tools tips
- Web research: load WebSearch via ToolSearch (`select:WebSearch`) if it isn't loaded;
  fetch pages with `curl -sL` in Bash (outbound network is open) — strip HTML with
  python if needed. Prefer official docs (docs.kalshi.com, docs.polymarket.com,
  CFTC filings, platform help centers, rulebooks).
- Python 3.13 with numpy, pandas, scipy, scikit-learn, lightgbm, xgboost, statsmodels,
  pyarrow, duckdb, matplotlib available. 4 CPUs, 15 GB RAM shared with other teams —
  keep memory use modest (< 3 GB).
- Kalshi tips: `pm.kalshi.cutoff()` gives the live/historical boundary (settled before
  2026-10-05 -> `/historical/*`). Markets have `rules_primary` text: READ settlement
  rules. Candles: `pm.kalshi.candlesticks(series, ticker, start, end, 1, historical=...)`.
  Series metadata includes `fee_type` and `fee_multiplier`.
- Kalshi docs index for LLMs: `curl -sL https://docs.kalshi.com/llms.txt` (then fetch the
  `.md` pages it lists). Polymarket: try `https://docs.polymarket.com/llms.txt`.
- **Batch candles**: `pm.kalshi.batch_candlesticks(tickers, start, end, 1)` fetches 1-min
  candles for many markets in one request — use it to save the shared rate budget.
  Kalshi requests are a shared, scarce resource (~9 req/s for ALL teams combined):
  budget them, cache immutable responses, and prefer batch endpoints.
