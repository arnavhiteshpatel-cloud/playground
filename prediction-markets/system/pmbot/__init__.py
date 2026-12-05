"""pmbot — paper-first prediction-market trading system.

Design rules
  * Default mode is PAPER. Live order submission requires THREE independent switches
    (config live.enabled=true, env PMBOT_LIVE_CONFIRM=<config live.confirm_phrase>,
    and `--mode live` on the command line) and is blocked by the kill-switch file.
  * Secrets never live in the repo: key id + private-key path come from environment
    variables or the macOS Keychain (see config.py).
  * Deterministic code only in the trading loop; no LLM calls.
"""
__version__ = "0.1.0"
