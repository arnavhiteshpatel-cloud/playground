"""Binary GET (PDFs, archives) sharing pm.http's global cross-process throttle and cache dir.
Added by team 07 (info/alt-data). Does not modify pm.http."""
from __future__ import annotations
import hashlib, random, time
from pathlib import Path
from urllib.parse import urlparse
from .http import _throttle, _session, CACHE_DIR


def get_bytes(url: str, *, cache: bool = True, timeout: float = 60.0, max_retries: int = 6,
              headers: dict | None = None) -> bytes:
    h = hashlib.sha256(("BYTES:" + url).encode()).hexdigest()
    cp = CACHE_DIR / "bytes" / h[:2] / h
    if cache and cp.exists():
        return cp.read_bytes()
    host = urlparse(url).netloc
    backoff = 1.0
    for _ in range(max_retries):
        _throttle(host)
        try:
            r = _session.get(url, timeout=timeout, headers=headers or {})
        except Exception:
            time.sleep(backoff); backoff = min(backoff * 2, 60); continue
        if r.status_code == 200:
            if cache:
                cp.parent.mkdir(parents=True, exist_ok=True)
                cp.write_bytes(r.content)
            return r.content
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(backoff + random.random()); backoff = min(backoff * 2, 60); continue
        raise RuntimeError(f"{r.status_code} {url}")
    raise RuntimeError(f"gave up {url}")
