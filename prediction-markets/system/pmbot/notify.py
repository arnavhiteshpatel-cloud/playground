"""Notifications: macOS banner (osascript) and/or ntfy.sh push (free, no account).
Configure in config.toml: [notify] macos = true, ntfy_topic = "a-long-random-topic"."""
from __future__ import annotations
import subprocess, sys
import requests


def send(cfg_notify: dict, title: str, body: str):
    if cfg_notify.get("macos") and sys.platform == "darwin":
        try:
            subprocess.run(["osascript", "-e", f'display notification {body[:200]!r} with title {title[:60]!r}'],
                           timeout=5, capture_output=True)
        except Exception:
            pass
    topic = cfg_notify.get("ntfy_topic")
    if topic:
        try:
            requests.post(f"https://ntfy.sh/{topic}", data=body.encode()[:3000],
                          headers={"Title": title[:100]}, timeout=10)
        except Exception:
            pass
