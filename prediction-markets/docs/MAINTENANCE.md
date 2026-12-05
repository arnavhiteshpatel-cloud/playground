# Maintenance guide (target: under 1 hour per week)

## Weekly (≈15–30 min)
1. Open the dashboard (http://127.0.0.1:8765) or run `python -m pmbot report`. Check net P&L, fees, the
   equity line, open exposure, and any halts.
2. `python -m pmbot status`: the heartbeat should be seconds old. If it's stale, see "If it stops" below.
3. Skim `~/.pmbot/*.err.log` for repeated errors (429 rate limits, 5xx, auth failures).
4. Check that free disk space is above 5 GB if the collector is on (it writes parquet to `~/.pmbot/data`).

## Monthly (≈30 min)
1. **Platform changes.** Read the change logs. Fees, incentive programs and APIs change often:
   - Kalshi: https://docs.kalshi.com/changelog and the fee schedule PDF linked from kalshi.com/fees.
   - Polymarket US: https://docs.polymarket.us (the "Release notes" pages) and polymarket.us/rewards.
   If a fee coefficient, tick size, incentive pool or endpoint changed, update the config/fee module and
   re-run the relevant research script before trusting the bot's numbers.
2. **Ledger backup.** Copy `~/.pmbot/pmbot.sqlite` somewhere safe (Time Machine covers it if enabled).
3. **Taxes.** Export the month: `sqlite3 ~/.pmbot/pmbot.sqlite ".mode csv" "select * from fills"` (and
   settlements). Keep the exchange's monthly statement next to it.
4. **Kill criteria review.** Compare the month with the pre-registered expectation in
   `paper_preregistration.txt`. Two consecutive months below expectation → stop and re-evaluate.

## Updating the software
```
cd ~/path/to/prediction-markets && git pull
~/.pmbot/venv/bin/pip install -r system/requirements.txt
cd system && ~/.pmbot/venv/bin/python -m pytest -q tests
launchctl kickstart -k gui/$(id -u)/com.pmbot.paper
```

## If it stops
| Symptom | Likely cause | Fix |
|---|---|---|
| Heartbeat stale, process gone | crash loop / Python error | read `~/.pmbot/paper.err.log`; `launchctl kickstart -k gui/$(id -u)/com.pmbot.paper` |
| Dashboard says HALTED | daily/weekly loss limit or kill file | understand why first; then `python -m pmbot resume` |
| Many 429 errors | rate limit | raise `loop_seconds` in the config |
| 401/403 (live only) | key expired/revoked or clock drift | check macOS time sync; regenerate the key (read+trade only) and update Keychain |
| 404/410 on endpoints | API version changed | check the changelog; update `kalshi_api.py` |
| Mac asleep | energy settings | System Settings → Battery/Energy → prevent automatic sleep when plugged in |

## Turning everything off
`python -m pmbot kill` (stops trading immediately and cancels resting orders), then
`bash system/deploy/uninstall_mac.sh` to remove the launchd agents. Your ledger stays in `~/.pmbot`.
