"""Rate-limited HTTP GET shared by every research process.

A file-lock based limiter enforces a *global* per-host request rate across all
processes on this machine, so parallel agents do not trip exchange rate limits.
Responses can optionally be cached on disk (keyed by URL+params) so repeated
research runs do not re-download data.
"""
from __future__ import annotations
import fcntl, hashlib, json, os, random, time
from pathlib import Path
from urllib.parse import urlparse
import requests

ROOT = Path(__file__).resolve().parents[1]
LOCK_DIR = ROOT / "data" / "cache" / "_ratelimit"
CACHE_DIR = ROOT / "data" / "cache" / "http"
LOCK_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# requests per second, global across all local processes
HOST_RATES = {
    "api.elections.kalshi.com": 9.0,
    "external-api.kalshi.com": 8.0,
    "gamma-api.polymarket.com": 5.0,
    "clob.polymarket.com": 8.0,
    "data-api.polymarket.com": 5.0,
    "api.exchange.coinbase.com": 6.0,
    "api.kraken.com": 1.0,
    "api.binance.us": 5.0,
    "historical-forecast-api.open-meteo.com": 2.0,
    "previous-runs-api.open-meteo.com": 2.0,
    "archive-api.open-meteo.com": 2.0,
    "api.open-meteo.com": 2.0,
    "ensemble-api.open-meteo.com": 2.0,
    "mesonet.agron.iastate.edu": 1.0,
    "api.weather.gov": 2.0,
    "www.deribit.com": 5.0,
    "gateway.polymarket.us": 10.0,
}
DEFAULT_RATE = 2.0
_session = requests.Session()
_session.headers.update({"User-Agent": "pm-research/0.1 (personal research)"})


def _throttle(host: str) -> None:
    rate = HOST_RATES.get(host, DEFAULT_RATE)
    interval = 1.0 / rate
    path = LOCK_DIR / f"{host}.lock"
    with open(path, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        txt = f.read().strip()
        last = float(txt) if txt else 0.0
        now = time.time()
        wait = last + interval - now
        if wait > 0:
            time.sleep(wait)
        f.seek(0); f.truncate(); f.write(repr(time.time())); f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)


def _cache_path(url: str, params: dict | None) -> Path:
    key = url + "?" + json.dumps(params or {}, sort_keys=True)
    h = hashlib.sha256(key.encode()).hexdigest()
    return CACHE_DIR / h[:2] / f"{h}.json"


def get_json(url: str, params: dict | None = None, *, cache: bool = False,
             max_retries: int = 8, timeout: float = 30.0):
    """GET url and return parsed JSON. Retries 429/5xx/network errors with backoff.
    cache=True stores the response on disk forever (use only for immutable data,
    e.g. settled markets / historical trades / archived forecasts)."""
    if cache:
        cp = _cache_path(url, params)
        if cp.exists():
            try:
                return json.loads(cp.read_text())
            except Exception:
                pass
    host = urlparse(url).netloc
    backoff = 1.0
    for attempt in range(max_retries):
        _throttle(host)
        try:
            r = _session.get(url, params=params, timeout=timeout)
        except requests.RequestException:
            time.sleep(backoff + random.random()); backoff = min(backoff * 2, 60); continue
        if r.status_code == 200:
            data = r.json()
            if cache:
                cp.parent.mkdir(parents=True, exist_ok=True)
                tmp = cp.with_suffix(".tmp%d" % os.getpid())
                tmp.write_text(json.dumps(data)); tmp.replace(cp)
            return data
        if r.status_code in (429, 500, 502, 503, 504):
            ra = r.headers.get("Retry-After")
            sl = float(ra) if ra and ra.replace('.', '', 1).isdigit() else backoff
            time.sleep(sl + random.random()); backoff = min(backoff * 2, 60); continue
        raise requests.HTTPError(f"{r.status_code} {url} {params}: {r.text[:300]}")
    raise requests.HTTPError(f"gave up after {max_retries} retries: {url} {params}")


def get_text(url: str, params: dict | None = None, *, timeout: float = 60.0, max_retries: int = 6) -> str:
    host = urlparse(url).netloc
    backoff = 1.0
    for attempt in range(max_retries):
        _throttle(host)
        try:
            r = _session.get(url, params=params, timeout=timeout)
        except requests.RequestException:
            time.sleep(backoff); backoff *= 2; continue
        if r.status_code == 200:
            return r.text
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(backoff + random.random()); backoff = min(backoff * 2, 60); continue
        raise requests.HTTPError(f"{r.status_code} {url}: {r.text[:300]}")
    raise requests.HTTPError(f"gave up: {url}")
