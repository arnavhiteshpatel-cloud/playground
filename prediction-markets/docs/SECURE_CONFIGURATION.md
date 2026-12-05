# Secure configuration

## Principles
1. **Secrets never enter the repository or config files.** pmbot reads exactly two
   secrets, from environment variables or the macOS Keychain:
   - `kalshi_key_id` — the API key ID (not very sensitive, but treated as secret)
   - `kalshi_private_key_path` — *path* to the private-key PEM file
2. **Least privilege.** Create a Kalshi API key with the narrowest scopes that work
   (`read` only for paper/collector mode — paper mode needs no key at all; `read`+`write`
   only for live). The Kalshi API documentation index (checked 2026-12-05, docs.kalshi.com/llms.txt) lists no endpoint that initiates a bank withdrawal — only withdrawal *history* and internal moves between your own shards/subaccounts — so an API key cannot send money out of your account. Never grant any third party
   (including this bot) bank/withdrawal access. Use a Kalshi **subaccount** for the bot
   if available on your tier, funded with only the capital you are willing to risk.
3. **Demo first.** Kalshi runs a demo exchange (https://demo.kalshi.co, fake money)
   with separate keys. Always test live code paths there before production.
4. **Three-switch live gate.** Live orders need `live.enabled=true` in the config,
   `PMBOT_LIVE_CONFIRM` set to the confirm phrase, and `--mode live`. Any kill-switch
   file or loss-limit halt overrides all three.

## Storing the key (macOS Keychain)
1. Save the PEM file Kalshi gives you to `~/.pmbot/keys/kalshi-demo.pem`, then:
```bash
chmod 700 ~/.pmbot/keys && chmod 600 ~/.pmbot/keys/*.pem
```
2. Store the key ID and the key path in the Keychain (you will be prompted for the value
   so it is not saved in shell history):
```bash
security add-generic-password -s pmbot -a kalshi_key_id -w
```
```bash
security add-generic-password -s pmbot -a kalshi_private_key_path -w
```
(enter e.g. `/Users/<you>/.pmbot/keys/kalshi-demo.pem` when asked)
3. Verify without printing the secret:
```bash
security find-generic-password -s pmbot -a kalshi_key_id >/dev/null && echo stored
```

## Rotating / revoking
- Revoke the key on kalshi.com → Account & security → API Keys, then delete the PEM file
  and the Keychain entries (`security delete-generic-password -s pmbot -a kalshi_key_id`).
- Rotate keys every 90 days or immediately if the Mac is lost or the PEM may have leaked.

## Other hygiene
- Turn on FileVault (full-disk encryption) and 2-factor authentication on the exchange.
- `~/.pmbot` is created with permissions 700. Back up `~/.pmbot/pmbot.sqlite` (the ledger)
  for tax records; never back up the `keys/` folder to cloud storage unencrypted.
- The dashboard binds to 127.0.0.1 only. Do not expose it to the network.
