# Installing pmbot on an Apple-Silicon Mac

Time: ~15 minutes. Cost: $0. No Claude subscription, no paid API, no cloud server.

## 1. Prerequisites
1. macOS 14+ on Apple Silicon (M1–M4).
2. Python 3.12: install Homebrew (https://brew.sh) then `brew install python@3.12`.
   Check: `python3.12 --version`.
3. Git: `xcode-select --install` (if not already present).

## 2. Get the code
```bash
git clone https://github.com/arnavhiteshpatel-cloud/playground.git ~/pmbot-src
```
```bash
cd ~/pmbot-src && git checkout claude/elegant-mendel-jsffxu
```

## 3. Install (paper mode only)
```bash
PYTHON=python3.12 ~/pmbot-src/prediction-markets/system/deploy/install_mac.sh
```
This creates `~/.pmbot/` (permissions 700) with a private virtualenv, copies the
example configs to `~/.pmbot/paper.toml` and `~/.pmbot/collect.toml`, and registers two
launchd services that start at login and restart if they crash:
- `com.pmbot.paper` — the trading loop in **paper** mode (no credentials needed)
- `com.pmbot.dashboard` — the dashboard at http://127.0.0.1:8765

To also run the prospective order-book collector:
```bash
PMBOT_WITH_COLLECTOR=1 PYTHON=python3.12 ~/pmbot-src/prediction-markets/system/deploy/install_mac.sh
```

## 4. Check it works
```bash
cd ~/pmbot-src/prediction-markets/system && ~/.pmbot/venv/bin/python -m pmbot status --config ~/.pmbot/paper.toml
```
Open http://127.0.0.1:8765 — "Status: ● Running" and a recent heartbeat mean the loop is alive.

## 5. Keep the Mac awake
launchd jobs stop while the Mac sleeps. In System Settings → Energy, enable
"Prevent automatic sleeping when the display is off" (or run `caffeinate -s` in a
Terminal tab while plugged in). A laptop that sleeps simply pauses the bot; restart
is automatic. Paper/collector data has gaps while asleep — note that when evaluating.

## 6. Everyday commands
| Task | Command (from `~/pmbot-src/prediction-markets/system`) |
|---|---|
| Emergency stop (cancels resting orders, blocks new ones) | `~/.pmbot/venv/bin/python -m pmbot kill --config ~/.pmbot/paper.toml` (or the red button on the dashboard) |
| Resume after review | `~/.pmbot/venv/bin/python -m pmbot resume --config ~/.pmbot/paper.toml` |
| Text report (1/7/30 days) | `~/.pmbot/venv/bin/python -m pmbot report --config ~/.pmbot/paper.toml` |
| Logs | `tail -f ~/.pmbot/paper.err.log` |
| Uninstall services (keeps data) | `./deploy/uninstall_mac.sh` |
| Update code | `cd ~/pmbot-src && git pull` then re-run `install_mac.sh` |

## 7. Live trading
Not installed by this script, on purpose. See `docs/SECURE_CONFIGURATION.md` and
`docs/TESTING_PLAN.md`. Live trading requires your explicit decision after the paper
phase passes its acceptance criteria.
