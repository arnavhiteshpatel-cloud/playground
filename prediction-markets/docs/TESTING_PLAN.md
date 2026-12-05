# Testing plan

Nothing moves to live money unless every stage below passes and you explicitly approve it.
Each stage has a pass/fail gate written down in advance, so the decision doesn't drift after you see results.

## Stage 0 — Unit and integration tests (minutes)
```
cd system && python -m pytest -q tests
```
Covers fee rounding (Kalshi direct-member $0.0001), the paper fill model (IOC/FOK depth caps, passive fills
only on trade-through or after the queue ahead has traded), every risk check (kill file, daily/weekly loss
halts that persist across restarts, exposure caps, stale data, duplicate client ids), ledger accounting, and
the live gate (live refuses to start unless `live.enabled = true`, the confirm phrase env var matches, and
there's no kill file).
**Gate:** all tests pass on your Mac after `install_mac.sh`.

## Stage 1 — Dry run against public data (1 day)
Run `python -m pmbot run --config ~/.pmbot/paper.toml --cycles 50` by hand, then let launchd run it.
Check: `python -m pmbot status` shows a fresh heartbeat; the dashboard at http://127.0.0.1:8765 loads;
`pmbot kill` stops new orders within one cycle and cancels resting paper orders; `pmbot resume` clears it.
Reboot the Mac once and confirm launchd restarts the agent.
**Gate:** 24 h with no crash loop, no stale-data warnings above 1 % of cycles, kill switch verified.

## Stage 2 — Prospective paper trading (minimum 4 weeks, 8 preferred)
The strategy runs in paper mode on live public data; nothing about it may be tuned during the window.
Before starting, write the frozen parameters and the expected monthly P&L range from the research into
`~/.pmbot/paper_preregistration.txt`.
Weekly (≈15 min): `python -m pmbot report`, read the dashboard, note anything odd.
**Gate to consider a pilot (all required):**
- Net paper P&L after fees is positive, and the 95 % bootstrap CI of daily P&L excludes zero, **or** the
  realized mean sits inside the pre-registered range;
- the fill model was conservative: compare paper fills against the trade tape — no paper passive fill
  without a real print through or at our price;
- no risk limit was hit for a reason the strategy did not anticipate;
- worst week ≥ −(weekly loss limit).
If the gate fails: stop. Don't re-tune and restart on the same window — that's how overfitting sneaks back in.

## Stage 3 — Demo-exchange order test (Kalshi only, 1 day)
Kalshi offers a demo exchange (`environment = "demo"` in `live.example.toml`). With **demo** keys only,
enable live mode and check that order placement, cancellation, reconciliation, and settlement accounting
match the paper ledger. No real money involved.
**Gate:** every order the bot thinks it placed exists on the exchange and vice versa; cancels confirmed.

## Stage 4 — Limited live pilot (only after your explicit approval)
- Capital: the smallest amount the strategy can run at (usually $100–$250), separate from savings.
- Keys: **read + trade scopes only** — never transfer/withdraw. IP allowlist if offered.
- Limits: halve every limit in `live.example.toml` for the first two weeks.
- Run paper and live side by side on the same signals; the dashboard shows both.
**Gate to scale:** after 4 weeks, live P&L per trade is within the paper CI and slippage vs. paper is
under 25 % of the edge. Otherwise stop and go back to paper.

## Ongoing regression checks
- After any code change: Stage 0, then 24 h of Stage 1.
- After any platform rule/fee change (see MAINTENANCE.md): re-run the research backtest with the new
  parameters before resuming.
