"""Runtime egress kill switch for the engine process (adversarial audit A-11).

MediaPipe Tasks (mediapipe 1.2.x, native ``libmediapipe.so``) sends usage logging to ``https://play.googleapis.com/log``
every time a Face Landmarker / segmenter task is created ("See the privacy notice at goo.gle/mediapipe-privacy" in the
package metadata). Observed in this container with strace: a DNS query for play.googleapis.com and TCP connections to
Google on port 443 (direct), or a ``CONNECT play.googleapis.com:443`` through ``HTTPS_PROXY`` when one is set. That
breaks the project's "no network calls at runtime / no telemetry" contract (docs/ARCHITECTURE.md §1, §6).

The native client honours the standard proxy environment variables, so the engine entry points (``python -m aesthetica
...``, i.e. everything the app launches) point every proxy variable at a closed loopback port before any MediaPipe task
exists: outbound HTTP(S) from the process (and from its ffprobe/ffmpeg children) then fails locally, with no DNS lookup
and no packet leaving the machine. This is defence in depth, not a sandbox: the macOS app should additionally run the
engine without network access (App Sandbox without ``com.apple.security.network.client`` or a deny-network
``sandbox-exec`` profile) and the behaviour must be re-checked on macOS (e.g. ``nettop`` / Little Snitch).

Set ``AESTHETICA_ALLOW_NETWORK=1`` to opt out (development only).
"""
from __future__ import annotations

import os
from typing import MutableMapping, Optional

DEAD_PROXY = "http://127.0.0.1:9"     # discard port: nothing listens there
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
              "GRPC_PROXY", "grpc_proxy")
NO_PROXY_VARS = ("NO_PROXY", "no_proxy", "no_grpc_proxy")


def enforce_offline(env: Optional[MutableMapping[str, str]] = None) -> bool:
    """Route all proxy-aware egress of this process to a closed local port. Returns True when applied."""
    env = os.environ if env is None else env
    if str(env.get("AESTHETICA_ALLOW_NETWORK", "")).strip() in ("1", "true", "yes"):
        return False
    for k in PROXY_VARS:
        env[k] = DEAD_PROXY
    for k in NO_PROXY_VARS:          # a NO_PROXY entry would let a host bypass the dead proxy
        env.pop(k, None)
    env["AESTHETICA_OFFLINE_ENFORCED"] = "1"
    return True
